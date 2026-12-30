/* _re: the matcher behind /lib/re.py, which compiles patterns to code for it.
 *
 * The code is an array of 32-bit integers: number of registers, number of
 * groups, instructions. Registers 2n and 2n+1 hold where group n starts and
 * ends, then comes the number of the last group closed, then loop counters.
 * Jumps are relative to the instruction after them. Python code can pass any
 * numbers here, so every access is checked. Positions are byte offsets. */
#include <string.h>
#include "py/binary.h"
#include "py/runtime.h"
#include "py/stackctrl.h"

enum {
    OP_MATCH, OP_CHAR, OP_CHAR_I, OP_ANY, OP_ALL, OP_SET,       /* 0-5 */
    OP_JUMP, OP_SPLIT, OP_START, OP_END, OP_AT, OP_BACK,        /* 6-11 */
    OP_LOOK, OP_REPEAT, OP_INIT, OP_LOOP, OP_ENTER, OP_IF,      /* 12-17 */
};
enum { AT_STRING_START, AT_LINE_START, AT_STRING_END, AT_LINE_END, AT_LAST_LINE_END, AT_WORD, AT_NOT_WORD, AT_FAIL };
enum { LOOK_AHEAD, LOOK_NOT, LOOK_ATOMIC };
enum { UNDO, CHOICE, GREEDY, LAZY };

struct saved { int32_t kind, a, b, c; };
enum { CHUNK = 4096, MAX_CHUNKS = 256 };

struct matcher {
    const int32_t *code;
    int code_len;
    const byte *text;
    int len;
    bool bytes, whole;
    int not_empty_at;
    int32_t *regs;
    int nregs, ngroups;
    struct saved *stack[MAX_CHUNKS]; /* the first chunk grows up to the size of the others */
    size_t depth, room;
    unsigned steps;
};

static MP_NORETURN void bad_code(void) {
    mp_raise_ValueError(MP_ERROR_TEXT("bad regular expression code"));
}

static int32_t code_at(struct matcher *m, int pc) {
    if (pc < 0 || pc >= m->code_len) bad_code();
    return m->code[pc];
}

static int32_t *reg(struct matcher *m, int n) {
    if (n < 0 || n >= m->nregs) bad_code();
    return &m->regs[n];
}

static struct saved *saved_at(struct matcher *m, size_t i) { return &m->stack[i / CHUNK][i % CHUNK]; }

static void push(struct matcher *m, int kind, int a, int b, int c) {
    if (m->depth == m->room) {
        if (m->room < CHUNK) {
            m->stack[0] = m_renew(struct saved, m->stack[0], m->room, m->room * 2);
            m->room *= 2;
        } else {
            if (m->room == CHUNK * MAX_CHUNKS) mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("regular expression too complex"));
            m->stack[m->room / CHUNK] = m_new(struct saved, CHUNK);
            m->room += CHUNK;
        }
    }
    *saved_at(m, m->depth++) = (struct saved){ kind, a, b, c };
}

static void set_reg(struct matcher *m, int n, int value) {
    int32_t *r = reg(m, n);
    push(m, UNDO, n, *r, 0);
    *r = value;
}

/* The character at pos, which must be before the end, and where the next one starts. */
static unichar char_at(struct matcher *m, int pos, int *next) {
    byte c = m->text[pos++];
    unichar u = c;
    if (!m->bytes && c >= 0xc0) {
        u = c & (c >= 0xf0 ? 7 : c >= 0xe0 ? 15 : 31);
        while (pos < m->len && (m->text[pos] & 0xc0) == 0x80) u = u << 6 | (m->text[pos++] & 0x3f);
    }
    *next = pos;
    return u;
}

static int step_back(struct matcher *m, int pos) {
    pos--;
    if (!m->bytes) while (pos > 0 && (m->text[pos] & 0xc0) == 0x80) pos--;
    return pos;
}

static unichar lower(unichar c) {
    if (c >= 'A' && c <= 'Z') return c + 32;
    if (c < 0xc0) return c;
    if (c <= 0xde && c != 0xd7) return c + 32;
    if (c >= 0x391 && c <= 0x3a9) return c + 32;
    if (c == 0x3c2) return 0x3c3;
    if (c >= 0x410 && c <= 0x42f) return c + 32;
    if (c >= 0x400 && c <= 0x40f) return c + 80;
    return c;
}

