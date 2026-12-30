/* What Plan Π adds to MicroPython's built-in types to be closer to CPython. */
#include <string.h>
#include <math.h>
#include "py/objarray.h"
#include "py/objexcept.h"
#include "py/objlist.h"
#include "py/objstr.h"
#include "py/objtype.h"
#include "py/binary.h"
#include "py/runtime.h"
#include "py/builtin.h"
#include "py/unicode.h"
#include "compat.h"

/* ---- characters ---- */

unichar planpi_get_char(const byte **p, const byte *end) {
    const byte *s = *p;
    unichar c = *s++;
    if (c >= 0xc0) {
        c &= c >= 0xf0 ? 7 : c >= 0xe0 ? 15 : 31;
        while (s < end && (*s & 0xc0) == 0x80) c = c << 6 | (*s++ & 0x3f);
    }
    *p = s;
    return c;
}

unichar planpi_lower(unichar c) {
    if (c < 0xc0) return c >= 'A' && c <= 'Z' ? c + 32 : c;
    if (c <= 0xde) return c == 0xd7 ? c : c + 32;
    if (c >= 0x100 && c <= 0x17f) {
        if (c == 0x130) return 'i';
        if (c == 0x178) return 0xff;
        bool odd = (c >= 0x139 && c <= 0x148) || c >= 0x179;
        if (c == 0x138 || c == 0x149 || c == 0x17f || c == 0x131) return c;
        return (c & 1) == odd ? c + 1 : c;
    }
    switch (c) {
    case 0x386: return 0x3ac;
    case 0x388: case 0x389: case 0x38a: return c + 37;
    case 0x38c: return 0x3cc;
    case 0x38e: case 0x38f: return c + 63;
    }
    if (c >= 0x391 && c <= 0x3ab && c != 0x3a2) return c + 32;
    if (c >= 0x410 && c <= 0x42f) return c + 32;
    if (c >= 0x400 && c <= 0x40f) return c + 80;
    if (c >= 0x460 && c <= 0x4ff && c != 0x482 && !(c >= 0x483 && c <= 0x489) && !(c >= 0x4c0 && c <= 0x4cf)) return c | 1;
    return c;
}

unichar planpi_upper(unichar c) {
    if (c < 0xb5) return c >= 'a' && c <= 'z' ? c - 32 : c;
    if (c == 0xb5) return 0x39c;
    if (c == 0xff) return 0x178;
    if (c >= 0xe0 && c <= 0xfe) return c == 0xf7 ? c : c - 32;
    if (c >= 0x100 && c <= 0x17f) {
        if (c == 0x131) return 'I';
        if (c == 0x17f) return 'S';
        if (c == 0x138 || c == 0x149 || c == 0x130 || c == 0x178) return c;
        bool odd = (c >= 0x139 && c <= 0x148) || c >= 0x179;
        return (c & 1) != odd ? c - 1 : c;
    }
    switch (c) {
    case 0x3ac: return 0x386;
    case 0x3ad: case 0x3ae: case 0x3af: return c - 37;
    case 0x3c2: return 0x3a3;
    case 0x3cc: return 0x38c;
    case 0x3cd: case 0x3ce: return c - 63;
    }
    if (c >= 0x3b1 && c <= 0x3cb) return c - 32;
    if (c >= 0x430 && c <= 0x44f) return c - 32;
    if (c >= 0x450 && c <= 0x45f) return c - 80;
    if (planpi_lower(c - 1) == c && c > 0x460) return c - 1;
    return c;
}

bool planpi_is_letter(unichar c) {
    if (c < 128) return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
    if (c < 0xc0) return c == 0xaa || c == 0xb5 || c == 0xba;
    return c != 0xd7 && c != 0xf7 && !(c >= 0x300 && c < 0x370) && c != 0x37e && c != 0x387 && !(c >= 0x483 && c < 0x48a) &&
        !(c >= 0x2000 && c < 0x2c00) && !(c >= 0x3000 && c < 0x3005) && !(c >= 0x3008 && c < 0x3021) &&
        !(c >= 0xe000 && c < 0xf900) && !(c >= 0xfe00 && c < 0xfe70) && !(c >= 0xfff0 && c < 0x10000) && c < 0x323b0 &&
        !(c >= 0x1f000 && c < 0x20000);
}

bool planpi_is_space(unichar c) {
    return c == ' ' || (c >= 9 && c <= 13) || (c >= 0x1c && c <= 0x1f) || c == 0x85 || c == 0xa0 || c == 0x1680 ||
        (c >= 0x2000 && c <= 0x200a) || c == 0x2028 || c == 0x2029 || c == 0x202f || c == 0x205f || c == 0x3000;
}

/* ---- text: str, bytes and bytearray ---- */

struct text {
    const byte *p, *end;
    size_t len;
    bool str;
    mp_obj_t obj;
};

static struct text get_text(mp_obj_t o) {
    struct text t = { .obj = o, .str = mp_obj_is_str(o) };
    if (t.str) t.p = (const byte *)mp_obj_str_get_data(o, &t.len);
    else {
        mp_buffer_info_t b;
        mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
        t.p = b.buf;
        t.len = b.len;
    }
    t.end = t.p + t.len;
    return t;
}

/* Another text that is used together with t. */
static struct text get_same(struct text *t, mp_obj_t o) {
    struct text u = get_text(o);
    if (u.str != t->str)
        mp_raise_msg_varg(&mp_type_TypeError, t->str ? MP_ERROR_TEXT("must be str, not %s") :
            MP_ERROR_TEXT("a bytes-like object is required, not '%s'"), mp_obj_get_type_str(o));
    return u;
}

static mp_obj_t make(struct text *t, const byte *data, size_t len) {
    if (t->str) {
        if (len == t->len && data == t->p && mp_obj_is_str(t->obj)) return t->obj;
        return mp_obj_new_str((const char *)data, len);
    }
    if (mp_obj_is_type(t->obj, &mp_type_bytearray)) return mp_obj_new_bytearray(len, data);
    return mp_obj_new_bytes(data, len);
}

static mp_obj_t make_vstr(struct text *t, vstr_t *v) {
    if (t->str) return mp_obj_new_str_from_utf8_vstr(v);
    return make(t, (const byte *)v->buf, v->len);
}

static unichar next(struct text *t) {
    if (t->str) return planpi_get_char(&t->p, t->end);
    return *t->p++;
}

static void add(struct text *t, vstr_t *v, unichar c) {
    if (t->str) vstr_add_char(v, c);
    else vstr_add_byte(v, c);
}

static size_t chars(struct text *t) { return t->str ? utf8_charlen(t->p, t->len) : t->len; }

static const byte *find(const byte *p, const byte *end, struct text *what) {
    for (; p + what->len <= end; p++)
        if (!memcmp(p, what->p, what->len)) return p;
    return NULL;
}

static bool cased(unichar c) { return planpi_lower(c) != planpi_upper(c) || c == 0xdf; }
static bool upper_char(unichar c) { return planpi_lower(c) != c; }
static bool lower_char(unichar c) { return planpi_lower(c) == c && cased(c); }

enum { CASE_lower, CASE_upper, CASE_capitalize, CASE_title, CASE_swapcase, CASE_casefold };

static mp_obj_t convert_case(mp_obj_t o, int how) {
    struct text t = get_text(o);
    if (!t.len) return o;
    vstr_t v;
    vstr_init(&v, t.len + 1);
    bool in_word = false, first = true;
    while (t.p < t.end) {
        unichar c = next(&t);
        bool known = t.str || c < 128, up = false;
        switch (how) {
        case CASE_upper: up = true; break;
        case CASE_capitalize: up = first; break;
        case CASE_title: up = !in_word; break;
        case CASE_swapcase: up = known && !upper_char(c); break;
        }
        if (known) {
            bool word = in_word;
            in_word = cased(c);
            if (c == 0xdf && (up || how == CASE_casefold)) {
                add(&t, &v, up ? 'S' : 's');
                c = up && how != CASE_title && how != CASE_capitalize ? 'S' : 's';
            } else if (c == 0x3a3 && !up && how != CASE_casefold && word) { /* sigma at the end of a word */
                const byte *p = t.p;
                c = p < t.end && planpi_is_letter(planpi_get_char(&p, t.end)) ? 0x3c3 : 0x3c2;
            } else if (c == 0x3c2 && how == CASE_casefold) c = 0x3c3;
            else if (up) c = planpi_upper(c);
            else if (!(how == CASE_swapcase && c == 0xdf)) c = planpi_lower(c);
        } else in_word = false;
        add(&t, &v, c);
        first = false;
    }
    t = get_text(o);
    return make_vstr(&t, &v);
}
#define DEFINE_CASE(name) \
    static mp_obj_t text_##name(mp_obj_t o) { return convert_case(o, CASE_##name); } \
    MP_DEFINE_CONST_FUN_OBJ_1(planpi_##name##_obj, text_##name);
PLANPI_CASE(DEFINE_CASE)

enum { IS_isspace, IS_isalpha, IS_isdigit, IS_isdecimal, IS_isnumeric, IS_isalnum, IS_isupper, IS_islower, IS_istitle, IS_isascii,
    IS_isidentifier, IS_isprintable };

static mp_obj_t text_is(mp_obj_t o, int what) {
    struct text t = get_text(o);
    if (!t.len) return mp_obj_new_bool(what == IS_isascii || what == IS_isprintable);
    bool seen_cased = false, in_word = false, first = true;
    for (; t.p < t.end; first = false) {
        unichar c = next(&t);
        bool known = t.str || c < 128;
        bool letter = known && planpi_is_letter(c), digit = c >= '0' && c <= '9', ok = true;
        bool more_digits = t.str && (c == 0xb2 || c == 0xb3 || c == 0xb9);
        bool up = known && upper_char(c), low = known && lower_char(c);
        switch (what) {
        case IS_isspace: ok = known && planpi_is_space(c) && (t.str || c < 0x1c || c == ' '); break;
        case IS_isalpha: ok = letter; break;
        case IS_isdecimal: ok = digit; break;
        case IS_isdigit: ok = digit || more_digits; break;
        case IS_isnumeric: ok = digit || more_digits || (t.str && c >= 0xbc && c <= 0xbe); break;
        case IS_isalnum: ok = letter || digit || more_digits || (t.str && c >= 0xbc && c <= 0xbe); break;
        case IS_isupper: ok = !low; break;
        case IS_islower: ok = !up; break;
        case IS_istitle: ok = !(up && in_word) && !(low && !in_word); break;
        case IS_isascii: ok = c < 128; break;
        case IS_isidentifier: ok = c == '_' || letter || (digit && !first); break;
        case IS_isprintable: ok = c >= 32 && c != 127 && !(c >= 128 && (c <= 0xa0 || c == 0xad)) && !(c > 127 && planpi_is_space(c)); break;
        }
        if (!ok) return mp_const_false;
        in_word = up || low;
        seen_cased |= in_word;
    }
    bool needs_case = what == IS_isupper || what == IS_islower || what == IS_istitle;
    return mp_obj_new_bool(!needs_case || seen_cased);
}
#define DEFINE_IS(name) \
    static mp_obj_t planpi_##name(mp_obj_t o) { return text_is(o, IS_##name); } \
    MP_DEFINE_CONST_FUN_OBJ_1(planpi_##name##_obj, planpi_##name);
PLANPI_IS(DEFINE_IS)

static mp_obj_t pad(size_t n_args, const mp_obj_t *args, int where) {
    struct text t = get_text(args[0]), fill = { .p = (const byte *)" ", .len = 1 };
    mp_int_t width = mp_obj_get_int(args[1]), have = chars(&t);
    if (n_args > 2) {
        fill = get_same(&t, args[2]);
        if (chars(&fill) != 1) mp_raise_TypeError(MP_ERROR_TEXT("The fill character must be exactly one character long"));
    }
    if (width <= have) return make(&t, t.p, t.len);
    size_t space = width - have, left = where < 0 ? 0 : where > 0 ? space : space / 2 + (space & width & 1);
    vstr_t v;
    vstr_init(&v, t.len + space * fill.len + 1);
    for (size_t i = 0; i < left; i++) vstr_add_strn(&v, (const char *)fill.p, fill.len);
    vstr_add_strn(&v, (const char *)t.p, t.len);
    for (size_t i = left; i < space; i++) vstr_add_strn(&v, (const char *)fill.p, fill.len);
    return make_vstr(&t, &v);
}
static mp_obj_t planpi_center(size_t n, const mp_obj_t *args) { return pad(n, args, 0); }
static mp_obj_t planpi_ljust(size_t n, const mp_obj_t *args) { return pad(n, args, -1); }
static mp_obj_t planpi_rjust(size_t n, const mp_obj_t *args) { return pad(n, args, 1); }
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_center_obj, 2, 3, planpi_center);
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_ljust_obj, 2, 3, planpi_ljust);
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_rjust_obj, 2, 3, planpi_rjust);

