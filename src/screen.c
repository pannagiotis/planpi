/* Graphics mode on QEMU's standard VGA card, and the mouse pointer.
 * One program owns the screen, the keyboard and the mouse while it is on; when
 * that program ends, however it ends, the text screen comes back. */
#include "kernel.h"

#define SKIP 0x40000                            /* bytes: leaves the font and text in video memory alone */
#define POINTER_W 15
#define POINTER_H 19

volatile int screen_owner;
const char activity;
static void *block;                             /* the memory that draw_buffer is in */
static uint32_t *video;                         /* what the monitor shows */
static int shape;                               /* of the pointer: 0 arrow, 1 hand, 2 cross, 3 target, 4 box */
static int mouse_x = 512, mouse_y = 384, mouse_buttons;
static uint32_t console_seen;

/* ---- the VGA registers of text mode, which graphics mode changes ---- */
static struct { uint8_t misc, seq[5], crtc[25], gfx[9], attr[21]; } text_mode;

static uint8_t get(uint16_t port, uint8_t index) { outb(port, index); return inb(port + 1); }
static void set(uint16_t port, uint8_t index, uint8_t v) { outb(port, index); outb(port + 1, v); }

static void registers_save(void) {
    text_mode.misc = inb(0x3CC);
    for (int i = 0; i < 5; i++) text_mode.seq[i] = get(0x3C4, i);
    for (int i = 0; i < 25; i++) text_mode.crtc[i] = get(0x3D4, i);
    for (int i = 0; i < 9; i++) text_mode.gfx[i] = get(0x3CE, i);
    for (int i = 0; i < 21; i++) {
        inb(0x3DA);
        outb(0x3C0, i);
        text_mode.attr[i] = inb(0x3C1);
    }
    inb(0x3DA);
    outb(0x3C0, 0x20);
}

static void registers_restore(void) {
    outb(0x3C2, text_mode.misc);
    set(0x3C4, 0, 1);
    for (int i = 1; i < 5; i++) set(0x3C4, i, text_mode.seq[i]);
    set(0x3C4, 0, 3);
    set(0x3D4, 0x11, get(0x3D4, 0x11) & 0x7F);  /* unlock the first eight */
    for (int i = 0; i < 25; i++) set(0x3D4, i, text_mode.crtc[i]);
    for (int i = 0; i < 9; i++) set(0x3CE, i, text_mode.gfx[i]);
    for (int i = 0; i < 21; i++) {
        inb(0x3DA);
        outb(0x3C0, i);
        outb(0x3C0, text_mode.attr[i]);
    }
    inb(0x3DA);
    outb(0x3C0, 0x20);
}

/* ---- the card ---- */
enum { VBE_ID, VBE_W, VBE_H, VBE_BITS, VBE_ENABLE, VBE_BANK, VBE_VIRTUAL_W, VBE_VIRTUAL_H, VBE_X, VBE_Y, VBE_MEMORY };
static void vbe_set(uint16_t index, uint16_t v) { outw(0x1CE, index); outw(0x1CF, v); }
static uint16_t vbe_get(uint16_t index) { outw(0x1CE, index); return inw(0x1CF); }

static uint32_t find_video(void) {              /* address of its memory, or 0 */
    if ((vbe_get(VBE_ID) & 0xFFF0) != 0xB0C0) return 0;
    for (uint32_t dev = 0; dev < 32; dev++) {
        uint32_t at = 0x80000000u | dev << 11;
        outl(0xCF8, at);
        if (inl(0xCFC) != 0x11111234) continue;
        outl(0xCF8, at | 0x10);
        return inl(0xCFC) & ~15u;
    }
    return 0;
}

static void mode_off(void) {
    vbe_set(VBE_ENABLE, 0);
    registers_restore();
    console_hide(false);
}

bool screen_open(int w, int h) {
    static uint32_t at, mapped;                 /* the card's memory */
    if (w < 640 || h < 480 || w > 2560 || h > 1600 || w % 8) return false;
    uint32_t f = irq_save();                    /* being killed halfway would lose the buffer */
    bool first = !screen_owner;
    if (!first && (screen_owner != task_pid() || (draw_buffer && gfx_w == w && gfx_h == h))) {
        first = screen_owner == task_pid();
        irq_restore(f);
        return first;
    }
    if (!at) at = find_video();
    uint32_t skip = (SKIP + w * 4 - 1) / (w * 4), size = (h + skip) * w * 4;
    bool ok = at && size <= vbe_get(VBE_MEMORY) * 65536u;
    if (ok && size > mapped && (ok = memory_map_device(at, size))) mapped = size;
    /* On pages of its own: its owner can write there. */
    void *room = ok ? kmalloc(w * h * 4 + 2 * PAGE_SIZE) : NULL;
    if (!room) { irq_restore(f); return false; }
    uint32_t *buffer = (uint32_t *)(((uint32_t)room + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1));
    memset(buffer, 0, (w * h * 4 + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1));
    screen_owner = task_pid();
    draw_buffer = buffer;
    kfree(block);
    block = room;
    video = (uint32_t *)at + skip * w;
    gfx_w = w;
    gfx_h = h;
    if (mouse_x >= w) mouse_x = w - 1;
    if (mouse_y >= h) mouse_y = h - 1;
    shape = 0;
    draw_clip(0, 0, w, h);
    if (first) {
        registers_save();
        console_hide(true);
    }
    vbe_set(VBE_ENABLE, 0);
    vbe_set(VBE_W, w);
    vbe_set(VBE_H, h);
    vbe_set(VBE_BITS, 32);
    vbe_set(VBE_ENABLE, 0xC1);                  /* on, linear, keep the memory */
    vbe_set(VBE_VIRTUAL_W, w);
    vbe_set(VBE_X, 0);
    vbe_set(VBE_Y, skip);
    irq_restore(f);
    screen_show(0, 0, w, h);
    return true;
}

