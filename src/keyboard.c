/* The PS/2 keyboard: keyboard layouts, which are files in /lib/keyboards, and the
 * lines "keyboard:" and "switch:" of the file /home/settings/general that choose them.
 *
 * A layout file has the parts plain:, shift: and altgr:, each with four rows of keys as
 * on a US keyboard (the extra key left of Z comes first in the last row), and dead:
 * with groups of three characters: dead key, letter, result. */
#include "kernel.h"

#define SETTINGS "/home/settings/general"
#define LAYOUTS "/lib/keyboards"
#define MAX_LAYOUTS 8
#define KEYS 0x59
enum { PLAIN, SHIFT, ALTGR, LEVELS };

struct dead { uint16_t mark, base, result; };
struct layout {
    char name[8];
    uint16_t keys[LEVELS][KEYS];
    struct dead *dead;
    int dead_count;
};

static const uint8_t rows[4][15] = {            /* scancodes, from left to right */
    { 0x29, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13 },
    { 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x1B, 0x2B },
    { 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28 },
    { 0x56, 0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35 } };
static const char us[] =                        /* built in, in case the file is lost */
    "plain:\n`1234567890-=\nqwertyuiop[]\\\nasdfghjkl;'\n<zxcvbnm,./\n"
    "shift:\n~!@#$%^&*()_+\nQWERTYUIOP{}|\nASDFGHJKL:\"\n>ZXCVBNM<>?\n";

static struct layout layouts[MAX_LAYOUTS], base;
static int count = 1, current;
static enum { ALT_SHIFT, CTRL_SHIFT, CTRL_SPACE, NEVER } switch_keys;
static uint32_t pending;                        /* the dead key before this one */

static void parse(const char *text, size_t size, struct layout *l) {
    static const char *const titles[] = { "plain:", "shift:", "altgr:", "dead:" };
    const char *end = text + size;
    int part = -1, row = 0, cap = 0;
    memset(l->keys, 0, sizeof l->keys);
    l->dead = NULL;
    l->dead_count = 0;
    while (text < end) {
        const char *stop = text;
        while (stop < end && *stop != '\n') stop++;
        bool title = false;
        for (int i = 0; i < 4; i++)
            if ((size_t)(stop - text) == strlen(titles[i]) && !memcmp(text, titles[i], stop - text)) part = i, row = 0, title = true;
        if (title || part < 0) { text = stop + 1; continue; }
        if (part < LEVELS) {
            for (int i = 0; text < stop; i++) {
                uint32_t c = utf8_next(&text, stop);
                if (row < 4 && i < 15 && rows[row][i] && c > ' ' && c < 0xFFFD) l->keys[part][rows[row][i]] = c;
            }
            row++;
        } else while (text < stop) {
            while (text < stop && *text == ' ') text++;
            uint32_t c[3] = { 0 };
            for (int i = 0; text < stop && *text != ' '; i++) {
                uint32_t v = utf8_next(&text, stop);
                if (i < 3) c[i] = v;
            }
            if (!c[2] || l->dead_count >= 1000) continue;
            if (l->dead_count == cap) {
                struct dead *more = kmalloc((cap + 64) * sizeof *more);
                if (!more) return;
                if (cap) memcpy(more, l->dead, cap * sizeof *more);
                kfree(l->dead);
                l->dead = more;
                cap += 64;
            }
            l->dead[l->dead_count++] = (struct dead){ c[0], c[1], c[2] };
        }
        text = stop + 1;
    }
}

/* ---- the settings file: "name: value" lines ---- */
bool setting(const char *name, char *out, size_t cap) {
    size_t size, len = strlen(name);
    char *text = fs_read(SETTINGS, &size);
    bool found = false;
    for (const char *line = text; line && *line && !found;) {
        const char *end = line;
        while (*end && *end != '\n') end++;
        if ((size_t)(end - line) > len && !memcmp(line, name, len) && line[len] == ':') {
            const char *from = line + len + 1;
            while (from < end && *from == ' ') from++;
            while (end > from && end[-1] == ' ') end--;
            size_t n = end - from < (int)cap - 1 ? (size_t)(end - from) : cap - 1;
            memcpy(out, from, n);
            out[n] = 0;
            found = true;
        }
        while (*end && *end != '\n') end++;
        line = *end ? end + 1 : end;
    }
    kfree(text);
    return found;
}