static mp_obj_t planpi_zfill(mp_obj_t o, mp_obj_t width_in) {
    struct text t = get_text(o);
    mp_int_t width = mp_obj_get_int(width_in), have = chars(&t);
    if (width <= have) return make(&t, t.p, t.len);
    vstr_t v;
    vstr_init(&v, t.len + width - have + 1);
    size_t sign = t.len && (*t.p == '+' || *t.p == '-');
    vstr_add_strn(&v, (const char *)t.p, sign);
    for (mp_int_t i = have; i < width; i++) vstr_add_byte(&v, '0');
    vstr_add_strn(&v, (const char *)t.p + sign, t.len - sign);
    return make_vstr(&t, &v);
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_zfill_obj, planpi_zfill);

static bool to_strip(struct text *t, unichar c, struct text set, bool any_space) {
    if (any_space) return t->str ? planpi_is_space(c) : c == ' ' || (c >= 9 && c <= 13);
    while (set.p < set.end) if (next(&set) == c) return true;
    return false;
}

static mp_obj_t strip(size_t n_args, const mp_obj_t *args, bool left, bool right) {
    struct text t = get_text(args[0]), set = t;
    bool any = n_args < 2 || args[1] == mp_const_none;
    if (!any) set = get_same(&t, args[1]);
    const byte *a = t.p, *b = t.end, *start = t.p;
    while (left && a < b) {
        t.p = a;
        if (!to_strip(&t, next(&t), set, any)) break;
        a = t.p;
    }
    while (right && a < b) {
        const byte *c = b - 1;
        while (t.str && c > a && (*c & 0xc0) == 0x80) c--;
        t.p = c;
        if (!to_strip(&t, next(&t), set, any)) break;
        b = c;
    }
    t.p = start;
    if (a == start && b == t.end && !mp_obj_is_type(args[0], &mp_type_bytearray)) return args[0];
    return make(&t, a, b - a);
}
static mp_obj_t planpi_strip(size_t n, const mp_obj_t *args) { return strip(n, args, true, true); }
static mp_obj_t planpi_lstrip(size_t n, const mp_obj_t *args) { return strip(n, args, true, false); }
static mp_obj_t planpi_rstrip(size_t n, const mp_obj_t *args) { return strip(n, args, false, true); }
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_strip_obj, 1, 2, planpi_strip);
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_lstrip_obj, 1, 2, planpi_lstrip);
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_rstrip_obj, 1, 2, planpi_rstrip);

static mp_obj_t planpi_removeprefix(mp_obj_t o, mp_obj_t prefix) {
    struct text t = get_text(o), u = get_same(&t, prefix);
    size_t n = u.len <= t.len && !memcmp(t.p, u.p, u.len) ? u.len : 0;
    return make(&t, t.p + n, t.len - n);
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_removeprefix_obj, planpi_removeprefix);

static mp_obj_t planpi_removesuffix(mp_obj_t o, mp_obj_t suffix) {
    struct text t = get_text(o), u = get_same(&t, suffix);
    size_t n = u.len <= t.len && !memcmp(t.end - u.len, u.p, u.len) ? u.len : 0;
    return make(&t, t.p, t.len - n);
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_removesuffix_obj, planpi_removesuffix);

static mp_obj_t planpi_expandtabs(size_t n_args, const mp_obj_t *args, mp_map_t *kw) {
    static const mp_arg_t allowed[] = { { MP_QSTR_tabsize, MP_ARG_INT, {.u_int = 8} } };
    mp_arg_val_t size;
    mp_arg_parse_all(n_args - 1, args + 1, kw, 1, allowed, &size);
    struct text t = get_text(args[0]);
    vstr_t v;
    vstr_init(&v, t.len + 1);
    for (mp_int_t column = 0; t.p < t.end;) {
        unichar c = next(&t);
        if (c == '\t') {
            size_t n = size.u_int > 0 ? size.u_int - column % size.u_int : 0;
            memset(vstr_add_len(&v, n), ' ', n);
            column += n;
        } else {
            add(&t, &v, c);
            column = c == '\n' || c == '\r' ? 0 : column + 1;
        }
    }
    t = get_text(args[0]);
    return make_vstr(&t, &v);
}
MP_DEFINE_CONST_FUN_OBJ_KW(planpi_expandtabs_obj, 1, planpi_expandtabs);

static mp_obj_t do_split(size_t n_args, const mp_obj_t *args, mp_map_t *kw, bool from_right) {
    static const mp_arg_t allowed[] = {
        { MP_QSTR_sep, MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
        { MP_QSTR_maxsplit, MP_ARG_INT, {.u_int = -1} },
    };
    mp_arg_val_t a[2];
    mp_arg_parse_all(n_args - 1, args + 1, kw, 2, allowed, a);
    struct text t = get_text(args[0]), sep;
    mp_int_t left = a[1].u_int;
    bool spaces = a[0].u_obj == mp_const_none;
    mp_obj_t out = mp_obj_new_list(0, NULL);
    if (!spaces) {
        sep = get_same(&t, a[0].u_obj);
        if (!sep.len) mp_raise_ValueError(MP_ERROR_TEXT("empty separator"));
    }
    const byte *p = t.p, *end = t.end;
#define SPACE(c) to_strip(&t, c, t, true)
    if (!from_right) {
        for (;;) {
            if (spaces) {
                const byte *q = p, *start;
                do { p = q; if (p >= end) return out; } while (t.p = p, SPACE(next(&t)) && (q = t.p, true));
                start = p;
                q = p;
                if (left == 0) {
                    mp_obj_list_append(out, make(&t, start, end - start));
                    return out;
                }
                while (q < end) { t.p = q; if (SPACE(next(&t))) break; q = t.p; }
                mp_obj_list_append(out, make(&t, start, q - start));
                p = q;
            } else {
                const byte *q = left == 0 ? NULL : find(p, end, &sep);
                mp_obj_list_append(out, make(&t, p, (q ? q : end) - p));
                if (!q) return out;
                p = q + sep.len;
            }
            if (left > 0) left--;
        }
    }
    for (;;) {
        if (spaces) {
            while (end > p) {
                const byte *q = end - 1;
                while (t.str && q > p && (*q & 0xc0) == 0x80) q--;
                t.p = q;
                if (!SPACE(next(&t))) break;
                end = q;
            }
            if (end == p) break;
            const byte *start = end;
            while (left != 0 && start > p) {
                const byte *q = start - 1;
                while (t.str && q > p && (*q & 0xc0) == 0x80) q--;
                t.p = q;
                if (SPACE(next(&t))) break;
                start = q;
            }
            if (left == 0) start = p;
            mp_obj_list_append(out, make(&t, start, end - start));
            end = start;
            if (left == 0) break;
        } else {
            const byte *q = NULL;
            if (left != 0)
                for (q = end - sep.len; q >= p && memcmp(q, sep.p, sep.len); q--) {}
            if (!q || q < p) {
                mp_obj_list_append(out, make(&t, p, end - p));
                break;
            }
            mp_obj_list_append(out, make(&t, q + sep.len, end - q - sep.len));
            end = q;
        }
        if (left > 0) left--;
    }
    mp_obj_list_t *l = MP_OBJ_TO_PTR(out);
    for (size_t i = 0, j = l->len; i + 1 < j; i++) {
        mp_obj_t x = l->items[i];
        l->items[i] = l->items[--j];
        l->items[j] = x;
    }
    return out;
}
static mp_obj_t planpi_split(size_t n, const mp_obj_t *args, mp_map_t *kw) { return do_split(n, args, kw, false); }
static mp_obj_t planpi_rsplit(size_t n, const mp_obj_t *args, mp_map_t *kw) { return do_split(n, args, kw, true); }
MP_DEFINE_CONST_FUN_OBJ_KW(planpi_split_obj, 1, planpi_split);
MP_DEFINE_CONST_FUN_OBJ_KW(planpi_rsplit_obj, 1, planpi_rsplit);

static mp_obj_t planpi_maketrans(size_t n_args, const mp_obj_t *args) {
    if (n_args == 1) {
        mp_obj_t given = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_dict), args[0]), out = mp_obj_new_dict(0);
        mp_map_t *m = mp_obj_dict_get_map(given);
        for (size_t i = 0; i < m->alloc; i++) {
            if (!mp_map_slot_is_filled(m, i)) continue;
            mp_obj_t key = m->table[i].key;
            if (mp_obj_is_str(key)) {
                struct text t = get_text(key);
                if (chars(&t) != 1) mp_raise_ValueError(MP_ERROR_TEXT("string keys in translate table must be of length 1"));
                key = MP_OBJ_NEW_SMALL_INT(next(&t));
            }
            mp_obj_dict_store(out, key, m->table[i].value);
        }
        return out;
    }
    struct text a = get_text(args[0]), b = get_same(&a, args[1]);
    if (chars(&a) != chars(&b)) mp_raise_ValueError(MP_ERROR_TEXT("the first two maketrans arguments must have equal length"));
    if (!a.str) {
        byte table[256];
        for (int i = 0; i < 256; i++) table[i] = i;
        while (a.p < a.end) table[*a.p++] = *b.p++;
        return mp_obj_new_bytes(table, 256);
    }
    mp_obj_t out = mp_obj_new_dict(0);
    while (a.p < a.end) {
        mp_obj_t key = MP_OBJ_NEW_SMALL_INT(next(&a));
        mp_obj_dict_store(out, key, MP_OBJ_NEW_SMALL_INT(next(&b)));
    }
    if (n_args > 2) {
        struct text c = get_same(&a, args[2]);
        while (c.p < c.end) mp_obj_dict_store(out, MP_OBJ_NEW_SMALL_INT(next(&c)), mp_const_none);
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_maketrans_fun_obj, 1, 3, planpi_maketrans);
MP_DEFINE_CONST_STATICMETHOD_OBJ(planpi_maketrans_obj, MP_ROM_PTR(&planpi_maketrans_fun_obj));