/* Also from interrupts and when the kernel panics. */
void screen_close(void) {
    uint32_t f = irq_save();
    if (screen_owner && draw_buffer) {
        mode_off();
        draw_buffer = NULL;
        kfree(block);
        block = NULL;
        console_free();
    }
    screen_owner = 0;
    irq_restore(f);
}

void screen_panic(void) {                       /* touches no memory that may be damaged */
    if (screen_owner && draw_buffer) mode_off();
    screen_owner = 0;
}

/* ---- showing the buffer, with the pointer on top ---- */
static const char pointers[5][POINTER_H][POINTER_W + 1] = { {
    "#           ", "##          ", "#.#         ", "#..#        ", "#...#       ", "#....#      ",
    "#.....#     ", "#......#    ", "#.......#   ", "#........#  ", "#.........# ", "#......#####",
    "#...#..#    ", "#..# #..#   ", "#.#  #..#   ", "##    #..#  ", "#     #..#  ", "       #..# ",
    "       ###  " }, {
    "     ##        ", "    #..#       ", "    #..#       ", "    #..#       ", "    #..#       ", "    #..###     ",
    "    #..#..###  ", "    #..#..#..# ", " ## #..#..#..##", "#..##..#..#..#.", "#...#........#.", " #..#..........", "  #............",
    "  #...........#", "   #..........#", "   #.........# ", "    #........# ", "    #........# ", "    ########## " }, {
    "     #####     ", "     #...#     ", "     #...#     ", "     #...#     ", "     #...#     ", "######...######",
    "#.............#", "#.............#", "#.............#", "######...######", "     #...#     ", "     #...#     ",
    "     #...#     ", "     #...#     ", "     #####     ", "", "", "", "" }, {
    "     #####     ", "   ##..#..##   ", "  #....#....#  ", " #...##.##...# ", " #..#..#..#..# ", "#..#...#...#..#", "#..#...#...#..#",
    "###############", "#..#...#...#..#", "#..#...#...#..#", " #..#..#..#..# ", " #...##.##...# ", "  #....#....#  ", "   ##..#..##   ",
    "     #####     ", "", "", "", "" }, {
    "###############", "#.............#", "#.............#", "#..#########..#", "#..#       #..#", "#..#       #..#", "#..#       #..#",
    "#..#       #..#", "#..#       #..#", "#..#       #..#", "#..#       #..#", "#..#########..#", "#.............#", "#.............#",
    "###############", "", "", "", "" } };
static const int tips[5] = { 0, 5, 7, 7, 7 }, tip_rows[5] = { 0, 0, 7, 7, 7 };     /* the pixel that points */

static void show_row(int x0, int x1, int y) {   /* with interrupts off */
    uint32_t *to = video + y * gfx_w;
    memcpy(to + x0, draw_buffer + y * gfx_w + x0, (x1 - x0) * 4);
    int top = mouse_y - tip_rows[shape];
    if (y < top || y >= top + POINTER_H) return;
    for (int i = 0; i < POINTER_W; i++) {
        int x = mouse_x - tips[shape] + i;
        char c = pointers[shape][y - top][i];
        if (x >= x0 && x < x1 && c && c != ' ') to[x] = c == '#' ? 0x000000 : 0xFFFFFF;
    }
}

void screen_show(int x, int y, int w, int h) {
    int x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int x1 = w > gfx_w - x ? gfx_w : x + w, y1 = h > gfx_h - y ? gfx_h : y + h;
    for (int j = y0; x0 < x1 && j < y1; j++) {
        uint32_t f = irq_save();
        if (draw_buffer) show_row(x0, x1, j);
        irq_restore(f);
    }
}

void screen_pointer(int to) {
    if (to == shape || to < 0 || to > 4) return;
    uint32_t f = irq_save();
    int old = shape;
    shape = to;
    screen_show(mouse_x - tips[old], mouse_y - tip_rows[old], POINTER_W, POINTER_H);
    screen_show(mouse_x - tips[to], mouse_y - tip_rows[to], POINTER_W, POINTER_H);
    irq_restore(f);
}