static unichar upper(unichar c) {
    if (c >= 'a' && c <= 'z') return c - 32;
    if (c < 0xe0) return c;
    if (c <= 0xfe && c != 0xf7) return c - 32;
    if (c >= 0x3b1 && c <= 0x3c9) return c == 0x3c2 ? 0x3a3 : c - 32;
    if (c >= 0x430 && c <= 0x44f) return c - 32;
    if (c >= 0x450 && c <= 0x45f) return c - 80;
    return c;
}

/* Without Unicode tables: beyond ASCII all but the common symbols are letters. */
static bool is_word(unichar c, bool ascii) {
    if (c < 128) return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
    if (ascii || c < 0xaa) return false;
    if (c < 0xc0) return c == 0xaa || c == 0xb2 || c == 0xb3 || c == 0xb5 || c == 0xb9 || c == 0xba || (c >= 0xbc && c <= 0xbe);
    return c != 0xd7 && c != 0xf7 && !(c >= 0x2000 && c < 0x2c00) && !(c >= 0x3000 && c < 0x3005) &&
        !(c >= 0x3008 && c < 0x3020) && !(c >= 0xe000 && c < 0xf900) && c < 0x1f000;
}

static bool is_space(unichar c, bool ascii) {
    if (c == ' ' || (c >= 9 && c <= 13)) return true;
    if (ascii) return false;
    return (c >= 0x1c && c <= 0x1f) || c == 0x85 || c == 0xa0 || (c >= 0x2000 && c <= 0x200a) || c == 0x2028 || c == 0x2029 || c == 0x202f || c == 0x3000;
}

/* Classes: 1 \d, 2 \w, 3 \s; +4 for ASCII only; +8 for the opposite. */
static bool in_class(int class, unichar c) {
    bool ascii = class & 4, r;
    switch (class & 3) {
    case 1: r = c >= '0' && c <= '9'; break;
    case 2: r = is_word(c, ascii); break;
    case 3: r = is_space(c, ascii); break;
    default: bad_code();
    }
    return r != !!(class & 8);
}

static bool in_ranges(struct matcher *m, int pc, int n, unichar c) {
    for (int i = 0; i < n; i++, pc += 2) {
        int32_t lo = m->code[pc], hi = m->code[pc + 1];
        if (lo < 0 ? in_class(-lo, c) : (int32_t)c >= lo && (int32_t)c <= hi) return true;
    }
    return false;
}

/* Length of the instruction for one character at pc. */
static int single_len(struct matcher *m, int pc) {
    switch (code_at(m, pc)) {
    case OP_CHAR: case OP_CHAR_I: code_at(m, pc + 1); return 2;
    case OP_ANY: case OP_ALL: return 1;
    case OP_SET: {
        int n = code_at(m, pc + 2);
        if (n < 0 || n > m->code_len) bad_code();
        code_at(m, pc + 2 + 2 * n);
        return 3 + 2 * n;
    }
    default: bad_code();
    }
}

/* Matches that instruction, already checked by single_len(); returns the next position or -1. */
static int single(struct matcher *m, int pc, int pos) {
    if (pos >= m->len) return -1;
    int next;
    unichar c = char_at(m, pos, &next);
    const int32_t *code = &m->code[pc];
    bool ok;
    switch (code[0]) {
    case OP_CHAR: ok = c == (unichar)code[1]; break;
    case OP_CHAR_I: ok = lower(c) == (unichar)code[1]; break;
    case OP_ANY: ok = c != '\n'; break;
    case OP_ALL: ok = true; break;
    default:
        ok = in_ranges(m, pc + 3, code[2], c);
        if (!ok && code[1] & 2) ok = in_ranges(m, pc + 3, code[2], lower(c)) || in_ranges(m, pc + 3, code[2], upper(c));
        ok = ok != (code[1] & 1);
    }
    return ok ? next : -1;
}

static bool word_before(struct matcher *m, int pos, bool ascii) {
    int next;
    return pos > 0 && is_word(char_at(m, step_back(m, pos), &next), ascii);
}

static bool at(struct matcher *m, int what, int pos) {
    int next;
    bool ascii = what & 16 || m->bytes;
    switch (what & 15) {
    case AT_STRING_START: return pos == 0;
    case AT_LINE_START: return pos == 0 || m->text[pos - 1] == '\n';
    case AT_STRING_END: return pos == m->len;
    case AT_LINE_END: return pos == m->len || m->text[pos] == '\n';
    case AT_LAST_LINE_END: return pos == m->len || (pos == m->len - 1 && m->text[pos] == '\n');
    case AT_WORD: case AT_NOT_WORD: {
        bool after = pos < m->len && is_word(char_at(m, pos, &next), ascii);
        return (word_before(m, pos, ascii) != after) == ((what & 15) == AT_WORD);
    }
    case AT_FAIL: return false;
    default: bad_code();
    }
}