static mp_obj_t planpi_translate(size_t n_args, const mp_obj_t *args, mp_map_t *kw) {
    static const mp_arg_t allowed[] = {
        { MP_QSTR_table, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL} },
        { MP_QSTR_delete, MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL} },
    };
    mp_arg_val_t a[2];
    mp_arg_parse_all(n_args - 1, args + 1, kw, 2, allowed, a);
    struct text t = get_text(args[0]);
    vstr_t v;
    vstr_init(&v, t.len + 1);
    if (!t.str) {
        struct text table = { 0 }, drop = { 0 };
        if (a[0].u_obj != mp_const_none) {
            table = get_text(a[0].u_obj);
            if (table.len != 256) mp_raise_ValueError(MP_ERROR_TEXT("translation table must be 256 characters long"));
        }
        if (a[1].u_obj != MP_OBJ_NULL) drop = get_text(a[1].u_obj);
        for (; t.p < t.end; t.p++)
            if (!drop.len || !memchr(drop.p, *t.p, drop.len)) vstr_add_byte(&v, table.p ? table.p[*t.p] : *t.p);
    } else while (t.p < t.end) {
        unichar c = next(&t);
        mp_obj_t to = mp_const_none, key = MP_OBJ_NEW_SMALL_INT(c);
        bool found = true;
        if (mp_obj_is_dict_or_ordereddict(a[0].u_obj)) {
            mp_map_elem_t *e = mp_map_lookup(mp_obj_dict_get_map(a[0].u_obj), key, MP_MAP_LOOKUP);
            if (e) to = e->value;
            else found = false;
        } else {
            nlr_buf_t nlr;
            if (nlr_push(&nlr) == 0) {
                to = mp_obj_subscr(a[0].u_obj, key, MP_OBJ_SENTINEL);
                nlr_pop();
            } else {
                if (!mp_obj_exception_match(MP_OBJ_FROM_PTR(nlr.ret_val), MP_OBJ_FROM_PTR(&mp_type_LookupError))) nlr_jump(nlr.ret_val);
                found = false;
            }
        }
        if (!found) vstr_add_char(&v, c);
        else if (mp_obj_is_str(to)) vstr_add_str(&v, mp_obj_str_get_str(to));
        else if (to != mp_const_none) {
            mp_int_t n = mp_obj_get_int(to);
            if (n < 0 || n > 0x10ffff) mp_raise_ValueError(MP_ERROR_TEXT("character mapping must be in range(0x110000)"));
            vstr_add_char(&v, n);
        }
    }
    t = get_text(args[0]);
    return make_vstr(&t, &v);
}
MP_DEFINE_CONST_FUN_OBJ_KW(planpi_translate_obj, 2, planpi_translate);

static mp_obj_t planpi_format_map(mp_obj_t format, mp_obj_t map) {
    mp_obj_t copy = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_dict), map);
    return mp_obj_str_format(1, &format, mp_obj_dict_get_map(copy));
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_format_map_obj, planpi_format_map);

/* text[slice] for any step */
mp_obj_t planpi_slice(mp_obj_t o, mp_obj_t slice) {
    struct text t = get_text(o);
    mp_bound_slice_t s;
    size_t n = chars(&t);
    mp_obj_slice_indices(slice, n, &s);
    bool ascii = n == t.len;
    if (s.step == 1 && ascii) return make(&t, t.p + s.start, s.stop > s.start ? s.stop - s.start : 0);
    const byte *begin = t.p, *p = t.p;
    vstr_t v;
    vstr_init(&v, 16);
    if (s.step > 0 ? s.start < s.stop : s.start > s.stop) {
#define FORWARD do p++; while (p < t.end && (*p & 0xc0) == 0x80)
#define BACK do p--; while (p > begin && (*p & 0xc0) == 0x80)
        if (ascii) p += s.start;
        else for (mp_int_t i = 0; i < s.start; i++) FORWARD;
        for (mp_int_t i = s.start;;) {
            const byte *q = p;
            if (ascii) vstr_add_byte(&v, *p);
            else vstr_add_char(&v, planpi_get_char(&q, t.end));
            mp_int_t to;
            if (__builtin_add_overflow(i, s.step, &to) || (s.step > 0 ? to >= s.stop : to <= s.stop)) break;
            if (ascii) p += s.step;
            else if (s.step > 0) for (; i < to; i++) FORWARD;
            else for (; i > to; i--) BACK;
            i = to;
        }
    }
    return make_vstr(&t, &v);
}

/* ---- encodings ---- */

enum { UTF8, ASCII, LATIN1, UTF16LE, UTF16BE, UTF16 };

static int encoding_of(const char *name) {
    char s[16];
    size_t n = 0;
    for (const char *p = name; *p && n < sizeof s - 1; p++)
        if (*p != '-' && *p != '_' && *p != ' ') s[n++] = unichar_tolower(*p);
    s[n] = 0;
    static const struct { const char *name; int id; } names[] = {
        { "utf8", UTF8 }, { "u8", UTF8 }, { "ascii", ASCII }, { "usascii", ASCII }, { "latin1", LATIN1 }, { "iso88591", LATIN1 },
        { "latin", LATIN1 }, { "l1", LATIN1 }, { "utf16le", UTF16LE }, { "utf16be", UTF16BE }, { "utf16", UTF16 },
    };
    for (size_t i = 0; i < MP_ARRAY_SIZE(names); i++) if (!strcmp(s, names[i].name)) return names[i].id;
    return -1;
}

/* Those written in Python, in /lib/codecs.py; and LookupError */
static mp_obj_t other_encoding(qstr what, mp_obj_t text, const char *name, const char *errors) {
    mp_obj_t codecs = mp_import_name(MP_QSTR_codecs, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));
    mp_obj_t args[] = { text, mp_obj_new_str_from_cstr(name), mp_obj_new_str_from_cstr(errors ? errors : "strict") };
    return mp_call_function_n_kw(mp_load_attr(codecs, what), 3, 0, args);
}

static const char *const encoding_names[] = { "utf-8", "ascii", "latin-1", "utf-16-le", "utf-16-be", "utf-16" };

mp_obj_t planpi_decode(const byte *data, size_t len, const char *encoding, const char *errors) {
    int e = encoding_of(encoding);
    if (e < 0) return other_encoding(MP_QSTR__decode_other, mp_obj_new_bytes(data, len), encoding, errors);
    vstr_t v;
    vstr_init(&v, len + 1);
    size_t i = 0;
    bool big = e == UTF16BE;
    if (e == UTF16 && len >= 2 && (data[0] ^ data[1]) == 1 && (data[0] | data[1]) == 0xff) big = data[0] == 0xfe, i = 2;
    while (i < len) {
        size_t n = 1;
        unichar c = data[i];
        bool ok = true;
        if (e == UTF8 && c >= 0x80) {
            size_t need = c >= 0xf0 ? 3 : c >= 0xe0 ? 2 : 1;
            ok = c >= 0xc2 && c < 0xf5;
            c &= 0x3f >> need;
            while (ok && n <= need && i + n < len && (data[i + n] & 0xc0) == 0x80) {
                unichar u = c << 6 | (data[i + n] & 0x3f);
                if (n == 1 && need > 1 && (need == 2 ? u < 0x20 || (u >= 0x360 && u < 0x380) : u < 0x10 || u >= 0x110)) break;
                c = u;
                n++;
            }
            ok = ok && n == need + 1;
        } else if (e == ASCII) ok = c < 128;
        else if (e >= UTF16LE) {
            ok = i + 1 < len;
            if (ok) {
                c = big ? data[i] << 8 | data[i + 1] : data[i] | data[i + 1] << 8;
                n = 2;
                if (c >= 0xd800 && c < 0xe000) {
                    unichar d = i + 3 < len ? (big ? data[i + 2] << 8 | data[i + 3] : data[i + 2] | data[i + 3] << 8) : 0;
                    ok = c < 0xdc00 && d >= 0xdc00 && d < 0xe000;
                    if (ok) c = 0x10000 + ((c - 0xd800) << 10 | (d - 0xdc00)), n = 4;
                }
            }
        }
        if (ok) vstr_add_char(&v, c);
        else if (!strcmp(errors, "replace")) vstr_add_char(&v, 0xfffd);
        else if (!strcmp(errors, "backslashreplace")) for (size_t k = 0; k < n; k++) vstr_printf(&v, "\\x%02x", data[i + k]);
        else if (strcmp(errors, "ignore"))
            mp_raise_msg_varg(&planpi_type_UnicodeDecodeError, MP_ERROR_TEXT("'%s' codec can't decode byte 0x%02x in position %u"),
                encoding_names[e], data[i], (unsigned)i);
        i += n;
    }
    return mp_obj_new_str(v.buf, v.len);
}