/* ---- events for the owner ---- */
static struct screen_event events[256];
static volatile uint32_t head, tail;
#define EVENTS (sizeof events / sizeof *events)

static void push(int kind, int value) {         /* with interrupts off */
    struct screen_event *last = &events[(head - 1) % EVENTS];
    if (kind == EVENT_MOVE && head != tail && last->kind == EVENT_MOVE) {
        last->x = mouse_x;                      /* only the latest position matters */
        last->y = mouse_y;
        return;
    }
    if (head - tail == EVENTS) return;
    events[head++ % EVENTS] = (struct screen_event){ kind, mouse_x, mouse_y, value };
    task_wake(&activity);
}

void screen_key(int key) { push(EVENT_KEY, key); }
void screen_layout(void) { push(EVENT_LAYOUT, 0); }

bool screen_event(struct screen_event *e) {
    uint32_t f = irq_save();
    bool any = head != tail;
    if (any) *e = events[tail++ % EVENTS];
    irq_restore(f);
    return any;
}

/* Waits for an event, new text in the console, a question for the administrator, or a change in /windows. */
bool screen_wait(uint32_t files_seen, uint32_t ms) {
    static uint32_t asked;
    uint32_t f = irq_save(), end = uptime_ticks() + ms / (1000 / TIMER_HZ) + 1;
    bool stop = false;
    while (head == tail && console_changes == console_seen && fs_changes("/windows") == files_seen && asked == admin_count
           && (int32_t)(end - uptime_ticks()) > 0 && !(stop = task_interrupted())) task_wait_until(&activity, end);
    bool text = console_changes != console_seen;
    console_seen = console_changes;
    asked = admin_count;
    irq_restore(f);
    return text && !stop;
}

/* ---- the mouse (PS/2) ---- */
static bool wait_ready(int bit, int want) {
    for (int i = 0; i < 100000; i++) if ((inb(0x64) >> bit & 1) == want) return true;
    return false;
}
static void controller(uint8_t v) { wait_ready(1, 0); outb(0x64, v); }
static int answer(void) { return wait_ready(0, 1) ? inb(0x60) : -1; }
static int tell_mouse(uint8_t v) { controller(0xD4); wait_ready(1, 0); outb(0x60, v); return answer(); }

static int packet_size = 3;

static void mouse_irq(void) {
    static uint8_t packet[4];
    static int n;
    static uint32_t last;
    if (!(inb(0x64) & 1)) return;
    uint8_t byte = inb(0x60);
    if (uptime_ticks() - last > TIMER_HZ / 4) n = 0;    /* a byte was lost: start again */
    last = uptime_ticks();
    if (!n && !(byte & 8)) return;
    packet[n++] = byte;
    if (n < packet_size) return;
    n = 0;
    if (!screen_owner || !draw_buffer) return;
    int dx = packet[0] & 0xC0 ? 0 : packet[1] - (packet[0] << 4 & 0x100);
    int dy = packet[0] & 0xC0 ? 0 : packet[2] - (packet[0] << 3 & 0x100);
    int old_x = mouse_x, old_y = mouse_y;
    mouse_x += dx;
    mouse_y -= dy;
    mouse_x = mouse_x < 0 ? 0 : mouse_x >= gfx_w ? gfx_w - 1 : mouse_x;
    mouse_y = mouse_y < 0 ? 0 : mouse_y >= gfx_h ? gfx_h - 1 : mouse_y;
    if (mouse_x != old_x || mouse_y != old_y) {
        screen_show(old_x - tips[shape], old_y - tip_rows[shape], POINTER_W, POINTER_H);
        screen_show(mouse_x - tips[shape], mouse_y - tip_rows[shape], POINTER_W, POINTER_H);
        push(EVENT_MOVE, 0);
    }
    int buttons = packet[0] & 7;
    for (int b = 0; b < 3; b++)
        if ((buttons ^ mouse_buttons) >> b & 1) push(buttons >> b & 1 ? EVENT_PRESS : EVENT_RELEASE, b | keyboard_mods());
    mouse_buttons = buttons;
    if (packet_size == 4 && packet[3]) push(EVENT_WHEEL, (int8_t)packet[3]);
}

void mouse_init(void) {                         /* with interrupts off */
    controller(0xA8);
    controller(0x20);
    int config = answer();
    if (config < 0) return;
    controller(0x60);
    wait_ready(1, 0);
    outb(0x60, (config | 2) & ~0x20);
    if (tell_mouse(0xF6) != 0xFA) return;
    static const uint8_t wheel[] = { 0xF3, 200, 0xF3, 100, 0xF3, 80, 0xF2 };  /* asks for the wheel */
    for (size_t i = 0; i < sizeof wheel; i++) tell_mouse(wheel[i]);
    if (answer() == 3) packet_size = 4;
    tell_mouse(0xF4);
    irq_install(12, mouse_irq);
}