/* Runs from pc at pos until OP_MATCH. Returns the end position or -1; if it
 * fails, all it did to the registers has been undone. */
static int run(struct matcher *m, int pc, int pos, bool outer) {
    MP_STACK_CHECK();
    size_t base = m->depth;
    for (;;) {
        if (!(++m->steps & 0xfff)) mp_handle_pending(true);
#ifdef PLANPI_HOST
        if (m->steps > 100000) mp_raise_ValueError(NULL); /* damaged patterns may loop for ever */
#endif
        int op = code_at(m, pc), next;
        switch (op) {
        case OP_MATCH:
            if (outer && ((m->whole && pos != m->len) || pos == m->not_empty_at)) goto fail;
            return pos;
        case OP_CHAR: case OP_CHAR_I: case OP_ANY: case OP_ALL: case OP_SET: {
            int n = single_len(m, pc);
            next = single(m, pc, pos);
            if (next < 0) goto fail;
            pos = next;
            pc += n;
            continue;
        }
        case OP_JUMP:
            pc += 2 + code_at(m, pc + 1);
            continue;
        case OP_SPLIT: /* goes on, and later tries the target; or the reverse if [2] */
            next = pc + 3 + code_at(m, pc + 1);
            pc += 3;
            if (code_at(m, pc - 1)) { int t = next; next = pc; pc = t; }
            push(m, CHOICE, next, pos, 0);
            continue;
        case OP_START: case OP_END: {
            int g = code_at(m, pc + 1);
            if (g < 0 || g >= m->ngroups) bad_code();
            set_reg(m, 2 * g + (op == OP_END), pos);
            if (op == OP_END) set_reg(m, 2 * m->ngroups, g);
            pc += 2;
            continue;
        }
        case OP_AT:
            if (!at(m, code_at(m, pc + 1), pos)) goto fail;
            pc += 2;
            continue;
        case OP_BACK: {
            int g = code_at(m, pc + 1), icase = code_at(m, pc + 2);
            if (g < 0 || g >= m->ngroups) bad_code();
            int i = m->regs[2 * g], end = m->regs[2 * g + 1];
            if (i < 0 || end < i) goto fail;
            while (i < end) {
                if (pos >= m->len) goto fail;
                unichar x = char_at(m, i, &i), y = char_at(m, pos, &pos);
                if (x != y && !(icase && lower(x) == lower(y))) goto fail;
            }
            pc += 3;
            continue;
        }
        case OP_IF: { /* group, jump if it has not matched */
            int g = code_at(m, pc + 1), skip = code_at(m, pc + 2);
            if (g < 0 || g >= m->ngroups) bad_code();
            pc += 3;
            if (m->regs[2 * g + 1] < 0) pc += skip;
            continue;
        }
        case OP_LOOK: { /* kind, characters to go back, length of what follows */
            int kind = code_at(m, pc + 1), back = code_at(m, pc + 2), skip = code_at(m, pc + 3), from = pos;
            if (skip < 0) bad_code();
            while (back > 0 && from > 0) from = step_back(m, from), back--;
            size_t mark = m->depth;
            int end = back > 0 ? -1 : run(m, pc + 4, from, false);
            if (end >= 0 && kind == LOOK_NOT) {
                while (m->depth > mark) {
                    struct saved *s = saved_at(m, --m->depth);
                    if (s->kind == UNDO) m->regs[s->a] = s->b;
                }
            } else if (end >= 0) { /* keep what it matched, forget the alternatives */
                size_t to = mark;
                for (size_t i = mark; i < m->depth; i++)
                    if (saved_at(m, i)->kind == UNDO) *saved_at(m, to++) = *saved_at(m, i);
                m->depth = to;
            }
            if ((end >= 0) == (kind == LOOK_NOT)) goto fail;
            if (kind == LOOK_ATOMIC) pos = end;
            pc += 4 + skip;
            continue;
        }
        case OP_REPEAT: { /* min, max or -1, lazy; then an instruction for one character */
            int min = code_at(m, pc + 1), max = code_at(m, pc + 2), lazy = code_at(m, pc + 3), n = 0;
            int item = pc + 4, len = single_len(m, item), least = pos;
            for (; n < min; n++) {
                if ((least = single(m, item, least)) < 0) goto fail;
                if (!(n & 0xffff)) mp_handle_pending(true);
            }
            pos = least;
            pc = item + len;
            if (lazy) {
                if (max < 0 || max > n) push(m, LAZY, item, pos, max < 0 ? -1 : max - n);
                continue;
            }
            for (; max < 0 || n < max; n++) {
                if ((next = single(m, item, pos)) < 0) break;
                pos = next;
            }
            if (pos > least) push(m, GREEDY, pc, least, pos);
            continue;
        }
        case OP_INIT: /* first of the two registers of a loop */
            set_reg(m, code_at(m, pc + 1), 0);
            set_reg(m, code_at(m, pc + 1) + 1, -1);
            pc += 2;
            continue;
        case OP_LOOP: { /* register, min, max or -1, lazy, jump to leave; OP_ENTER follows */
            int r = code_at(m, pc + 1), min = code_at(m, pc + 2), max = code_at(m, pc + 3), lazy = code_at(m, pc + 4);
            int leave = pc + 6 + code_at(m, pc + 5), count = *reg(m, r);
            pc += 6;
            if (*reg(m, r + 1) == pos || (max >= 0 && count >= max)) pc = leave;
            else if (count >= min) {
                push(m, CHOICE, lazy ? pc : leave, pos, 0);
                if (lazy) pc = leave;
            }
            continue;
        }
        case OP_ENTER: {
            int r = code_at(m, pc + 1);
            set_reg(m, r, *reg(m, r) + 1);
            set_reg(m, r + 1, pos);
            pc += 2;
            continue;
        }
        default: bad_code();
        }
    fail:
        for (;;) {
            if (m->depth == base) return -1;
            struct saved *s = saved_at(m, m->depth - 1);
            if (s->kind == UNDO) {
                m->regs[s->a] = s->b;
                m->depth--;
                continue;
            }
            if (s->kind == CHOICE) {
                pc = s->a;
                pos = s->b;
                m->depth--;
            } else if (s->kind == GREEDY) {
                pc = s->a;
                pos = s->c = step_back(m, s->c);
                if (pos <= s->b) m->depth--;
            } else {
                int item = s->a;
                next = single(m, item, s->b);
                if (next < 0) { m->depth--; continue; }
                pc = item + single_len(m, item);
                pos = s->b = next;
                if (s->c > 0 && !--s->c) m->depth--;
            }
            break;
        }
    }
}