mp_obj_t planpi_encode(const byte *data, size_t len, const char *encoding, const char *errors) {
    int e = encoding_of(encoding);
    if (e < 0) return other_encoding(MP_QSTR__encode_other, mp_obj_new_str((const char *)data, len), encoding, errors);
    if (e == UTF8) return mp_obj_new_bytes(data, len);
    vstr_t v;
    vstr_init(&v, len + 1);
    if (e == UTF16) vstr_add_strn(&v, "\xff\xfe", 2);
    const byte *p = data, *end = data + len;
    for (unsigned at = 0; p < end; at++) {
        unichar c = planpi_get_char(&p, end);
        if (e >= UTF16LE) {
            uint16_t units[2] = { c };
            int n = 1;
            if (c >= 0x10000) units[0] = 0xd800 | (c - 0x10000) >> 10, units[1] = 0xdc00 | (c & 0x3ff), n = 2;
            for (int i = 0; i < n; i++) {
                vstr_add_byte(&v, e == UTF16BE ? units[i] >> 8 : units[i]);
                vstr_add_byte(&v, e == UTF16BE ? units[i] : units[i] >> 8);
            }
        } else if (c < (e == ASCII ? 128 : 256)) vstr_add_byte(&v, c);
        else if (!strcmp(errors, "replace")) vstr_add_byte(&v, '?');
        else if (!strcmp(errors, "xmlcharrefreplace")) vstr_printf(&v, "&#%u;", (unsigned)c);
        else if (!strcmp(errors, "backslashreplace")) vstr_printf(&v, c < 0x100 ? "\\x%02x" : c < 0x10000 ? "\\u%04x" : "\\U%08x", (unsigned)c);
        else if (strcmp(errors, "ignore"))
            mp_raise_msg_varg(&planpi_type_UnicodeEncodeError,
                MP_ERROR_TEXT("'%s' codec can't encode character '\\u%04x' in position %u: ordinal not in range(%d)"),
                encoding_names[e], (unsigned)c, at, e == ASCII ? 128 : 256);
    }
    return mp_obj_new_bytes((byte *)v.buf, v.len);
}

static const mp_arg_t encoding_args[] = {
    { MP_QSTR_encoding, MP_ARG_OBJ, {.u_rom_obj = MP_ROM_QSTR(MP_QSTR_utf_hyphen_8)} },
    { MP_QSTR_errors, MP_ARG_OBJ, {.u_rom_obj = MP_ROM_QSTR(MP_QSTR_strict)} },
};

static mp_obj_t planpi_encode_method(size_t n_args, const mp_obj_t *args, mp_map_t *kw) {
    mp_arg_val_t a[2];
    mp_arg_parse_all(n_args - 1, args + 1, kw, 2, encoding_args, a);
    struct text t = get_text(args[0]);
    return planpi_encode(t.p, t.len, mp_obj_str_get_str(a[0].u_obj), mp_obj_str_get_str(a[1].u_obj));
}
MP_DEFINE_CONST_FUN_OBJ_KW(planpi_encode_obj, 1, planpi_encode_method);

static mp_obj_t planpi_decode_method(size_t n_args, const mp_obj_t *args, mp_map_t *kw) {
    mp_arg_val_t a[2];
    mp_arg_parse_all(n_args - 1, args + 1, kw, 2, encoding_args, a);
    struct text t = get_text(args[0]);
    return planpi_decode(t.p, t.len, mp_obj_str_get_str(a[0].u_obj), mp_obj_str_get_str(a[1].u_obj));
}
MP_DEFINE_CONST_FUN_OBJ_KW(planpi_decode_obj, 1, planpi_decode_method);

/* ---- formatting ---- */

/* The ".name[index]" part of a replacement field. */
mp_obj_t planpi_format_field(mp_obj_t arg, const char *p, const char *end) {
    while (p < end) {
        char kind = *p++;
        const char *start = p;
        if (kind == '.') {
            while (p < end && *p != '.' && *p != '[') p++;
            if (p == start) mp_raise_ValueError(MP_ERROR_TEXT("Empty attribute in format string"));
            arg = mp_load_attr(arg, qstr_from_strn(start, p - start));
        } else if (kind == '[') {
            bool number = true;
            mp_int_t n = 0;
            for (; p < end && *p != ']'; p++) {
                number = number && unichar_isdigit(*p) && n < 10000000;
                if (number) n = n * 10 + *p - '0';
            }
            if (p == end || p == start) mp_raise_ValueError(MP_ERROR_TEXT("Missing ']' in format string"));
            arg = mp_obj_subscr(arg, number ? MP_OBJ_NEW_SMALL_INT(n) : mp_obj_new_str(start, p - start), MP_OBJ_SENTINEL);
            p++;
        } else mp_raise_ValueError(MP_ERROR_TEXT("Only '.' or '[' may follow ']' in format field specifier"));
    }
    return arg;
}

/* Calls __format__ if the object's class has one. */
bool planpi_format_custom(mp_obj_t arg, const char *spec, size_t len, mp_obj_t *result) {
    if (!mp_obj_is_instance_type(mp_obj_get_type(arg))) return false;
    mp_obj_t m[3];
    mp_load_method_maybe(arg, MP_QSTR___format__, m);
    if (m[0] == MP_OBJ_NULL) return false;
    m[2] = mp_obj_new_str(spec, len);
    *result = mp_call_method_n_kw(1, 0, m);
    if (!mp_obj_is_str(*result)) mp_raise_TypeError(MP_ERROR_TEXT("__format__ must return a str"));
    return true;
}

static mp_obj_t planpi_format(size_t n_args, const mp_obj_t *args) {
    size_t len = 0;
    const char *spec = n_args > 1 ? mp_obj_str_get_data(args[1], &len) : "";
    mp_obj_t result;
    if (planpi_format_custom(args[0], spec, len, &result)) return result;
    vstr_t v;
    vstr_init(&v, len + 4);
    vstr_add_str(&v, "{:");
    vstr_add_strn(&v, spec, len);
    vstr_add_byte(&v, '}');
    mp_obj_t a[2] = { mp_obj_new_str_from_utf8_vstr(&v), args[0] };
    return mp_obj_str_format(2, a, (mp_map_t *)&mp_const_empty_map);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_format_obj, 1, 2, planpi_format);

static mp_obj_t planpi_ascii(mp_obj_t o) {
    vstr_t v, out;
    mp_print_t print;
    vstr_init_print(&v, 16, &print);
    mp_obj_print_helper(&print, o, PRINT_REPR);
    vstr_init(&out, v.len + 1);
    const byte *p = (const byte *)v.buf, *end = p + v.len;
    while (p < end) {
        unichar c = planpi_get_char(&p, end);
        if (c < 128) vstr_add_byte(&out, c);
        else vstr_printf(&out, c < 0x100 ? "\\x%02x" : c < 0x10000 ? "\\u%04x" : "\\U%08x", (unsigned)c);
    }
    return mp_obj_new_str_from_utf8_vstr(&out);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_ascii_obj, planpi_ascii);

/* ---- numbers ---- */

/* round(x, digits), exact for halves: 2.675 is a little less than it looks. */
mp_float_t planpi_round(mp_float_t x, int digits) {
    if (x != x || x - x != 0 || digits > 300) return x;
    if (digits < -308) return x * 0;
    if (digits < 0 || digits > 22) {
        mp_float_t m = pow(10, digits < 0 ? -digits : digits);
        mp_float_t r = digits < 0 ? nearbyint(x / m) * m : nearbyint(x * m) / m;
        return r - r == 0 ? r : x;
    }
    mp_float_t m = pow(10, digits), p = x * m;
    if (fabs(p) >= 4503599627370496.0) return x;
    mp_float_t r = floor(p), diff = p - r;
    if (diff == 0.5) { /* maybe not exactly: look at what the product lost */
        mp_float_t c = 134217729 * x, xh = c - (c - x), xl = x - xh;
        c = 134217729 * m;
        mp_float_t mh = c - (c - m), ml = m - mh;
        mp_float_t lost = ((xh * mh - p) + xh * ml + xl * mh) + xl * ml;
        if (lost > 0 || (lost == 0 && fmod(r, 2) != 0)) r += 1;
    } else if (diff > 0.5) r += 1;
    r /= m;
    return r == 0 ? copysign(0, x) : r;
}

static mp_obj_t binary(mp_binary_op_t op, mp_obj_t a, mp_obj_t b) { return mp_binary_op(op, a, b); }

