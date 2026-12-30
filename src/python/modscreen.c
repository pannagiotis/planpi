/* The _screen module: what the desktop needs for drawing. Programs use folders in
 * /windows instead; see root/lib/window.py. */
#include <string.h>

#include "py/mperrno.h"
#include "py/misc.h"
#include "py/runtime.h"
#include "port.h"
#include "image.h"

static void need_screen(void) {
    if (screen_owner != task_pid() || !draw_buffer) mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("this program does not own the screen"));
}

static void ints(const mp_obj_t *args, int n, int *out) {
    for (int i = 0; i < n; i++) out[i] = mp_obj_get_int(args[i]);
    need_screen();                              /* last: the lines above may run any program code */
}

/* open([width, height]): also changes the size of a screen that is open */
static mp_obj_t screen_open_(size_t n, const mp_obj_t *args) {
    int w = n == 2 ? mp_obj_get_int(args[0]) : 1024, h = n == 2 ? mp_obj_get_int(args[1]) : 768;
    planpi_only_unlimited();
    if (!screen_open(w, h)) mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("graphics are in use or not available"));
    mp_obj_t size[2] = { MP_OBJ_NEW_SMALL_INT(gfx_w), MP_OBJ_NEW_SMALL_INT(gfx_h) };
    return mp_obj_new_tuple(2, size);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(open_obj, 0, 2, screen_open_);