static void get_text(mp_obj_t text, mp_buffer_info_t *b) {
    if (mp_obj_is_str(text)) {
        size_t len;
        b->buf = (void *)mp_obj_str_get_data(text, &len);
        b->len = len;
    } else mp_get_buffer_raise(text, b, MP_BUFFER_READ);
    if (b->len > 0x7ffffff0) mp_raise_ValueError(MP_ERROR_TEXT("text too long"));
}

/* run(code, text, start, end, search, whole, not_empty): the registers of the groups, or None */
static mp_obj_t re_run(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t code, text;
    mp_get_buffer_raise(args[0], &code, MP_BUFFER_READ);
    get_text(args[1], &text);
    int start = mp_obj_get_int(args[2]), end = mp_obj_get_int(args[3]);
    bool search = mp_obj_is_true(args[4]);
    if (end < 0 || end > (int)text.len) end = text.len;
    if (start < 0 || start > end) return mp_const_none;
    if (code.len < 12 || (uintptr_t)code.buf & 3) bad_code();

    struct matcher m = { .code = code.buf, .code_len = code.len / 4, .text = text.buf, .len = end,
        .bytes = !mp_obj_is_str(args[1]), .whole = mp_obj_is_true(args[5]), .not_empty_at = -1, .room = 32 };
    m.nregs = m.code[0];
    m.ngroups = m.code[1];
    if (m.ngroups < 1 || m.nregs > 100000 || m.nregs < 2 * m.ngroups + 1 || m.ngroups > 50000) bad_code();
    m.regs = m_new(int32_t, m.nregs);
    m.stack[0] = m_new(struct saved, m.room);
    if (mp_obj_is_true(args[6])) m.not_empty_at = start;
    memset(m.regs, -1, m.nregs * sizeof(int32_t));

    int literal = m.code[2] == OP_CHAR && code_at(&m, 3) < 128 ? m.code[3] : -1;
    int found = -1;
    for (;;) {
        if (search && literal >= 0) {
            const byte *p = start < end ? memchr(m.text + start, literal, end - start) : NULL;
            if (!p) break;
            start = p - m.text;
        }
        m.depth = 0;
        found = run(&m, 2, start, true);
        if (found >= 0 || !search || start >= end) break;
        char_at(&m, start, &start);
    }
    mp_obj_t result = mp_const_none;
    if (found >= 0) {
        m.regs[0] = start;
        m.regs[1] = found;
        mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(2 * m.ngroups + 1, NULL));
        for (int i = 0; i <= 2 * m.ngroups; i++) t->items[i] = MP_OBJ_NEW_SMALL_INT(m.regs[i]);
        result = MP_OBJ_FROM_PTR(t);
    }
    m_del(int32_t, m.regs, m.nregs);
    for (size_t i = 0; i < m.room; i += CHUNK) m_del(struct saved, m.stack[i / CHUNK], MIN(m.room, CHUNK));
    return result;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(re_run_obj, 7, 7, re_run);