static mp_obj_t planpi_bit_length(mp_obj_t x) {
    if (mp_obj_is_true(binary(MP_BINARY_OP_LESS, x, MP_OBJ_NEW_SMALL_INT(0)))) x = mp_unary_op(MP_UNARY_OP_NEGATIVE, x);
    mp_int_t n = 0;
    while (!mp_obj_is_small_int(x)) {
        x = binary(MP_BINARY_OP_RSHIFT, x, MP_OBJ_NEW_SMALL_INT(24));
        n += 24;
    }
    for (mp_int_t v = MP_OBJ_SMALL_INT_VALUE(x); v; v >>= 1) n++;
    return MP_OBJ_NEW_SMALL_INT(n);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_bit_length_obj, planpi_bit_length);

static mp_obj_t planpi_bit_count(mp_obj_t x) {
    if (mp_obj_is_true(binary(MP_BINARY_OP_LESS, x, MP_OBJ_NEW_SMALL_INT(0)))) x = mp_unary_op(MP_UNARY_OP_NEGATIVE, x);
    mp_int_t n = 0;
    while (mp_obj_is_true(x)) {
        mp_int_t low = mp_obj_get_int(binary(MP_BINARY_OP_AND, x, MP_OBJ_NEW_SMALL_INT(0xffffff)));
        for (; low; low &= low - 1) n++;
        x = binary(MP_BINARY_OP_RSHIFT, x, MP_OBJ_NEW_SMALL_INT(24));
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_bit_count_obj, planpi_bit_count);

static mp_obj_t planpi_number_self(mp_obj_t x) { return mp_obj_is_bool(x) ? MP_OBJ_NEW_SMALL_INT(x == mp_const_true) : x; }
MP_DEFINE_CONST_FUN_OBJ_1(planpi_number_self_obj, planpi_number_self);

static mp_obj_t planpi_conjugate(mp_obj_t x) {
    if (!mp_obj_is_type(x, &mp_type_complex)) return planpi_number_self(x);
    mp_float_t re, im;
    mp_obj_get_complex(x, &re, &im);
    return mp_obj_new_complex(re, -im);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_conjugate_obj, planpi_conjugate);

static mp_obj_t planpi_is_integer(mp_obj_t x) {
    if (!mp_obj_is_float(x)) return mp_const_true;
    mp_float_t f = mp_obj_get_float(x);
    return mp_obj_new_bool(f - f == 0 && floor(f) == f);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_is_integer_obj, planpi_is_integer);

static mp_obj_t planpi_as_integer_ratio(mp_obj_t x) {
    mp_obj_t r[2] = { planpi_number_self(x), MP_OBJ_NEW_SMALL_INT(1) };
    if (mp_obj_is_float(x)) {
        mp_float_t f = mp_obj_get_float(x);
        if (f - f != 0) mp_raise_msg(f != f ? &mp_type_ValueError : &mp_type_OverflowError, MP_ERROR_TEXT("cannot convert to integer ratio"));
        int e = 0;
        while (floor(f) != f) f *= 2, e++;
        r[0] = mp_obj_new_int_from_float(f);
        r[1] = binary(MP_BINARY_OP_LSHIFT, r[1], MP_OBJ_NEW_SMALL_INT(e));
    }
    return mp_obj_new_tuple(2, r);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_as_integer_ratio_obj, planpi_as_integer_ratio);

static mp_obj_t planpi_float_hex(mp_obj_t x) {
    union { double d; uint64_t u; } v = { mp_obj_get_float(x) };
    vstr_t s;
    vstr_init(&s, 32);
    if (v.d != v.d) vstr_add_str(&s, "nan");
    else {
        if (v.u >> 63) vstr_add_byte(&s, '-');
        int e = v.u >> 52 & 0x7ff;
        uint64_t m = v.u << 12 >> 12;
        if (e == 0x7ff) vstr_add_str(&s, "inf");
        else if (!e && !m) vstr_add_str(&s, "0x0.0p+0");
        else vstr_printf(&s, "0x%d.%05x%08xp%+d", e != 0, (unsigned)(m >> 32), (unsigned)m, e ? e - 1023 : -1022);
    }
    return mp_obj_new_str_from_utf8_vstr(&s);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_float_hex_obj, planpi_float_hex);

static const mp_rom_map_elem_t float_table[] = {
    { MP_ROM_QSTR(MP_QSTR_is_integer), MP_ROM_PTR(&planpi_is_integer_obj) },
    { MP_ROM_QSTR(MP_QSTR_as_integer_ratio), MP_ROM_PTR(&planpi_as_integer_ratio_obj) },
    { MP_ROM_QSTR(MP_QSTR_conjugate), MP_ROM_PTR(&planpi_number_self_obj) },
    { MP_ROM_QSTR(MP_QSTR_hex), MP_ROM_PTR(&planpi_float_hex_obj) },
};
MP_DEFINE_CONST_DICT(planpi_float_locals, float_table);

/* int and float: real, imag, numerator, denominator */
void planpi_number_attr(mp_obj_t self, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) return;
    bool isint = mp_obj_is_int(self) || mp_obj_is_bool(self);
    if (attr == MP_QSTR_real || (attr == MP_QSTR_numerator && isint)) dest[0] = planpi_number_self(self);
    else if (attr == MP_QSTR_imag) dest[0] = isint ? MP_OBJ_NEW_SMALL_INT(0) : mp_obj_new_float(0);
    else if (attr == MP_QSTR_denominator && isint) dest[0] = MP_OBJ_NEW_SMALL_INT(1);
    else dest[1] = MP_OBJ_SENTINEL; /* look in the methods */
}

/* ---- bytearray and array.array ---- */

static mp_obj_array_t *get_array(mp_obj_t o, size_t *size) {
    if (!mp_obj_is_type(o, &mp_type_bytearray) && !mp_obj_is_type(o, &mp_type_array)) mp_raise_TypeError(NULL);
    mp_obj_array_t *a = MP_OBJ_TO_PTR(o);
    *size = a->typecode == BYTEARRAY_TYPECODE ? 1 : mp_binary_get_size('@', a->typecode, NULL);
    return a;
}

static void delete_range(mp_obj_array_t *a, size_t size, size_t from, size_t to) {
    memmove((byte *)a->items + from * size, (byte *)a->items + to * size, (a->len - to) * size);
    a->len -= to - from;
    a->free += to - from;
}

/* The number to store for x, or the exception that CPython raises. */
mp_obj_t planpi_array_check(char typecode, mp_obj_t x) {
    static const struct { char code; bool sign; byte bytes; const char *name; } kinds[] = {
        { 'b', true, 1, "signed char" }, { 'B', false, 1, "unsigned byte integer" }, { 'h', true, 2, "signed short integer" },
        { 'H', false, 2, "unsigned short" }, { 'i', true, 4, "signed integer" }, { 'l', true, 4, "signed long integer" },
        { 'I', false, 4, "unsigned int" }, { 'L', false, 4, "unsigned long" }, { 'q', true, 8, "signed long long" },
        { 'Q', false, 8, "unsigned long long" },
    };
    if (typecode == 'f' || typecode == 'd') {
        mp_float_t f;
        if (!mp_obj_get_float_maybe(x, &f))
            mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("must be real number, not %s"), mp_obj_get_type_str(x));
        return mp_obj_new_float(f);
    }
    if (sizeof(mp_int_t) == 4 && mp_obj_is_small_int(x) && (typecode == 'i' || typecode == 'l')) return x;
    if (mp_obj_is_float(x)) mp_raise_TypeError(MP_ERROR_TEXT("'float' object cannot be interpreted as an integer"));
    if (!mp_obj_is_exact_type(x, &mp_type_int)) x = MP_OBJ_NEW_SMALL_INT(mp_obj_get_int(x)); /* __index__, or an exception */
    if (typecode == BYTEARRAY_TYPECODE) {
        if (!mp_obj_is_small_int(x) || (mp_uint_t)MP_OBJ_SMALL_INT_VALUE(x) > 255) mp_raise_ValueError(MP_ERROR_TEXT("byte must be in range(0, 256)"));
        return x;
    }
    for (size_t i = 0; i < MP_ARRAY_SIZE(kinds); i++) {
        if (kinds[i].code != typecode) continue;
        mp_obj_t one = MP_OBJ_NEW_SMALL_INT(1), bits = MP_OBJ_NEW_SMALL_INT(kinds[i].bytes * 8 - kinds[i].sign);
        mp_obj_t end = mp_binary_op(MP_BINARY_OP_LSHIFT, one, bits), start = kinds[i].sign ? mp_unary_op(MP_UNARY_OP_NEGATIVE, end) : MP_OBJ_NEW_SMALL_INT(0);
        bool high = mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE_EQUAL, x, end));
        if (high || mp_obj_is_true(mp_binary_op(MP_BINARY_OP_LESS, x, start)))
            mp_raise_msg_varg(&mp_type_OverflowError, MP_ERROR_TEXT("%s is %s"), kinds[i].name, high ? "greater than maximum" : "less than minimum");
    }
    return x;
}

/* What to store for array[a:b] = value: bytes of the right kind, apart from the array itself. */
mp_buffer_info_t planpi_array_source(mp_obj_t o, mp_obj_t value) {
    mp_obj_array_t *a = MP_OBJ_TO_PTR(o);
    mp_buffer_info_t b;
    if (a->base.type == &mp_type_bytearray) {
        if (mp_obj_is_int(value) || mp_obj_is_str(value))
            mp_raise_TypeError(MP_ERROR_TEXT("can assign only bytes, buffers, or iterables of ints in range(0, 256)"));
        if (!mp_get_buffer(value, &b, MP_BUFFER_READ))
            mp_get_buffer_raise(mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_bytearray), value), &b, MP_BUFFER_READ);
    } else if (a->base.type == &mp_type_array) {
        if (!mp_obj_is_type(value, &mp_type_array))
            mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("can only assign array (not \"%s\") to array slice"), mp_obj_get_type_str(value));
        if (((mp_obj_array_t *)MP_OBJ_TO_PTR(value))->typecode != a->typecode) mp_raise_TypeError(MP_ERROR_TEXT("bad argument type for built-in operation"));
        mp_get_buffer_raise(value, &b, MP_BUFFER_READ);
    } else {
        if (!(a->typecode & MP_OBJ_ARRAY_TYPECODE_FLAG_RW)) mp_raise_TypeError(MP_ERROR_TEXT("cannot modify read-only memory"));
        if (mp_obj_is_str(value) || !mp_get_buffer(value, &b, MP_BUFFER_READ))
            mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("a bytes-like object is required, not '%s'"), mp_obj_get_type_str(value));
        int mine = a->typecode & 0x7F, theirs = b.typecode;
        if (mine == BYTEARRAY_TYPECODE) mine = 'B';
        if (theirs == BYTEARRAY_TYPECODE) theirs = 'B';
        if (mine != theirs) mp_raise_ValueError(MP_ERROR_TEXT("memoryview assignment: lvalue and rvalue have different structures"));
    }
    if (b.len) {                                /* a copy, as it may be part of the same array */
        void *copy = m_new(byte, b.len);
        memcpy(copy, b.buf, b.len);
        b.buf = copy;
    }
    return b;
}

