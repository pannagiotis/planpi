/* _moving: for lib/moving.py, which writes a running program down and makes it again. See src/moving.c. */
#include <string.h>

#include "py/objstr.h"
#include "py/runtime.h"
#include "port.h"
#include "../user/calls.h"

static uint32_t number(mp_obj_t o) { return mp_obj_get_int_truncated(o); }

/* hold(pid): it stands still from now on; 0, or a negative number: why not */
static mp_obj_t py_hold(mp_obj_t pid) {
    int r = moving(MOVING_HOLD, number(pid), 0, 0, 0);
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moving_hold_obj, py_hold);

/* go(pid): lets it go on, or begin */
static mp_obj_t py_go(mp_obj_t pid) { moving(MOVING_GO, number(pid), 0, 0, 0); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_1(moving_go_obj, py_go);

/* head(pid): a struct moving_head, as bytes */
static mp_obj_t py_head(mp_obj_t pid) {
    vstr_t v;
    vstr_init_len(&v, sizeof(struct moving_head));
    if (!moving(MOVING_HEAD, number(pid), (uint32_t)v.buf, 0, 0)) mp_raise_ValueError(MP_ERROR_TEXT("this program isn't held"));
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moving_head_obj, py_head);

/* files(pid): what it has used in /home: each name, then the real one, in lines */
static mp_obj_t py_files(mp_obj_t pid) {
    vstr_t v;
    for (uint32_t cap = 4096;;) {
        vstr_init_len(&v, cap);
        uint32_t size = moving(MOVING_FILES, number(pid), (uint32_t)v.buf, cap, 0);
        if (size < cap) { v.len = size; return mp_obj_new_str_from_vstr(&v); }
        cap = size + 1;
    }
}
static MP_DEFINE_CONST_FUN_OBJ_1(moving_files_obj, py_files);

/* get(pid, address, buffer): fills the buffer from its memory */
static mp_obj_t py_get(mp_obj_t pid, mp_obj_t at, mp_obj_t to) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(to, &b, MP_BUFFER_WRITE);
    if (!moving(MOVING_GET, number(pid), number(at), (uint32_t)b.buf, b.len)) mp_raise_ValueError(MP_ERROR_TEXT("not its memory"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(moving_get_obj, py_get);

/* put(pid, address, data): into one that hasn't begun */
static mp_obj_t py_put(mp_obj_t pid, mp_obj_t at, mp_obj_t from) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(from, &b, MP_BUFFER_READ);
    if (!moving(MOVING_PUT, number(pid), number(at), (uint32_t)b.buf, b.len)) mp_raise_ValueError(MP_ERROR_TEXT("not its memory"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(moving_put_obj, py_put);

/* make(head, args, space, windows): a program that begins with go(). Its pid, or a negative number: why not */
static mp_obj_t py_make(size_t n, const mp_obj_t *a) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[0], &b, MP_BUFFER_READ);
    if (b.len != sizeof(struct moving_head)) return MP_OBJ_NEW_SMALL_INT(-6);
    struct moving_make m = { (uint32_t)b.buf, (uint32_t)mp_obj_str_get_str(a[1]), (uint32_t)mp_obj_str_get_str(a[2]), (uint32_t)mp_obj_str_get_str(a[3]) };
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(moving(MOVING_MAKE, (uint32_t)&m, 0, 0, 0));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moving_make_obj, 4, 4, py_make);

/* own(pid, path): the window becomes that program's, which hasn't begun */
static mp_obj_t py_own(mp_obj_t pid, mp_obj_t path) { return mp_obj_new_bool(moving(MOVING_OWN, number(pid), (uint32_t)mp_obj_str_get_str(path), 0, 0)); }
static MP_DEFINE_CONST_FUN_OBJ_2(moving_own_obj, py_own);

static const mp_rom_map_elem_t moving_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__moving) },
    { MP_ROM_QSTR(MP_QSTR_hold), MP_ROM_PTR(&moving_hold_obj) },
    { MP_ROM_QSTR(MP_QSTR_go), MP_ROM_PTR(&moving_go_obj) },
    { MP_ROM_QSTR(MP_QSTR_head), MP_ROM_PTR(&moving_head_obj) },
    { MP_ROM_QSTR(MP_QSTR_files), MP_ROM_PTR(&moving_files_obj) },
    { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&moving_get_obj) },
    { MP_ROM_QSTR(MP_QSTR_put), MP_ROM_PTR(&moving_put_obj) },
    { MP_ROM_QSTR(MP_QSTR_make), MP_ROM_PTR(&moving_make_obj) },
    { MP_ROM_QSTR(MP_QSTR_own), MP_ROM_PTR(&moving_own_obj) },
};
static MP_DEFINE_CONST_DICT(moving_globals, moving_globals_table);
const mp_obj_module_t moving_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&moving_globals };
MP_REGISTER_MODULE(MP_QSTR__moving, moving_module);
