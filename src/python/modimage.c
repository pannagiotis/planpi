/* The _image module: pictures from the web, as PPM files that the desktop can show. */
#include "py/runtime.h"
#include "py/objstr.h"
#include "port.h"
#include "image.h"

void *image_alloc(size_t size) { return size && size <= PROGRAM_HEAP ? m_tracked_calloc(1, size) : NULL; }
void image_free(void *p) { if (p) m_tracked_free(p); }

/* size(data): (width, height, "png", "jpeg", "gif", "webp", "svg" or "svg shape": this has no size of its own), or None */
static mp_obj_t size_(mp_obj_t in) {
    mp_buffer_info_t b;
    int w, h;
    mp_get_buffer_raise(in, &b, MP_BUFFER_READ);
    const char *kind = image_size(b.buf, b.len, &w, &h);
    if (!kind) return mp_const_none;
    mp_obj_t t[3] = { MP_OBJ_NEW_SMALL_INT(w), MP_OBJ_NEW_SMALL_INT(h), mp_obj_new_str(kind, strlen(kind)) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(size_obj, size_);

/* ppm(data, width, height, background[, (x, y, width, height)[, color, fill]]): the picture in that size, or that part
 * of it, as the bytes of a PPM file. The colors are for an svg: of the text around it, and of what doesn't say its own. */
static mp_obj_t ppm(size_t n, const mp_obj_t *args) {
    int w = mp_obj_get_int(args[1]), h = mp_obj_get_int(args[2]);
    uint32_t background = mp_obj_get_int_truncated(args[3]);
    if (w < 1 || h < 1 || w > 4096 || h > 4096) mp_raise_ValueError(MP_ERROR_TEXT("wrong size"));
    int x = 0, y = 0, cw = w, ch = h, own_w, own_h;
    if (n > 4 && args[4] != mp_const_none) {
        mp_obj_t *part;
        mp_obj_get_array_fixed_n(args[4], 4, &part);
        x = mp_obj_get_int(part[0]); y = mp_obj_get_int(part[1]); cw = mp_obj_get_int(part[2]); ch = mp_obj_get_int(part[3]);
        if (x < 0 || y < 0 || cw < 1 || ch < 1 || x > w - cw || y > h - ch) mp_raise_ValueError(MP_ERROR_TEXT("wrong part"));
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[0], &b, MP_BUFFER_READ);
    vstr_t v;
    vstr_init(&v, 24 + cw * ch * 3);
    vstr_printf(&v, "P6 %d %d 255\n", cw, ch);
    uint8_t *to = (uint8_t *)vstr_add_len(&v, cw * ch * 3), *all = to;
    if (cw != w || ch != h) {
        if (w * h > 4 << 20 || !(all = image_alloc(w * h * 3))) mp_raise_type(&mp_type_MemoryError);
    }
    memset(all, 255, w * h * 3);
    const char *kind = n > 6 ? image_size(b.buf, b.len, &own_w, &own_h) : NULL;
    const char *wrong = kind && *kind == 's' ? svg_decode(b.buf, b.len, w, h, background, mp_obj_get_int_truncated(args[5]), mp_obj_get_int_truncated(args[6]), all)
        : image_decode(b.buf, b.len, w, h, background, all);
    if (all != to) {
        for (int i = 0; i < ch; i++) memcpy(to + i * cw * 3, all + ((y + i) * w + x) * 3, cw * 3);
        image_free(all);
    }
    if (wrong) mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("the picture is %s"), wrong);
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(ppm_obj, 4, 7, ppm);

static const mp_rom_map_elem_t image_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__image) },
    { MP_ROM_QSTR(MP_QSTR_size), MP_ROM_PTR(&size_obj) },
    { MP_ROM_QSTR(MP_QSTR_ppm), MP_ROM_PTR(&ppm_obj) },
};
static MP_DEFINE_CONST_DICT(image_globals, image_globals_table);
const mp_obj_module_t image_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&image_globals };
MP_REGISTER_MODULE(MP_QSTR__image, image_module);