/* Puts the settings into effect if they, or the layouts, have changed. */
void keyboard_update(void) {
    static uint32_t seen_settings, seen_layouts;
    uint32_t s = fs_changes(SETTINGS), l = fs_changes(LAYOUTS);
    if (s == seen_settings && l == seen_layouts) return;
    seen_settings = s;
    seen_layouts = l;

    static struct layout fresh[MAX_LAYOUTS];
    char names[80], how[16];
    int n = 0;
    if (!setting("keyboard", names, sizeof names)) strlcpy(names, "us", sizeof names);
    for (char *p = names; *p && n < MAX_LAYOUTS;) {
        while (*p == ' ' || *p == ',') p++;
        char *name = p;
        while (*p && *p != ' ' && *p != ',') p++;
        if (*p) *p++ = 0;
        char path[PATH_CAP];
        size_t size;
        if (!*name || strlen(name) >= sizeof fresh[n].name || !path_join(LAYOUTS, name, path)) continue;
        char *text = fs_read(path, &size);
        if (!text && strcmp(name, "us")) continue;
        parse(text ? text : us, text ? size : sizeof us - 1, &fresh[n]);
        kfree(text);
        strlcpy(fresh[n++].name, name, sizeof fresh[0].name);
    }
    if (!n) {
        parse(us, sizeof us - 1, &fresh[0]);
        strlcpy(fresh[n++].name, "us", sizeof fresh[0].name);
    }
    int keys = ALT_SHIFT;
    if (setting("switch", how, sizeof how))
        keys = !strcmp(how, "ctrl+shift") ? CTRL_SHIFT : !strcmp(how, "ctrl+space") ? CTRL_SPACE : !strcmp(how, "none") ? NEVER : ALT_SHIFT;

    struct dead *old[MAX_LAYOUTS];
    uint32_t f = irq_save();
    static bool started;                        /* at the start, the first one is used */
    int stay = 0;                               /* the layout in use, if it is still there */
    if (started) for (int i = 0; i < n; i++) if (!strcmp(fresh[i].name, layouts[current].name)) stay = i;
    for (int i = 0; i < MAX_LAYOUTS; i++) old[i] = i < count ? layouts[i].dead : NULL;
    memcpy(layouts, fresh, sizeof layouts);
    count = n;
    current = stay;
    started = true;
    switch_keys = keys;
    pending = 0;
    irq_restore(f);
    for (int i = 0; i < MAX_LAYOUTS; i++) kfree(old[i]);
    keyboard_select(stay);
}

const char *keyboard_name(int i) {              /* -1: the one in use; NULL: no such */
    return i < 0 ? layouts[current].name : i < count ? layouts[i].name : NULL;
}

void keyboard_select(int i) {
    uint32_t f = irq_save();
    current = i % count;
    pending = 0;
    console_label(layouts[current].name);
    if (screen_owner) screen_layout();
    irq_restore(f);
}

/* ---- keys ---- */
static uint32_t upper(uint32_t c) {
    if (c >= 'a' && c <= 'z') return c - 32;
    if (c == 0xFF) return 0x178;
    if (c >= 0xE0 && c <= 0xFE && c != 0xF7) return c - 32;
    if ((c >= 0x100 && c < 0x131) || (c >= 0x132 && c < 0x138) || (c >= 0x14A && c < 0x178) || (c >= 0x460 && c < 0x482) || (c >= 0x48A && c < 0x4C0)
        || (c >= 0x4D0 && c < 0x530)) return c & ~1u;
    if ((c >= 0x139 && c < 0x149) || (c >= 0x179 && c < 0x17F)) return c & 1 ? c : c - 1;
    if (c == 0x3AC) return 0x386;
    if (c >= 0x3AD && c <= 0x3AF) return c - 37;
    if (c == 0x3C2) return 0x3A3;
    if (c >= 0x3B1 && c <= 0x3CB) return c - 32;
    if (c == 0x3CC) return 0x38C;
    if (c == 0x3CD || c == 0x3CE) return c - 63;
    if (c >= 0x430 && c <= 0x44F) return c - 32;
    if (c >= 0x450 && c <= 0x45F) return c - 80;
    if (c >= 0x561 && c <= 0x586) return c - 48;
    return c;
}

