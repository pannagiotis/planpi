/* What Plan Π adds to MicroPython's built-in types to be closer to CPython.
 * The patched files of MicroPython include this. */
#pragma once
#include "py/obj.h"

extern const mp_obj_type_t mp_type_closure;

/* Characters. There are no Unicode tables: letters beyond ASCII are known for
 * Latin, Greek and Cyrillic; others count as letters without case. */
unichar planpi_lower(unichar c);
unichar planpi_upper(unichar c);
bool planpi_is_letter(unichar c);
bool planpi_is_space(unichar c);
unichar planpi_get_char(const byte **p, const byte *end);

mp_obj_t planpi_format_field(mp_obj_t arg, const char *path, const char *end);
bool planpi_format_custom(mp_obj_t arg, const char *spec, size_t len, mp_obj_t *result);
mp_float_t planpi_round(mp_float_t x, int digits);
mp_obj_t planpi_slice(mp_obj_t text, mp_obj_t slice);
mp_obj_t planpi_union(mp_obj_t a, mp_obj_t b);
mp_obj_t planpi_union_members(mp_obj_t o); /* a tuple, or MP_OBJ_NULL */
mp_obj_t planpi_decode(const byte *data, size_t len, const char *encoding, const char *errors);
mp_obj_t planpi_encode(const byte *data, size_t len, const char *encoding, const char *errors);
void planpi_number_attr(mp_obj_t self, qstr attr, mp_obj_t *dest);

MP_DECLARE_CONST_FUN_OBJ_KW(planpi_split_obj);
MP_DECLARE_CONST_FUN_OBJ_KW(planpi_rsplit_obj);
MP_DECLARE_CONST_FUN_OBJ_KW(planpi_encode_obj);
MP_DECLARE_CONST_FUN_OBJ_KW(planpi_decode_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_center_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_ljust_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_rjust_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_zfill_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_strip_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_lstrip_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_rstrip_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_removeprefix_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_removesuffix_obj);
MP_DECLARE_CONST_FUN_OBJ_KW(planpi_expandtabs_obj);
MP_DECLARE_CONST_FUN_OBJ_KW(planpi_translate_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_format_map_obj);
extern const mp_rom_obj_static_class_method_t planpi_maketrans_obj;
#define PLANPI_CASE(M) M(lower) M(upper) M(capitalize) M(title) M(swapcase) M(casefold)
#define PLANPI_IS(M) M(isspace) M(isalpha) M(isdigit) M(isdecimal) M(isnumeric) M(isalnum) M(isupper) M(islower) \
    M(istitle) M(isascii) M(isidentifier) M(isprintable)
#define PLANPI_DECLARE(name) MP_DECLARE_CONST_FUN_OBJ_1(planpi_##name##_obj);
PLANPI_CASE(PLANPI_DECLARE)
PLANPI_IS(PLANPI_DECLARE)

MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_array_pop_obj);
MP_DECLARE_CONST_FUN_OBJ_3(planpi_array_insert_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_array_remove_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_array_reverse_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_array_clear_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_tolist_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_tobytes_obj);
void planpi_array_delete(mp_obj_t self, mp_obj_t index);

MP_DECLARE_CONST_FUN_OBJ_1(planpi_bit_length_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_bit_count_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_number_self_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_conjugate_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_is_integer_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_as_integer_ratio_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_float_hex_obj);
extern const mp_obj_dict_t planpi_float_locals;

MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_format_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_vars_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_ascii_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR(planpi_tuple_of_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR(planpi_list_of_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR(planpi_set_of_obj);
mp_obj_t planpi_plain(mp_obj_t o);
mp_obj_t planpi_int_divide(mp_obj_t a, mp_obj_t b);
mp_obj_t planpi_native_method(const mp_obj_type_t *type, qstr name); /* MP_OBJ_NULL if there is none */
MP_DECLARE_CONST_FUN_OBJ_2(planpi_array_index_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_array_count_obj);
MP_DECLARE_CONST_FUN_OBJ_2(planpi_array_frombytes_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_array_byteswap_obj);
MP_DECLARE_CONST_FUN_OBJ_1(planpi_array_copy_obj);
mp_obj_t planpi_array_check(char typecode, mp_obj_t x);
mp_buffer_info_t planpi_array_source(mp_obj_t array, mp_obj_t value);
void planpi_array_assign_step(mp_obj_t array, mp_obj_t slice, mp_obj_t value);
MP_DECLARE_CONST_FUN_OBJ_3(planpi_match_seq_obj);
MP_DECLARE_CONST_FUN_OBJ_3(planpi_match_map_obj);
MP_DECLARE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_match_class_obj);
mp_obj_t planpi_call_iter(mp_obj_t function, mp_obj_t sentinel);

MP_NORETURN void planpi_raise_binary_op(mp_binary_op_t op, mp_obj_t lhs, mp_obj_t rhs);