static mp_obj_t screen_close_(void) {
    if (screen_owner == task_pid()) screen_close();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(close_obj, screen_close_);

/* poweroff(): only for the program that shows the desktop; others can't end everything */
static mp_obj_t screen_poweroff(void) {
    need_screen();
    machine_off();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(poweroff_obj, screen_poweroff);

/* clip(x, y, w, h): only this area is drawn on from now on */
static mp_obj_t screen_clip(size_t n, const mp_obj_t *args) {
    int a[4];
    (void)n;
    ints(args, 4, a);
    draw_clip(a[0], a[1], a[2], a[3]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(clip_obj, 4, 4, screen_clip);

static mp_obj_t screen_show_(size_t n, const mp_obj_t *args) {
    int a[4];
    (void)n;
    ints(args, 4, a);
    /* cut down first: the kernel's version expects sane numbers */
    int x0 = MAX(0, MIN(a[0], gfx_w)), y0 = MAX(0, MIN(a[1], gfx_h));
    int64_t x1 = (int64_t)a[0] + a[2], y1 = (int64_t)a[1] + a[3];
    if (x1 > gfx_w) x1 = gfx_w;
    if (y1 > gfx_h) y1 = gfx_h;
    if (x1 > x0 && y1 > y0) screen_show(x0, y0, x1 - x0, y1 - y0);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(show_obj, 4, 4, screen_show_);

/* fill(x, y, w, h, color): colors are 0xRRGGBB */
static mp_obj_t screen_fill(size_t n, const mp_obj_t *args) {
    int a[5];
    (void)n;
    ints(args, 5, a);
    draw_fill(a[0], a[1], a[2], a[3], a[4]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fill_obj, 5, 5, screen_fill);

static mp_obj_t screen_shade(size_t n, const mp_obj_t *args) {
    int a[4];
    (void)n;
    ints(args, 4, a);
    draw_shade(a[0], a[1], a[2], a[3]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(shade_obj, 4, 4, screen_shade);

static mp_obj_t screen_gradient(size_t n, const mp_obj_t *args) {
    int a[6];
    (void)n;
    ints(args, 6, a);
    draw_gradient(a[0], a[1], a[2], a[3], a[4], a[5]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(gradient_obj, 6, 6, screen_gradient);

/* text(x, y, string, color[, style]): style 1: bold, 2: twice as large, 3: both */
static mp_obj_t screen_text(size_t n, const mp_obj_t *args) {
    int a[2], color[2] = { 0, 0 };
    size_t len;
    ints(args + 3, n - 3, color);
    ints(args, 2, a);
    const char *s = mp_obj_str_get_data(args[2], &len);
    draw_text(a[0], a[1], s, len, color[0], color[1]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(text_obj, 4, 5, screen_text);

/* Reads the size from the start of a PPM file (P6, 255 levels); returns where the pixels begin, or 0. */
static int picture_header(const char *path, int size[2]) {
    char head[256];
    int len = fs_read_at(path, 0, head, sizeof head), at = 2, values[3];
    if (len < 11 || head[0] != 'P' || head[1] != '6') return 0;
    for (int i = 0; i < 3; i++) {
        for (; at < len && (unichar_isspace(head[at]) || head[at] == '#'); at++)
            if (head[at] == '#') while (at < len && head[at] != '\n') at++;
        int digits = 0;
        for (values[i] = 0; at < len && head[at] >= '0' && head[at] <= '9' && digits < 5; digits++)
            values[i] = values[i] * 10 + head[at++] - '0';
        if (!digits) return 0;
    }
    if (at >= len || !values[0] || !values[1] || values[0] > 4096 || values[1] > 4096 || values[2] != 255) return 0;
    size[0] = values[0];
    size[1] = values[1];
    return at + 1;
}

/* picture(path[, x, y]): draws a PPM file, if a position is given. Returns (width, height), or None if it isn't one. */
static mp_obj_t screen_picture(size_t n, const mp_obj_t *args) {
    char path[PATH_CAP];
    int size[2], at[2] = { 0, 0 };
    if (!path_join(program->cwd, mp_obj_str_get_str(args[0]), path)) return mp_const_none;
    planpi_check(path, READ);
    if (n == 2) mp_raise_TypeError(MP_ERROR_TEXT("x without y"));
    if (n == 3) ints(args + 1, 2, at);
    int offset = picture_header(path, size);
    if (!offset) return mp_const_none;
    if (n == 3 && at[0] > -0x10000 && at[0] < 0x10000 && at[1] > -0x10000 && at[1] < 0x10000) {
        int row = size[0] * 3;
        uint8_t *pixels = m_new(uint8_t, row);
        for (int y = 0; y < size[1]; y++) {
            if (!draw_visible(at[0], at[1] + y, size[0], 1)) continue;
            if (fs_read_at(path, offset + y * row, (char *)pixels, row) != row) break;
            draw_image(at[0], at[1] + y, size[0], 1, pixels);
        }
        m_del(uint8_t, pixels, row);
    }
    mp_obj_t result[2] = { MP_OBJ_NEW_SMALL_INT(size[0]), MP_OBJ_NEW_SMALL_INT(size[1]) };
    return mp_obj_new_tuple(2, result);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(picture_obj, 1, 3, screen_picture);

/* wallpaper([data]): with a PNG, JPEG or GIF picture, keeps it in the size of the screen, cut off
 * where it has another shape; None forgets it. Without: draws it. Returns whether there is one. */
static uint8_t *paper;
static int paper_w, paper_h;
static mp_obj_t screen_wallpaper(size_t n, const mp_obj_t *args) {
    need_screen();
    if (n) {
        program_heap_free(paper);
        paper = NULL;
        mp_buffer_info_t b;
        int w, h;
        if (args[0] == mp_const_none) return mp_const_false;
        mp_get_buffer_raise(args[0], &b, MP_BUFFER_READ);
        if (!image_size(b.buf, b.len, &w, &h)) return mp_const_false;
        int to_w = gfx_w, to_h = MAX(1, (int64_t)h * gfx_w / w);
        if (to_h < gfx_h) { to_h = gfx_h; to_w = MAX(gfx_w, (int64_t)w * gfx_h / h); }
        if (to_w > 4 * gfx_w || to_h > 4 * gfx_h) { to_w = gfx_w; to_h = gfx_h; }   /* a strip: it becomes wider */
        uint8_t *to = program_heap_alloc((size_t)to_w * to_h * 3);
        if (!to) return mp_const_false;
        if (image_decode(b.buf, b.len, to_w, to_h, 0, to)) { program_heap_free(to); return mp_const_false; }
        const uint8_t *from = to + ((size_t)(to_h - gfx_h) / 2 * to_w + (to_w - gfx_w) / 2) * 3;
        for (int y = 0; y < gfx_h; y++) memmove(to + (size_t)y * gfx_w * 3, from + (size_t)y * to_w * 3, gfx_w * 3);
        paper = to;
        paper_w = gfx_w;
        paper_h = gfx_h;
    } else if (paper) draw_image(0, 0, paper_w, paper_h, paper);
    return mp_obj_new_bool(paper != NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(wallpaper_obj, 0, 1, screen_wallpaper);

/* console(x, y, top, from, to): the text console, 8 by 16 pixels for each character. top: the first
 * row; from, to: what is marked. Rows are counted since the last change of size, and a place in the
 * text is its row * columns + column. */
static mp_obj_t screen_console(size_t n, const mp_obj_t *args) {
    int x = mp_obj_get_int(args[0]), y = mp_obj_get_int(args[1]);
    uint32_t v[3];
    for (int i = 0; i < 3; i++) v[i] = mp_obj_get_int_truncated(args[2 + i]);
    (void)n;
    need_screen();
    if (x > -gfx_w && x < gfx_w && y > -gfx_h && y < gfx_h) console_draw(x, y, v[0], v[1], v[2]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(console_obj, 5, 5, screen_console);

/* console_place(): (columns, rows, number of the first row that is seen without scrolling, rows that
 * are kept above it, whether a program moves the cursor around) */
static mp_obj_t screen_console_place(void) {
    need_screen();
    struct console_place p = console_place();
    mp_obj_t o[5] = { MP_OBJ_NEW_SMALL_INT(p.cols), MP_OBJ_NEW_SMALL_INT(p.rows), mp_obj_new_int_from_uint(p.first), MP_OBJ_NEW_SMALL_INT(p.past), mp_obj_new_bool(console_positioned) };
    return mp_obj_new_tuple(5, o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(console_place_obj, screen_console_place);

/* console_size(columns, rows): changes it, if there is memory */
static mp_obj_t screen_console_size(mp_obj_t cols, mp_obj_t rows) {
    int w = mp_obj_get_int(cols), h = mp_obj_get_int(rows), before = console_columns() << 16 | console_rows();
    need_screen();
    bool ok = console_resize(w, h);
    if (console_positioned && before != (console_columns() << 16 | console_rows())) input_type(KEY_RESIZED);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_2(console_size_obj, screen_console_size);

/* console_text(from, to): the text between two places */
static mp_obj_t screen_console_text(mp_obj_t from, mp_obj_t to) {
    uint32_t a = mp_obj_get_int_truncated(from), b = mp_obj_get_int_truncated(to);
    need_screen();
    vstr_t v;
    size_t n = console_text(a, b, NULL, 0);
    vstr_init_len(&v, n);
    v.len = console_text(a, b, v.buf, n);       /* a program may have printed something in between */
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_2(console_text_obj, screen_console_text);

/* shell_folder(): the folder that names in the text console mostly belong to */
static mp_obj_t screen_shell_folder(void) {
    need_screen();
    const char *path = shell_folder();
    return mp_obj_new_str(path, strlen(path));
}
static MP_DEFINE_CONST_FUN_OBJ_0(shell_folder_obj, screen_shell_folder);

/* paste(text): types all of it into the text console */
static mp_obj_t screen_paste(mp_obj_t text) {
    size_t size, n = 0;
    const char *s = mp_obj_str_get_data(text, &size);
    need_screen();
    uint32_t *keys = kmalloc(size * 4 + 4);
    if (!keys) mp_raise_type(&mp_type_MemoryError);
    for (const byte *p = (const byte *)s, *end = p + size; p < end; p = utf8_next_char(p)) keys[n++] = utf8_get_char(p);
    input_paste(keys, n);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(paste_obj, screen_paste);

/* type(key): sends a key to the text console */
static mp_obj_t screen_type(mp_obj_t key) {
    int k = mp_obj_get_int(key);
    need_screen();
    if (k > 0 && k < 0x1000000) input_type(k);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(type_obj, screen_type);

/* pointer(shape): 0 an arrow, 1 a hand, 2 a cross, 3 a target, 4 a box */
static mp_obj_t screen_pointer_(mp_obj_t shape) {
    need_screen();
    screen_pointer(mp_obj_get_int(shape));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pointer_obj, screen_pointer_);

/* wait(changes, seconds): waits until there is an event, new text in the console, or
 * planpi.changes("/windows") differs. Returns ([(kind, x, y, value)], new text?) */
static mp_obj_t screen_wait_(mp_obj_t seen, mp_obj_t seconds) {
    uint32_t changes = mp_obj_get_int_truncated(seen);
    mp_float_t s = mp_obj_get_float(seconds);
    need_screen();
    bool text = screen_wait(changes, s > 0 ? s < 1000 ? (uint32_t)(s * 1000) : 1000000 : 0);
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    mp_obj_t list = mp_obj_new_list(0, NULL);
    struct screen_event e;
    while (screen_event(&e)) {
        mp_obj_t item[4] = { MP_OBJ_NEW_SMALL_INT(e.kind), MP_OBJ_NEW_SMALL_INT(e.x), MP_OBJ_NEW_SMALL_INT(e.y), MP_OBJ_NEW_SMALL_INT(e.value) };
        mp_obj_list_append(list, mp_obj_new_tuple(4, item));
    }
    mp_obj_t result[2] = { list, mp_obj_new_bool(text) };
    return mp_obj_new_tuple(2, result);
}
static MP_DEFINE_CONST_FUN_OBJ_2(wait_obj, screen_wait_);

/* question(): what the user is to be asked for the administrator: (number, text, for another password?, no password yet?); or None.
 * Only for the desktop, as is answer(number, password, new password), with None for what isn't given; both None: no.
 * Returns 1: it was right, 0: it was wrong, -1: nobody waits for it any more, -2: the new one is too short, -3: no room. */
static mp_obj_t screen_question(void) {
    struct admin_question q;
    need_screen();
    if (!admin_next(&q)) return mp_const_none;
    mp_obj_t o[4] = { mp_obj_new_int_from_uint(q.number), mp_obj_new_str(q.text, strlen(q.text)), mp_obj_new_bool(q.change), mp_obj_new_bool(q.first) };
    return mp_obj_new_tuple(4, o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(question_obj, screen_question);

static mp_obj_t screen_answer(mp_obj_t number, mp_obj_t password, mp_obj_t new) {
    need_screen();
    return MP_OBJ_NEW_SMALL_INT(admin_answer(mp_obj_get_int_truncated(number), password == mp_const_none ? NULL : mp_obj_str_get_str(password),
                                             new == mp_const_none ? NULL : mp_obj_str_get_str(new)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(answer_obj, screen_answer);

#define INT(name, value) { MP_ROM_QSTR(MP_QSTR_##name), MP_ROM_INT(value) }
static const mp_rom_map_elem_t screen_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__screen) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&open_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&close_obj) },
    { MP_ROM_QSTR(MP_QSTR_poweroff), MP_ROM_PTR(&poweroff_obj) },
    { MP_ROM_QSTR(MP_QSTR_clip), MP_ROM_PTR(&clip_obj) },
    { MP_ROM_QSTR(MP_QSTR_show), MP_ROM_PTR(&show_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill), MP_ROM_PTR(&fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_shade), MP_ROM_PTR(&shade_obj) },
    { MP_ROM_QSTR(MP_QSTR_gradient), MP_ROM_PTR(&gradient_obj) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&text_obj) },
    { MP_ROM_QSTR(MP_QSTR_picture), MP_ROM_PTR(&picture_obj) },
    { MP_ROM_QSTR(MP_QSTR_wallpaper), MP_ROM_PTR(&wallpaper_obj) },
    { MP_ROM_QSTR(MP_QSTR_console), MP_ROM_PTR(&console_obj) },
    { MP_ROM_QSTR(MP_QSTR_console_place), MP_ROM_PTR(&console_place_obj) },
    { MP_ROM_QSTR(MP_QSTR_console_size), MP_ROM_PTR(&console_size_obj) },
    { MP_ROM_QSTR(MP_QSTR_console_text), MP_ROM_PTR(&console_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_shell_folder), MP_ROM_PTR(&shell_folder_obj) },
    { MP_ROM_QSTR(MP_QSTR_paste), MP_ROM_PTR(&paste_obj) },
    { MP_ROM_QSTR(MP_QSTR_type), MP_ROM_PTR(&type_obj) },
    { MP_ROM_QSTR(MP_QSTR_wait), MP_ROM_PTR(&wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_question), MP_ROM_PTR(&question_obj) },
    { MP_ROM_QSTR(MP_QSTR_answer), MP_ROM_PTR(&answer_obj) },
    { MP_ROM_QSTR(MP_QSTR_pointer), MP_ROM_PTR(&pointer_obj) },
    INT(KEY, EVENT_KEY), INT(MOVE, EVENT_MOVE), INT(PRESS, EVENT_PRESS), INT(RELEASE, EVENT_RELEASE), INT(WHEEL, EVENT_WHEEL), INT(LAYOUT, EVENT_LAYOUT),
};
static MP_DEFINE_CONST_DICT(screen_globals, screen_globals_table);
const mp_obj_module_t screen_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&screen_globals };
MP_REGISTER_MODULE(MP_QSTR__screen, screen_module);