/* array[a:b:step] = value */
void planpi_array_assign_step(mp_obj_t o, mp_obj_t slice, mp_obj_t value) {
    mp_buffer_info_t src = planpi_array_source(o, value), dest;
    mp_obj_array_t *a = MP_OBJ_TO_PTR(o);
    mp_bound_slice_t s;
    mp_obj_slice_indices(slice, a->len, &s);
    size_t n = 0, size = mp_binary_get_size('@', a->typecode & 0x7F, NULL);
    if (s.step > 0 ? s.start < s.stop : s.start > s.stop) n = s.step > 0 ? (s.stop - s.start - 1) / s.step + 1 : (s.start - s.stop - 1) / -s.step + 1;
    if (src.len == 0 && a->base.type != &mp_type_memoryview) { planpi_array_delete(o, slice); return; }
    if (n != src.len / size) {
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("attempt to assign %s of size %d to extended slice of size %d"),
            a->base.type == &mp_type_array ? "array" : "bytes", (int)(src.len / size), (int)n);
    }
    mp_get_buffer_raise(o, &dest, MP_BUFFER_RW);
    for (size_t i = 0; i < n; i++) memcpy((byte *)dest.buf + (s.start + (mp_int_t)i * s.step) * size, (byte *)src.buf + i * size, size);
}

/* del array[index], or a slice */
void planpi_array_delete(mp_obj_t o, mp_obj_t index) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    if (mp_obj_is_type(index, &mp_type_slice)) {
        mp_bound_slice_t s;
        mp_obj_slice_indices(index, a->len, &s);
        if (s.step == 1) {
            if (s.stop > s.start) delete_range(a, size, s.start, s.stop);
            return;
        }
        size_t to = 0, len = a->len;
        for (mp_int_t i = 0; i < (mp_int_t)len; i++) {
            bool drop = s.step > 0 ? i >= s.start && i < s.stop && (i - s.start) % s.step == 0
                : i <= s.start && i > s.stop && (s.start - i) % -s.step == 0;
            if (!drop) memmove((byte *)a->items + to++ * size, (byte *)a->items + i * size, size);
        }
        a->len = to;
        a->free += len - to;
        return;
    }
    size_t i = mp_get_index(a->base.type, a->len, index, false);
    delete_range(a, size, i, i + 1);
}

static mp_obj_t planpi_array_pop(size_t n_args, const mp_obj_t *args) {
    size_t size;
    mp_obj_array_t *a = get_array(args[0], &size);
    if (!a->len) mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("pop from empty array"));
    mp_int_t i = n_args > 1 ? mp_obj_get_int(args[1]) : -1;
    if (i < 0) i += a->len;
    if (i < 0 || (size_t)i >= a->len) mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("pop index out of range"));
    mp_obj_t x = mp_binary_get_val_array(a->typecode, a->items, i);
    delete_range(a, size, i, i + 1);
    return x;
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_array_pop_obj, 1, 2, planpi_array_pop);

static mp_obj_t planpi_array_insert(mp_obj_t o, mp_obj_t index, mp_obj_t x) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    size_t i = mp_get_index(a->base.type, a->len, index, true);
    mp_obj_t append[3];
    mp_load_method(o, MP_QSTR_append, append);
    append[2] = x;
    mp_call_method_n_kw(1, 0, append);
    byte item[8], *p = (byte *)a->items + i * size, *last = (byte *)a->items + (a->len - 1) * size;
    memcpy(item, last, size);
    memmove(p + size, p, last - p);
    memcpy(p, item, size);
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_3(planpi_array_insert_obj, planpi_array_insert);

static mp_obj_t planpi_array_remove(mp_obj_t o, mp_obj_t x) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    for (size_t i = 0; i < a->len; i++)
        if (mp_obj_equal(mp_binary_get_val_array(a->typecode, a->items, i), x) && i < a->len) {
            delete_range(a, size, i, i + 1);
            return mp_const_none;
        }
    if (a->typecode == BYTEARRAY_TYPECODE) mp_raise_ValueError(MP_ERROR_TEXT("value not found in bytearray"));
    mp_raise_ValueError(MP_ERROR_TEXT("array.remove(x): x not in array"));
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_array_remove_obj, planpi_array_remove);

static mp_obj_t planpi_array_reverse(mp_obj_t o) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    for (size_t i = 0, j = a->len; i + 1 < j; i++) {
        byte t[8], *p = (byte *)a->items + i * size, *q = (byte *)a->items + --j * size;
        memcpy(t, p, size);
        memcpy(p, q, size);
        memcpy(q, t, size);
    }
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_array_reverse_obj, planpi_array_reverse);

static mp_obj_t planpi_array_clear(mp_obj_t o) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    a->free += a->len;
    a->len = 0;
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_array_clear_obj, planpi_array_clear);

static mp_obj_t planpi_array_index(mp_obj_t o, mp_obj_t x) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    for (size_t i = 0; i < a->len; i++)
        if (mp_obj_equal(mp_binary_get_val_array(a->typecode, a->items, i), x)) return MP_OBJ_NEW_SMALL_INT(i);
    mp_raise_ValueError(MP_ERROR_TEXT("array.index(x): x not in array"));
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_array_index_obj, planpi_array_index);

static mp_obj_t planpi_array_count(mp_obj_t o, mp_obj_t x) {
    size_t size, n = 0;
    mp_obj_array_t *a = get_array(o, &size);
    for (size_t i = 0; i < a->len; i++) n += mp_obj_equal(mp_binary_get_val_array(a->typecode, a->items, i), x);
    return MP_OBJ_NEW_SMALL_INT(n);
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_array_count_obj, planpi_array_count);

static mp_obj_t planpi_array_frombytes(mp_obj_t o, mp_obj_t data) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    char code = a->typecode;
    mp_obj_t bytes = mp_obj_new_bytes(b.buf, b.len);
    return mp_call_function_2(MP_OBJ_FROM_PTR(&mp_obj_array_extend_obj), o,
        mp_call_function_2(MP_OBJ_FROM_PTR(&mp_type_array), mp_obj_new_str(&code, 1), bytes));
}
MP_DEFINE_CONST_FUN_OBJ_2(planpi_array_frombytes_obj, planpi_array_frombytes);

static mp_obj_t planpi_array_byteswap(mp_obj_t o) {
    size_t size;
    mp_obj_array_t *a = get_array(o, &size);
    for (byte *p = a->items, *end = p + a->len * size; p < end; p += size)
        for (size_t i = 0; i < size / 2; i++) { byte t = p[i]; p[i] = p[size - 1 - i]; p[size - 1 - i] = t; }
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_array_byteswap_obj, planpi_array_byteswap);

static mp_obj_t planpi_array_copy(mp_obj_t o) {
    size_t size;
    get_array(o, &size);
    return mp_obj_subscr(o, mp_obj_new_slice(mp_const_none, mp_const_none, mp_const_none), MP_OBJ_SENTINEL);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_array_copy_obj, planpi_array_copy);

static mp_obj_t planpi_tolist(mp_obj_t o) { return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_list), o); }
MP_DEFINE_CONST_FUN_OBJ_1(planpi_tolist_obj, planpi_tolist);
static mp_obj_t planpi_tobytes(mp_obj_t o) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
    return mp_obj_new_bytes(b.buf, b.len);
}
MP_DEFINE_CONST_FUN_OBJ_1(planpi_tobytes_obj, planpi_tobytes);

/* ---- X | Y between types ---- */

struct type_union {
    mp_obj_base_t base;
    mp_obj_t members;
};

static void union_print(const mp_print_t *print, mp_obj_t self, mp_print_kind_t kind) {
    size_t n;
    mp_obj_t *items;
    mp_obj_tuple_get(((struct type_union *)MP_OBJ_TO_PTR(self))->members, &n, &items);
    for (size_t i = 0; i < n; i++) {
        if (i) mp_print_str(print, " | ");
        if (items[i] == MP_OBJ_FROM_PTR(&mp_type_NoneType)) mp_print_str(print, "None");
        else if (mp_obj_is_type(items[i], &mp_type_type)) mp_printf(print, "%q", (qstr)((mp_obj_type_t *)MP_OBJ_TO_PTR(items[i]))->name);
        else mp_obj_print_helper(print, items[i], PRINT_REPR);
    }
}

static mp_obj_t union_binary_op(mp_binary_op_t op, mp_obj_t a, mp_obj_t b) {
    if (op == MP_BINARY_OP_OR || op == MP_BINARY_OP_REVERSE_OR) return op == MP_BINARY_OP_OR ? planpi_union(a, b) : planpi_union(b, a);
    if (op == MP_BINARY_OP_EQUAL && planpi_union_members(b) != MP_OBJ_NULL)
        return mp_obj_new_bool(mp_obj_equal(mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_set), planpi_union_members(a)),
            mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_set), planpi_union_members(b))));
    return MP_OBJ_NULL;
}

static MP_DEFINE_CONST_OBJ_TYPE(type_union_type, MP_QSTR_UnionType, MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE,
    print, union_print, binary_op, union_binary_op);

mp_obj_t planpi_union_members(mp_obj_t o) {
    return mp_obj_is_type(o, &type_union_type) ? ((struct type_union *)MP_OBJ_TO_PTR(o))->members : MP_OBJ_NULL;
}