static bool boundary(const mp_buffer_info_t *b, int i) {
    return i == (int)b->len || (((const byte *)b->buf)[i] & 0xc0) != 0x80;
}

/* cut(text, start, end): the part between two byte offsets */
static mp_obj_t re_cut(mp_obj_t text, mp_obj_t from, mp_obj_t to) {
    mp_buffer_info_t b;
    get_text(text, &b);
    int i = mp_obj_get_int(from), j = mp_obj_get_int(to);
    if (i < 0 || j < i || j > (int)b.len) mp_raise_ValueError(NULL);
    if (!mp_obj_is_str(text)) return mp_obj_new_bytes((byte *)b.buf + i, j - i);
    if (!boundary(&b, i) || !boundary(&b, j)) mp_raise_ValueError(NULL);
    if (i == 0 && j == (int)b.len && mp_obj_is_exact_type(text, &mp_type_str)) return text;
    return mp_obj_new_str((char *)b.buf + i, j - i);
}
static MP_DEFINE_CONST_FUN_OBJ_3(re_cut_obj, re_cut);

/* chars(text, offset): how many characters come before a byte offset */
static mp_obj_t re_chars(mp_obj_t text, mp_obj_t offset) {
    mp_buffer_info_t b;
    get_text(text, &b);
    int n = mp_obj_get_int(offset), chars = 0;
    if (!mp_obj_is_str(text) || n < 0) return offset;
    for (int i = 0; i < n && i < (int)b.len; i++) chars += (((byte *)b.buf)[i] & 0xc0) != 0x80;
    return MP_OBJ_NEW_SMALL_INT(chars);
}
static MP_DEFINE_CONST_FUN_OBJ_2(re_chars_obj, re_chars);

/* offset(text, chars): the reverse */
static mp_obj_t re_offset(mp_obj_t text, mp_obj_t chars) {
    mp_buffer_info_t b;
    get_text(text, &b);
    int n = mp_obj_get_int(chars), i = 0, len = b.len;
    if (n < 0) n = 0;
    if (!mp_obj_is_str(text)) return MP_OBJ_NEW_SMALL_INT(MIN(n, len));
    while (i < len && n--) {
        i++;
        while (i < len && (((byte *)b.buf)[i] & 0xc0) == 0x80) i++;
    }
    return MP_OBJ_NEW_SMALL_INT(i);
}
static MP_DEFINE_CONST_FUN_OBJ_2(re_offset_obj, re_offset);

/* fold(code): the lower case form of a character */
static mp_obj_t re_fold(mp_obj_t c) { return MP_OBJ_NEW_SMALL_INT(lower(mp_obj_get_int(c))); }
static MP_DEFINE_CONST_FUN_OBJ_1(re_fold_obj, re_fold);

static const mp_rom_map_elem_t re_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__re) },
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&re_run_obj) },
    { MP_ROM_QSTR(MP_QSTR_cut), MP_ROM_PTR(&re_cut_obj) },
    { MP_ROM_QSTR(MP_QSTR_chars), MP_ROM_PTR(&re_chars_obj) },
    { MP_ROM_QSTR(MP_QSTR_offset), MP_ROM_PTR(&re_offset_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold), MP_ROM_PTR(&re_fold_obj) },
};
static MP_DEFINE_CONST_DICT(re_globals, re_globals_table);

const mp_obj_module_t planpi_module_re = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&re_globals };
MP_REGISTER_MODULE(MP_QSTR__re, planpi_module_re);
