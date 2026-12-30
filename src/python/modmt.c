/* _mt: the Mersenne Twister, for the random module, giving the same numbers as
 * CPython. The state is a bytearray of 625 words; the last one is the position. */
#include "py/runtime.h"
#include "py/objint.h"

enum { N = 624, M = 397 };

static uint32_t *get_state(mp_obj_t o) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_RW);
    if (b.len != (N + 1) * 4 || (uintptr_t)b.buf & 3) mp_raise_ValueError(MP_ERROR_TEXT("bad state"));
    return b.buf;
}

static uint32_t next(uint32_t *mt) {
    if (mt[N] >= N) {
        for (int k = 0; k < N; k++) {
            uint32_t y = (mt[k] & 0x80000000) | (mt[(k + 1) % N] & 0x7fffffff);
            mt[k] = mt[(k + M) % N] ^ y >> 1 ^ (y & 1 ? 0x9908b0df : 0);
        }
        mt[N] = 0;
    }
    uint32_t y = mt[mt[N]++];
    y ^= y >> 11;
    y ^= y << 7 & 0x9d2c5680;
    y ^= y << 15 & 0xefc60000;
    return y ^ y >> 18;
}

/* seed(state, key): the key is bytes, whole 32-bit little-endian words */
static mp_obj_t mt_seed(mp_obj_t state, mp_obj_t key_in) {
    uint32_t *mt = get_state(state);
    mp_buffer_info_t key;
    mp_get_buffer_raise(key_in, &key, MP_BUFFER_READ);
    size_t length = key.len / 4;
    if (!length) mp_raise_ValueError(NULL);
    mt[0] = 19650218;
    for (int k = 1; k < N; k++) mt[k] = 1812433253u * (mt[k - 1] ^ mt[k - 1] >> 30) + k;
    size_t i = 1, j = 0;
    for (size_t k = MAX(N, length); k; k--) {
        uint32_t word;
        memcpy(&word, (const byte *)key.buf + 4 * j, 4);
        mt[i] = (mt[i] ^ (mt[i - 1] ^ mt[i - 1] >> 30) * 1664525u) + word + j;
        if (++i >= N) { mt[0] = mt[N - 1]; i = 1; }
        if (++j >= length) j = 0;
    }
    for (int k = N - 1; k; k--) {
        mt[i] = (mt[i] ^ (mt[i - 1] ^ mt[i - 1] >> 30) * 1566083941u) - i;
        if (++i >= N) { mt[0] = mt[N - 1]; i = 1; }
    }
    mt[0] = 0x80000000;
    mt[N] = N;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_seed_obj, mt_seed);

static mp_obj_t mt_random(mp_obj_t state) {
    uint32_t *mt = get_state(state);
    uint32_t a = next(mt) >> 5, b = next(mt) >> 6;
    return mp_obj_new_float((a * 67108864.0 + b) * (1.0 / 9007199254740992.0));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_random_obj, mt_random);

static mp_obj_t mt_bits(mp_obj_t state, mp_obj_t k_in) {
    uint32_t *mt = get_state(state);
    mp_int_t k = mp_obj_get_int(k_in);
    if (k < 0) mp_raise_ValueError(MP_ERROR_TEXT("number of bits must be non-negative"));
    if (k == 0) return MP_OBJ_NEW_SMALL_INT(0);
    if (k <= 32) return mp_obj_new_int_from_uint(next(mt) >> (32 - k));
    size_t words = ((size_t)k - 1) / 32 + 1;
    vstr_t out;
    vstr_init_len(&out, words * 4);
    mt = get_state(state);
    for (size_t i = 0; i < words; i++, k -= 32) {
        uint32_t r = next(mt);
        if (k < 32) r >>= 32 - k;
        memcpy(out.buf + 4 * i, &r, 4);
    }
    return mp_obj_int_from_bytes_impl(false, out.len, (const byte *)out.buf);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_bits_obj, mt_bits);

/* below(state, n): from 0 to n - 1, for n that fits in 32 bits */
static mp_obj_t mt_below(mp_obj_t state, mp_obj_t n_in) {
    uint32_t *mt = get_state(state);
    mp_int_t n = mp_obj_get_int(n_in);
    if (n <= 0) mp_raise_ValueError(NULL);
    int k = 32 - __builtin_clz(n);
    uint32_t r;
    do r = next(mt) >> (32 - k); while (r >= (uint32_t)n);
    return mp_obj_new_int_from_uint(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_below_obj, mt_below);

static const mp_rom_map_elem_t mt_table[] = {
    { MP_ROM_QSTR(MP_QSTR_seed), MP_ROM_PTR(&mt_seed_obj) },
    { MP_ROM_QSTR(MP_QSTR_random), MP_ROM_PTR(&mt_random_obj) },
    { MP_ROM_QSTR(MP_QSTR_bits), MP_ROM_PTR(&mt_bits_obj) },
    { MP_ROM_QSTR(MP_QSTR_below), MP_ROM_PTR(&mt_below_obj) },
};
static MP_DEFINE_CONST_DICT(mt_globals, mt_table);
const mp_obj_module_t mt_module = { { &mp_type_module }, (mp_obj_dict_t *)&mt_globals };
MP_REGISTER_MODULE(MP_QSTR__mt, mt_module);