mp_obj_t planpi_union(mp_obj_t a, mp_obj_t b) {
    mp_obj_t sides[2] = { a, b }, out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < 2; i++) {
        mp_obj_t o = sides[i] == mp_const_none ? MP_OBJ_FROM_PTR(&mp_type_NoneType) : sides[i], members = planpi_union_members(o);
        if (members == MP_OBJ_NULL && !mp_obj_is_type(o, &mp_type_type)) return MP_OBJ_NULL;
        size_t n = 1;
        mp_obj_t *items = &o;
        if (members != MP_OBJ_NULL) mp_obj_tuple_get(members, &n, &items);
        for (size_t j = 0; j < n; j++)
            if (!mp_obj_is_true(mp_binary_op(MP_BINARY_OP_IN, items[j], out))) mp_obj_list_append(out, items[j]);
    }
    struct type_union *u = mp_obj_malloc(struct type_union, &type_union_type);
    u->members = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_tuple), out);
    return MP_OBJ_FROM_PTR(u);
}

/* ---- other built-in functions ---- */

static mp_obj_t planpi_vars(size_t n_args, const mp_obj_t *args) {
    if (n_args) return mp_load_attr(args[0], MP_QSTR___dict__);
    return MP_OBJ_FROM_PTR(mp_locals_get());
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_vars_obj, 0, 1, planpi_vars);

/* iter(function, sentinel) */
struct call_iter {
    mp_obj_base_t base;
    mp_obj_t function, sentinel;
};
static mp_obj_t call_iter_next(mp_obj_t self) {
    struct call_iter *it = MP_OBJ_TO_PTR(self);
    if (it->function == MP_OBJ_NULL) return MP_OBJ_STOP_ITERATION;
    mp_obj_t x = mp_call_function_0(it->function);
    if (!mp_obj_equal(x, it->sentinel)) return x;
    it->function = MP_OBJ_NULL;
    return MP_OBJ_STOP_ITERATION;
}
static MP_DEFINE_CONST_OBJ_TYPE(call_iter_type, MP_QSTR_iterator, MP_TYPE_FLAG_ITER_IS_ITERNEXT, iter, call_iter_next);
mp_obj_t planpi_call_iter(mp_obj_t function, mp_obj_t sentinel) {
    struct call_iter *it = mp_obj_malloc(struct call_iter, &call_iter_type);
    it->function = function;
    it->sentinel = sentinel;
    return MP_OBJ_FROM_PTR(it);
}

/* What (*a, b), [*a, b] and {*a, b} call. */
static mp_obj_t planpi_tuple_of(size_t n, const mp_obj_t *args) { return mp_obj_new_tuple(n, args); }
static mp_obj_t planpi_list_of(size_t n, const mp_obj_t *args) { return mp_obj_new_list(n, (mp_obj_t *)args); }
static mp_obj_t planpi_set_of(size_t n, const mp_obj_t *args) { return mp_obj_new_set(n, (mp_obj_t *)args); }
MP_DEFINE_CONST_FUN_OBJ_VAR(planpi_tuple_of_obj, 0, planpi_tuple_of);
MP_DEFINE_CONST_FUN_OBJ_VAR(planpi_list_of_obj, 0, planpi_list_of);
MP_DEFINE_CONST_FUN_OBJ_VAR(planpi_set_of_obj, 0, planpi_set_of);

MP_NORETURN void planpi_raise_binary_op(mp_binary_op_t op, mp_obj_t lhs, mp_obj_t rhs) {
    static const char symbols[][5] = {
        [MP_BINARY_OP_LESS] = "<", [MP_BINARY_OP_MORE] = ">", [MP_BINARY_OP_LESS_EQUAL] = "<=", [MP_BINARY_OP_MORE_EQUAL] = ">=",
        [MP_BINARY_OP_INPLACE_OR] = "|=", "^=", "&=", "<<=", ">>=", "+=", "-=", "*=", "@=", "//=", "/=", "%=", "**=",
        [MP_BINARY_OP_OR] = "|", "^", "&", "<<", ">>", "+", "-", "*", "@", "//", "/", "%", "**",
    };
    const char *a = mp_obj_get_type_str(lhs), *b = mp_obj_get_type_str(rhs);
    const char *s = (size_t)op < MP_ARRAY_SIZE(symbols) ? symbols[op] : "";
    if ((op == MP_BINARY_OP_ADD || op == MP_BINARY_OP_INPLACE_ADD) &&
        (mp_obj_is_str(lhs) || mp_obj_is_type(lhs, &mp_type_list) || mp_obj_is_type(lhs, &mp_type_tuple)))
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("can only concatenate %s (not \"%s\") to %s"), a, b, a);
    if (op == MP_BINARY_OP_LESS || op == MP_BINARY_OP_MORE || op == MP_BINARY_OP_LESS_EQUAL || op == MP_BINARY_OP_MORE_EQUAL)
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("'%s' not supported between instances of '%s' and '%s'"), s, a, b);
    mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("unsupported operand type(s) for %s: '%s' and '%s'"),
        *s ? s : qstr_str(mp_binary_op_method_name[op]), a, b);
}

/* ---- a / b for large integers, rounded once ---- */
mp_obj_t planpi_int_divide(mp_obj_t a, mp_obj_t b) {
    mp_int_t shift = 66 - MP_OBJ_SMALL_INT_VALUE(planpi_bit_length(a)) + MP_OBJ_SMALL_INT_VALUE(planpi_bit_length(b));
    mp_obj_t zero = MP_OBJ_NEW_SMALL_INT(0);
    bool negative = mp_obj_is_true(binary(MP_BINARY_OP_LESS, a, zero)) != mp_obj_is_true(binary(MP_BINARY_OP_LESS, b, zero));
    a = mp_unary_op(MP_UNARY_OP_ABS, a);
    b = mp_unary_op(MP_UNARY_OP_ABS, b);
    if (shift > 0) a = binary(MP_BINARY_OP_LSHIFT, a, MP_OBJ_NEW_SMALL_INT(shift));
    else b = binary(MP_BINARY_OP_LSHIFT, b, MP_OBJ_NEW_SMALL_INT(-shift));
    mp_obj_t q = binary(MP_BINARY_OP_FLOOR_DIVIDE, a, b);
    if (!mp_obj_equal(binary(MP_BINARY_OP_MULTIPLY, q, b), a)) q = binary(MP_BINARY_OP_OR, q, MP_OBJ_NEW_SMALL_INT(1));
    mp_float_t x = ldexp(mp_obj_get_float(q), -shift);
    if (isinf(x)) mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("integer division result too large for a float"));
    return mp_obj_new_float(negative ? -x : x);
}

/* What an instance of a subclass of a built-in type holds, or the object itself. */
mp_obj_t planpi_plain(mp_obj_t o) {
    static const mp_obj_type_t *const types[] = { &mp_type_int, &mp_type_str, &mp_type_float, &mp_type_list, &mp_type_tuple, &mp_type_dict,
        &mp_type_set, &mp_type_frozenset, &mp_type_bytes, &mp_type_bytearray, &mp_type_complex };
    if (!mp_obj_is_obj(o) || !mp_obj_is_instance_type(mp_obj_get_type(o))) return o;
    for (size_t i = 0; i < MP_ARRAY_SIZE(types); i++) {
        mp_obj_t native = mp_obj_cast_to_native_base(o, MP_OBJ_FROM_PTR(types[i]));
        if (native != MP_OBJ_NULL && native != MP_OBJ_SENTINEL) return native;
    }
    return o;
}

/* ---- special methods of the built-in types, which MicroPython has as slots only ---- */
typedef struct { mp_obj_base_t base; mp_binary_op_t op; bool reverse; } operator_t;

static mp_obj_t operator_call(mp_obj_t self, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 2, 2, false);
    operator_t *o = MP_OBJ_TO_PTR(self);
    return o->reverse ? mp_binary_op(o->op, args[1], planpi_plain(args[0])) : mp_binary_op(o->op, planpi_plain(args[0]), args[1]);
}
static MP_DEFINE_CONST_OBJ_TYPE(operator_type, MP_QSTR_method_hyphen_wrapper, MP_TYPE_FLAG_BINDS_SELF, call, operator_call);

static mp_obj_t native_getitem(mp_obj_t o, mp_obj_t i) { return mp_obj_subscr(planpi_plain(o), i, MP_OBJ_SENTINEL); }
static MP_DEFINE_CONST_FUN_OBJ_2(native_getitem_obj, native_getitem);
static mp_obj_t native_setitem(mp_obj_t o, mp_obj_t i, mp_obj_t v) { mp_obj_subscr(planpi_plain(o), i, v); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_3(native_setitem_obj, native_setitem);
static mp_obj_t native_delitem(mp_obj_t o, mp_obj_t i) { mp_obj_subscr(planpi_plain(o), i, MP_OBJ_NULL); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_2(native_delitem_obj, native_delitem);
static mp_obj_t native_contains(mp_obj_t o, mp_obj_t x) { return mp_binary_op(MP_BINARY_OP_CONTAINS, planpi_plain(o), x); }
static MP_DEFINE_CONST_FUN_OBJ_2(native_contains_obj, native_contains);
static mp_obj_t native_str(mp_obj_t o) { return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_str), planpi_plain(o)); }
static MP_DEFINE_CONST_FUN_OBJ_1(native_str_obj, native_str);
static mp_obj_t native_iter(mp_obj_t o) { return mp_getiter(planpi_plain(o), NULL); }
static MP_DEFINE_CONST_FUN_OBJ_1(native_iter_obj, native_iter);
static mp_obj_t native_call(size_t n_args, const mp_obj_t *args, mp_map_t *kw) {
    size_t n = 0;
    mp_obj_t *all = m_new(mp_obj_t, n_args + 2 * kw->used);
    for (size_t i = 1; i < n_args; i++) all[n++] = args[i];
    for (size_t i = 0; i < kw->alloc; i++)
        if (mp_map_slot_is_filled(kw, i)) { all[n++] = kw->table[i].key; all[n++] = kw->table[i].value; }
    return mp_call_function_n_kw(args[0], n_args - 1, kw->used, all);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(native_call_obj, 1, native_call);

static mp_obj_t native_len(mp_obj_t o) { return mp_obj_len(planpi_plain(o)); }
static MP_DEFINE_CONST_FUN_OBJ_1(native_len_obj, native_len);
static mp_obj_t native_repr(mp_obj_t o) { return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_builtin_repr_obj), planpi_plain(o)); }
static MP_DEFINE_CONST_FUN_OBJ_1(native_repr_obj, native_repr);
static mp_obj_t native_hash(mp_obj_t o) { return mp_unary_op(MP_UNARY_OP_HASH, planpi_plain(o)); }
static MP_DEFINE_CONST_FUN_OBJ_1(native_hash_obj, native_hash);