/* The keyboard goes to the program that owns the screen, if there is one. */
static void typed(uint32_t key) {
    if (screen_owner) screen_key(key);
    else input_push(key);
}

static bool is_dead(const struct layout *l, uint32_t c) {
    for (int i = 0; i < l->dead_count; i++) if (l->dead[i].mark == c) return true;
    return false;
}

static void character(const struct layout *l, uint32_t c) {
    if (pending) {
        uint32_t mark = pending;
        pending = 0;
        if (c == ' ' || c == mark) { typed(mark); return; }
        for (int i = 0; i < l->dead_count; i++) {
            if (l->dead[i].mark != mark || l->dead[i].base != c) continue;
            c = l->dead[i].result;
            if (is_dead(l, c)) pending = c;     /* such as diaeresis, then acute */
            else typed(c);
            return;
        }
        typed(mark);
    }
    if (is_dead(l, c)) pending = c;
    else typed(c);
}

static bool lshift, rshift, lctrl, rctrl;
uint32_t keyboard_mods(void) { return (lshift || rshift ? KEY_SHIFT : 0) | (lctrl || rctrl ? KEY_CTRL : 0); }

static uint32_t latin(const struct layout *l, uint8_t key) {    /* the letter a to z, in any alphabet; or 0 */
    uint32_t c = l->keys[PLAIN][key];
    if (c < 'a' || c > 'z') c = base.keys[PLAIN][key];
    return c >= 'a' && c <= 'z' ? c : 0;
}

