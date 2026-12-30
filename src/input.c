/* The queue of keys for the text console, from the keyboard and COM1. Keys are
 * Unicode characters, or KEY_ numbers beyond them. */
#include "kernel.h"

#define COM1 0x3F8

static uint32_t queue[2048];
volatile int foreground, lent;
volatile bool raw_keys;
#define QUEUE_LEN (sizeof queue / sizeof *queue)
#define CTRL_BACKSLASH 0x1C
static volatile uint32_t head, tail;

static uint32_t *pasted;
static volatile size_t pasted_n, pasted_at;

void input_paste(uint32_t *keys, size_t n) {
    uint32_t f = irq_save();
    kfree(pasted);
    pasted = keys;
    pasted_n = n;
    pasted_at = 0;
    task_wake(queue);
    irq_restore(f);
}

bool input_pasting(void) { return pasted_at < pasted_n; }

volatile int pipeline[MAX_STAGES];
volatile bool shell_waits, shell_stopped;
static void kill(int pid) { task_kill(pid); }

/* With interrupts off. Ctrl-C and Ctrl-\ go to all programs of a pipeline. */
void input_push(int c) {
    if (c == CTRL_BACKSLASH || c == 3) pasted_at = pasted_n;    /* what is pasted stops, too */
    if (foreground && (c == CTRL_BACKSLASH || (c == 3 && !raw_keys))) {
        void (*stop)(int) = c == 3 ? task_interrupt : kill;
        for (int i = 0; i < MAX_STAGES; i++) if (pipeline[i] && pipeline[i] != foreground) stop(pipeline[i]);
        stop(foreground);
        return;
    }
    if (!foreground && c == 3 && shell_waits) { /* a command of the shell itself, that waits for another computer */
        shell_stopped = true;
        task_wake((const void *)&shell_stopped);
        return;
    }
    if (head - tail == QUEUE_LEN) return;       /* full: drop */
    queue[head++ % QUEUE_LEN] = c;
    task_wake(queue);
}

void input_type(int key) {
    uint32_t f = irq_save();
    input_push(key);
    irq_restore(f);
}

void keys_raw(bool on) { raw_keys = on; }

bool has_keyboard(void) {
    int pid = task_pid();
    if (pid == foreground || pid == lent) return true;
    for (int i = 0; i < MAX_STAGES; i++) if (pipeline[i] == pid) return true;
    return false;
}

bool key_ready(void) { return head != tail || input_pasting(); }

int read_key(void) {
    uint32_t f = irq_save();
    bool stop;
    while (!(stop = task_interrupted()) && !key_ready()) task_wait_on(queue);
    int c = stop ? 0 : head != tail ? queue[tail++ % QUEUE_LEN] : pasted[pasted_at++];
    irq_restore(f);
    return c;
}

static uint8_t cmos(uint8_t reg) { outb(0x70, reg); return inb(0x71); }

uint32_t clock_epoch(void) {
    static const uint8_t regs[] = { 0, 2, 4, 7, 8, 9 };  /* s m h day month year */
    uint8_t t[6], again[6];
    uint32_t v[6], f = irq_save();
    do {                                        /* repeat if the clock ticked mid-read */
        while (cmos(10) & 0x80) { }
        for (int i = 0; i < 6; i++) t[i] = cmos(regs[i]);
        for (int i = 0; i < 6; i++) again[i] = cmos(regs[i]);
    } while (memcmp(t, again, 6));
    irq_restore(f);
    for (int i = 0; i < 6; i++) v[i] = (t[i] >> 4) * 10 + (t[i] & 15); /* BCD */
    uint32_t y = v[5] + 2000, m = v[4];
    if (m <= 2) y--, m += 12;                   /* count years from March */
    uint32_t days = 365 * y + y / 4 - y / 100 + y / 400 + (153 * (m - 3) + 2) / 5 + v[3] - 1 - 719468;
    return days * 86400 + v[2] * 3600 + v[1] * 60 + v[0];
}

/* Decodes a terminal's sequences for special keys, such as ESC [ 1 ; 2 A. */
static void serial_char(uint8_t c) {
    static int state, param[2], n;              /* state: 0 text, 1 after ESC, 2 parameters */
    if (c == 0x1B) { state = 1; return; }
    if (state == 1) {
        state = c == '[' || c == 'O' ? 2 : 0;
        param[0] = param[1] = n = 0;
        return;
    }
    if (state == 2) {
        if (c >= '0' && c <= '9') { if (param[n] < 100) param[n] = param[n] * 10 + c - '0'; return; }
        if (c == ';') { n = 1; return; }
        state = 0;
        int key = 0, mod = param[1] ? param[1] - 1 : 0;
        switch (c) {
        case 'Z': key = KEY_SHIFT | '\t'; break;
        case 'A': key = KEY_UP; break;
        case 'B': key = KEY_DOWN; break;
        case 'C': key = KEY_RIGHT; break;
        case 'D': key = KEY_LEFT; break;
        case 'H': key = KEY_HOME; break;
        case 'F': key = KEY_END; break;
        case '~': {
            static const uint32_t keys[] = { 0, KEY_HOME, KEY_INSERT, KEY_DELETE, KEY_END, KEY_PGUP, KEY_PGDN, KEY_HOME, KEY_END };
            if (param[0] <= 8) key = keys[param[0]];
        }
        }
        if (key) input_push(key | (mod & 1 ? KEY_SHIFT : 0) | (mod & 4 ? KEY_CTRL : 0));
        return;
    }
    static uint32_t code, more;                 /* UTF-8 sequence in progress */
    if (c >= 0xC0) {
        more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
        code = c & (0x3F >> more);
    } else if (c >= 0x80) {
        if (more) { code = code << 6 | (c & 0x3F); if (!--more && code < KEY_UP) input_push(code); }
    } else {
        input_push(c == '\r' ? '\n' : c == 0x7F ? '\b' : c);
    }
}

static void serial_irq(void) {
    for (int i = 0; i < 16 && (inb(COM1 + 5) & 1); i++) serial_char(inb(COM1));
}

void input_init(void) {
    while (inb(0x64) & 1) inb(0x60);            /* discard stale scancodes */
    mouse_init();
    keyboard_init();
    irq_install(4, serial_irq);
    outb(COM1 + 1, 0x01);                       /* interrupt on received data */
}