mp_obj_t planpi_native_method(const mp_obj_type_t *t, qstr name) {
    const char *s = qstr_str(name);
    if (s[0] != '_' || s[1] != '_') return MP_OBJ_NULL;
    bool number = t == &mp_type_int || t == &mp_type_bool || t == &mp_type_float || t == &mp_type_complex;
    bool text = t == &mp_type_str || t == &mp_type_bytes || t == &mp_type_bytearray;
    bool sequence = text || t == &mp_type_list || t == &mp_type_tuple;
    bool set = t == &mp_type_set || t == &mp_type_frozenset, dict = t == &mp_type_dict;
    bool changes = t == &mp_type_list || t == &mp_type_bytearray || dict;
    switch (name) {
    case MP_QSTR___iter__:
        return MP_OBJ_TYPE_HAS_SLOT(t, iter) && t != &mp_type_type ? MP_OBJ_FROM_PTR(&native_iter_obj) : MP_OBJ_NULL;
    case MP_QSTR___call__: return MP_OBJ_TYPE_HAS_SLOT(t, call) ? MP_OBJ_FROM_PTR(&native_call_obj) : MP_OBJ_NULL;
    case MP_QSTR___len__: return sequence || set || dict || t == &mp_type_range ? MP_OBJ_FROM_PTR(&native_len_obj) : MP_OBJ_NULL;
    case MP_QSTR___contains__: return sequence || set || dict || t == &mp_type_range ? MP_OBJ_FROM_PTR(&native_contains_obj) : MP_OBJ_NULL;
    case MP_QSTR___getitem__: return sequence || dict ? MP_OBJ_FROM_PTR(&native_getitem_obj) : MP_OBJ_NULL;
    case MP_QSTR___setitem__: return changes ? MP_OBJ_FROM_PTR(&native_setitem_obj) : MP_OBJ_NULL;
    case MP_QSTR___delitem__: return changes ? MP_OBJ_FROM_PTR(&native_delitem_obj) : MP_OBJ_NULL;
    case MP_QSTR___repr__: return MP_OBJ_FROM_PTR(&native_repr_obj);
    case MP_QSTR___str__: return MP_OBJ_FROM_PTR(&native_str_obj);
    case MP_QSTR___hash__:
        return number || t == &mp_type_str || t == &mp_type_bytes || t == &mp_type_tuple || t == &mp_type_frozenset ? MP_OBJ_FROM_PTR(&native_hash_obj) : MP_OBJ_NULL;
    }
    if (name > 255 || !(number || sequence || set || dict)) return MP_OBJ_NULL;
    for (int op = 0; op < MP_BINARY_OP_NUM_RUNTIME; op++) {
        if (mp_binary_op_method_name[op] != name) continue;
        bool reverse = op >= MP_BINARY_OP_REVERSE_OR && op <= MP_BINARY_OP_REVERSE_POWER;
        int plain = reverse ? op - (MP_BINARY_OP_REVERSE_OR - MP_BINARY_OP_OR) : op;
        bool compare = plain <= MP_BINARY_OP_NOT_EQUAL;
        bool known = compare || number
            || (sequence && (plain == MP_BINARY_OP_ADD || plain == MP_BINARY_OP_MULTIPLY || (t == &mp_type_str && plain == MP_BINARY_OP_MODULO)
                || (t == &mp_type_list && (plain == MP_BINARY_OP_INPLACE_ADD || plain == MP_BINARY_OP_INPLACE_MULTIPLY))))
            || ((set || dict) && plain == MP_BINARY_OP_OR)
            || (set && (plain == MP_BINARY_OP_AND || plain == MP_BINARY_OP_XOR || plain == MP_BINARY_OP_SUBTRACT));
        if (!known) return MP_OBJ_NULL;
        operator_t *o = mp_obj_malloc(operator_t, &operator_type);
        o->op = plain;
        o->reverse = reverse;
        return MP_OBJ_FROM_PTR(o);
    }
    return MP_OBJ_NULL;
}

/* ---- the match statement: the parts of the subject to look at, or None ---- */
static mp_obj_t match_seq(mp_obj_t o, mp_obj_t before_in, mp_obj_t after_in) {
    mp_int_t before = mp_obj_get_int(before_in), after = mp_obj_get_int(after_in);
    if (before < 0 || before > 10000 || after > 10000) mp_raise_ValueError(NULL);
    mp_obj_t mark[2];
    mp_load_method_maybe(o, MP_QSTR__is_sequence_, mark);
    mp_obj_t plain = planpi_plain(o);
    if (mark[0] == MP_OBJ_NULL && !mp_obj_is_type(plain, &mp_type_list) && !mp_obj_is_tuple_compatible(plain)
        && !mp_obj_is_type(plain, &mp_type_range) && !mp_obj_is_type(plain, &mp_type_array)) return mp_const_none;
    mp_obj_t all = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_list), o);
    size_t n;
    mp_obj_t *items;
    mp_obj_list_get(all, &n, &items);
    if (after < 0) return n == (size_t)before ? mp_obj_new_tuple(n, items) : mp_const_none;
    if (n < (size_t)before + after) return mp_const_none;
    mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(before + 1 + after, NULL));
    for (mp_int_t i = 0; i < before; i++) t->items[i] = items[i];
    t->items[before] = mp_const_none;
    for (mp_int_t i = 0; i < after; i++) t->items[before + 1 + i] = items[n - after + i];
    t->items[before] = mp_obj_new_list(n - before - after, items + before);
    return MP_OBJ_FROM_PTR(t);
}
MP_DEFINE_CONST_FUN_OBJ_3(planpi_match_seq_obj, match_seq);

static mp_obj_t match_map(mp_obj_t o, mp_obj_t keys, mp_obj_t want_rest) {
    mp_obj_t d = planpi_plain(o);
    if (!mp_obj_is_dict_or_ordereddict(d)) {
        mp_obj_t m[2];
        if (!mp_obj_is_instance_type(mp_obj_get_type(o))) return mp_const_none;
        mp_load_method_maybe(o, MP_QSTR_keys, m);
        if (m[0] == MP_OBJ_NULL) return mp_const_none;
        d = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_dict), o);
    }
    size_t n;
    mp_obj_t *k;
    mp_obj_tuple_get(keys, &n, &k);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < n; i++) {
        mp_map_elem_t *e = mp_map_lookup(mp_obj_dict_get_map(d), k[i], MP_MAP_LOOKUP);
        if (!e) return mp_const_none;
        mp_obj_list_append(out, e->value);
    }
    if (mp_obj_is_true(want_rest)) {
        mp_obj_t rest = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_dict), d);
        for (size_t i = 0; i < n; i++) mp_obj_dict_delete(rest, k[i]);
        mp_obj_list_append(out, rest);
    }
    return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_tuple), out);
}
MP_DEFINE_CONST_FUN_OBJ_3(planpi_match_map_obj, match_map);

static mp_obj_t match_class(size_t n_args, const mp_obj_t *args) {
    static const mp_obj_type_t *const whole[] = { &mp_type_bool, &mp_type_bytearray, &mp_type_bytes, &mp_type_dict, &mp_type_float,
        &mp_type_frozenset, &mp_type_int, &mp_type_list, &mp_type_set, &mp_type_str, &mp_type_tuple };
    mp_obj_t o = args[0], cls = args[1];
    size_t positional = mp_obj_get_int(args[2]), n;
    mp_obj_t *names;
    mp_obj_tuple_get(args[3], &n, &names);
    if (!mp_obj_is_type(cls, &mp_type_type)) mp_raise_TypeError(MP_ERROR_TEXT("called match pattern must be a class"));
    if (!mp_obj_is_true(mp_call_function_2(MP_OBJ_FROM_PTR(&mp_builtin_isinstance_obj), o, cls))) return mp_const_none;
    mp_obj_t out = mp_obj_new_list(0, NULL);
    if (positional) {
        bool self = false;
        for (size_t i = 0; i < MP_ARRAY_SIZE(whole); i++) self = self || cls == MP_OBJ_FROM_PTR(whole[i]);
        mp_obj_t fields[2], *f = NULL;
        size_t known = 1;
        if (!self) {
            known = 0;
            mp_load_method_maybe(cls, MP_QSTR___match_args__, fields);
            if (fields[0] != MP_OBJ_NULL) mp_obj_get_array(fields[0], &known, &f);
        }
        if (positional > known) {
            mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("%q() accepts %d positional sub-patterns (%d given)"),
                (qstr)((mp_obj_type_t *)MP_OBJ_TO_PTR(cls))->name, (int)known, (int)positional);
        }
        for (size_t i = 0; i < positional; i++) {
            mp_obj_t v[2] = { o };
            if (!self) {
                mp_load_method_maybe(o, mp_obj_str_get_qstr(f[i]), v);
                if (v[0] == MP_OBJ_NULL) return mp_const_none;
                v[0] = mp_load_attr(o, mp_obj_str_get_qstr(f[i]));
            }
            mp_obj_list_append(out, v[0]);
        }
    }
    for (size_t i = 0; i < n; i++) {
        mp_obj_t v[2];
        mp_load_method_maybe(o, mp_obj_str_get_qstr(names[i]), v);
        if (v[0] == MP_OBJ_NULL) return mp_const_none;
        mp_obj_list_append(out, mp_load_attr(o, mp_obj_str_get_qstr(names[i])));
    }
    return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_tuple), out);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_match_class_obj, 4, 4, match_class);