static void keyboard_irq(void) {
    static bool alt, altgr, super, caps, num = true, extended;
    static enum { NOT, BY_ALT, BY_SUPER } switching;    /* Alt+Tab or Super+Tab was pressed, and Alt or Super is still down */
    static bool super_alone;                    /* no other key since it went down */
    static bool chord;                          /* only the keys for switching have been pressed */
    static bool entered;                        /* Super+Enter, and Enter is still down: it doesn't repeat */
    uint8_t code = inb(0x60);
    if (code == 0xE0) { extended = true; return; }
    if (code >= 0xE1) return;
    uint8_t key = code & 0x7F;
    bool down = !(code & 0x80), ext = extended, modifier = true;
    extended = false;
    if (ext && (key == 0x2A || key == 0x36)) return;    /* sent around the arrow keys */
    const struct layout *l = &layouts[current];

    bool was_alt = alt || altgr, was_shift = lshift || rshift, was_ctrl = lctrl || rctrl;
    if (key == 0x2A) lshift = down;
    else if (key == 0x36) rshift = down;
    else if (key == 0x1D) *(ext ? &rctrl : &lctrl) = down;
    else if (key == 0x38) *(ext ? &altgr : &alt) = down;
    else modifier = false;
    bool shift = lshift || rshift, ctrl = lctrl || rctrl;
    if (ext && (key == 0x5B || key == 0x5C)) {
        if (down) super_alone = !super || super_alone;      /* again and again while it is held */
        else if (super_alone && screen_owner) screen_key(KEY_SUPER);
        super = down;
        chord = false;
        if (!down && switching == BY_SUPER) {
            switching = NOT;
            if (screen_owner) screen_key(KEY_ALT);
        }
        return;
    }
    if (down) super_alone = false;
    if (switching == BY_ALT && !alt) {
        switching = NOT;
        if (screen_owner) screen_key(KEY_ALT);
    }
    if (modifier) {
        /* Switches when a key is let go, so that Alt + Shift + X can mean something else. */
        bool other = switch_keys == ALT_SHIFT ? was_alt : was_ctrl;
        if (down) {
            other = switch_keys == ALT_SHIFT ? (alt || altgr) && !ctrl : ctrl && !(alt || altgr);
            chord = shift && other && switch_keys <= CTRL_SHIFT;
        } else {
            if (chord && was_shift && other) keyboard_select(current + 1);
            chord = false;
        }
        return;
    }
    chord = false;
    if (key == 0x1C && !down) entered = false;
    if (!down) return;
    if (key == 0x3A) { caps = !caps; return; }
    if (key == 0x45) { num = !num; return; }
    if (key == 0x58) { if (screen_owner) task_kill(screen_owner); return; } /* F12: back to text, always */

    uint32_t mods = keyboard_mods();
    if (super) {
        if (!screen_owner) return;
        if (key == 0x0F) {
            switching = BY_SUPER;
            screen_key(KEY_ALT | (mods & KEY_SHIFT) | '\t');
        } else if (key == 0x01 && switching) screen_key(27);
        else if (key == 0x1C) {
            if (!entered) screen_key(KEY_SUPER | '\n');
            entered = true;
        }
        else {
            uint32_t c = ext ? key == 0x48 ? KEY_UP : key == 0x50 ? KEY_DOWN : key == 0x4B ? KEY_LEFT : key == 0x4D ? KEY_RIGHT : 0
                : key >= 0x02 && key <= 0x0B ? (uint32_t)"1234567890"[key - 0x02]       /* also where these keys give other characters */
                : key < KEYS ? latin(l, key) : 0;
            if (c) screen_key(KEY_SUPER | (mods & KEY_SHIFT) | c);
        }
        return;
    }
    if ((ext && key == 0x5D) || (key == 0x44 && !ext && shift && !ctrl)) {      /* what the right button of the mouse does */
        if (screen_owner) { screen_key(KEY_MENU); return; }
    }
    if (alt && key == 0x3E && screen_owner) { screen_key(KEY_ALT | (KEY_F1 + 3)); return; }
    if (((key >= 0x3B && key <= 0x44) || key == 0x57) && !ext) { typed((key == 0x57 ? KEY_F11 : KEY_F1 + key - 0x3B) | mods); return; }
    if (alt && key == 0x0F && screen_owner) {
        switching = BY_ALT;
        screen_key(KEY_ALT | (mods & KEY_SHIFT) | '\t');
        return;
    }
    if (key == 0x1C) { typed('\n'); return; }
    if (key == 0x35 && ext) { typed('/'); return; }
    if (key >= 0x47 && key <= 0x53) {           /* the number pad, or the separate keys that share its codes */
        static const uint32_t keys[] = { KEY_HOME, KEY_UP, KEY_PGUP, 0, KEY_LEFT, 0, KEY_RIGHT, 0, KEY_END, KEY_DOWN, KEY_PGDN, KEY_INSERT, KEY_DELETE };
        char digit = "789-456+1230."[key - 0x47];
        if (!ext && (num || digit == '-' || digit == '+' || digit == '5')) typed(digit);
        else if (keys[key - 0x47]) typed(keys[key - 0x47] | mods);
        return;
    }
    if (ext || key >= KEYS) return;
    switch (key) {
    case 0x01: typed(27); return;
    case 0x0E: typed('\b'); return;
    case 0x0F: typed(shift ? KEY_SHIFT | '\t' : '\t'); return;
    case 0x37: typed('*'); return;
    case 0x39:
        if (ctrl && switch_keys == CTRL_SPACE) keyboard_select(current + 1);
        else if (pending) character(l, ' ');
        else typed(' ');
        return;
    }
    if (ctrl && !altgr) {                       /* the same keys in every alphabet */
        uint32_t c = latin(l, key);
        if (screen_owner && (c == 'h' || c == 'i' || c == 'j' || c == 'm')) typed(KEY_CTRL | c);
        else if (screen_owner && shift && (c == 'c' || c == 'v')) typed(KEY_SHIFT | (c & 0x1F));     /* copy and paste, in a terminal */
        else if (c) typed(c & 0x1F);
        else if (key == 0x2B) typed(0x1C);
        return;
    }
    uint32_t plain = l->keys[PLAIN][key], shifted = l->keys[SHIFT][key];
    bool letter = shifted != plain && (upper(plain) == shifted || (plain == 'i' && shifted == 0x130) || (plain == 0x131 && shifted == 'I'));
    uint32_t c = altgr && l->keys[ALTGR][key] ? l->keys[ALTGR][key] : shift != (caps && letter) ? shifted : plain;
    if (altgr && shift && upper(c) != c) c = upper(c);
    if (c) character(l, c);
}

void keyboard_init(void) {
    parse(us, sizeof us - 1, &base);
    layouts[0] = base;
    strlcpy(layouts[0].name, "us", sizeof layouts[0].name);
    irq_install(1, keyboard_irq);
}
