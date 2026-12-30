/*
 * This file is part of the MicroPython project, http://micropython.org/
 *
 * The MIT License (MIT)
 *
 * Copyright (c) 2013, 2014 Damien P. George
 * Copyright (c) 2014 Paul Sokolovsky
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 * THE SOFTWARE.
 */

#include <string.h>
#include <assert.h>
#include <stdint.h>

#include "py/runtime.h"
#include "compat.h" // Plan Π
#include "py/binary.h"
#include "py/objstr.h"
#include "py/objarray.h"

#if MICROPY_PY_ARRAY || MICROPY_PY_BUILTINS_BYTEARRAY || MICROPY_PY_BUILTINS_MEMORYVIEW

// About memoryview object: We want to reuse as much code as possible from
// array, and keep the memoryview object 4 words in size so it fits in 1 GC
// block.  Also, memoryview must keep a pointer to the base of the buffer so
// that the buffer is not GC'd if the original parent object is no longer
// around (we are assuming that all memoryview'able objects return a pointer
// which points to the start of a GC chunk).  Given the above constraints we
// do the following:
//  - typecode high bit is set if the buffer is read-write (else read-only)
//  - free is the offset in elements to the first item in the memoryview
//  - len is the length in elements
//  - items points to the start of the original buffer
// Note that we don't handle the case where the original buffer might change
// size due to a resize of the original parent object.

#if MICROPY_PY_BUILTINS_MEMORYVIEW
#define TYPECODE_MASK (0x7f)
#define memview_offset free
#define memview_offset_max ((1LL << MP_OBJ_ARRAY_FREE_SIZE_BITS) - 1)
#else
// make (& TYPECODE_MASK) a null operation if memorview not enabled
#define TYPECODE_MASK (~(size_t)0)
// memview_offset should not be accessed if memoryview is not enabled,
// so not defined to catch errors
#endif

static mp_obj_t array_iterator_new(mp_obj_t array_in, mp_obj_iter_buf_t *iter_buf);
static mp_obj_t array_append(mp_obj_t self_in, mp_obj_t arg);
static mp_obj_t array_extend(mp_obj_t self_in, mp_obj_t arg_in);
static mp_int_t array_get_buffer(mp_obj_t o_in, mp_buffer_info_t *bufinfo, mp_uint_t flags);

/******************************************************************************/
// array

#if MICROPY_PY_BUILTINS_BYTEARRAY || MICROPY_PY_ARRAY
static void array_print(const mp_print_t *print, mp_obj_t o_in, mp_print_kind_t kind) {
    (void)kind;
    mp_obj_array_t *o = MP_OBJ_TO_PTR(o_in);
    if (o->typecode == BYTEARRAY_TYPECODE) {
        // Plan Π: as CPython does it, which differs from bytes
        char quote = o->len && memchr(o->items, '\'', o->len) && !memchr(o->items, '"', o->len) ? '"' : '\'';
        mp_printf(print, "bytearray(b%c", quote);
        for (size_t i = 0; i < o->len; i++) {
            byte c = ((byte *)o->items)[i];
            if (c == '\'') {
                mp_print_str(print, "\\'");
            } else if (c == '\\' || c < 32 || c > 126) {
                mp_printf(print, c == '\\' ? "\\\\" : c == '\n' ? "\\n" : c == '\r' ? "\\r" : c == '\t' ? "\\t" : "\\x%02x", c);
            } else {
                mp_printf(print, "%c", c);
            }
        }
        mp_printf(print, "%c", quote);
    } else {
        mp_printf(print, "array('%c'", o->typecode);
        if (o->len > 0) {
            mp_print_str(print, ", [");
            for (size_t i = 0; i < o->len; i++) {
                if (i > 0) {
                    mp_print_str(print, ", ");
                }
                mp_obj_print_helper(print, mp_binary_get_val_array(o->typecode, o->items, i), PRINT_REPR);
            }
            mp_print_str(print, "]");
        }
    }
    mp_print_str(print, ")");
}
#endif

#if MICROPY_PY_BUILTINS_BYTEARRAY || MICROPY_PY_ARRAY
static mp_obj_array_t *array_new(char typecode, size_t n) {
    if (typecode != BYTEARRAY_TYPECODE && (typecode == 0 || !strchr("bBhHiIlLqQfd", typecode))) { // Plan Π
        mp_raise_ValueError(MP_ERROR_TEXT("bad typecode (must be b, B, u, w, h, H, i, I, l, L, q, Q, f or d)"));
    }
    int typecode_size = mp_binary_get_size('@', typecode, NULL);
    size_t bytes;
    if (__builtin_mul_overflow(n, (size_t)typecode_size, &bytes)) {
        m_malloc_fail((size_t)-1);
    }
    mp_obj_array_t *o = m_new_obj(mp_obj_array_t);
    #if MICROPY_PY_BUILTINS_BYTEARRAY && MICROPY_PY_ARRAY
    o->base.type = (typecode == BYTEARRAY_TYPECODE) ? &mp_type_bytearray : &mp_type_array;
    #elif MICROPY_PY_BUILTINS_BYTEARRAY
    o->base.type = &mp_type_bytearray;
    #else
    o->base.type = &mp_type_array;
    #endif
    o->typecode = typecode;
    o->free = 0;
    o->len = n;
    o->items = m_new(byte, typecode_size * o->len);
    return o;
}
#endif

#if MICROPY_PY_BUILTINS_BYTEARRAY || MICROPY_PY_ARRAY
// Plan Π: makes room for more items. The old block isn't freed or resized, because a memoryview
// may still use it.
static void array_reserve(mp_obj_array_t *o, size_t more) {
    if (o->free >= more) {
        return;
    }
    size_t size = mp_binary_get_size('@', o->typecode, NULL), spare = more + o->len / 8 + 8, bytes;
    if (__builtin_mul_overflow(o->len + spare, size, &bytes) || spare >> MP_OBJ_ARRAY_FREE_SIZE_BITS) {
        m_malloc_fail((size_t)-1);
    }
    byte *items = m_new(byte, bytes);
    memcpy(items, o->items, o->len * size);
    memset(items + o->len * size, 0, spare * size);
    o->items = items;
    o->free = spare;
}

static void array_extend_impl(mp_obj_array_t *array, mp_obj_t arg) {
    mp_obj_t iterable = mp_getiter(arg, NULL);
    mp_obj_t item;
    while ((item = mp_iternext(iterable)) != MP_OBJ_STOP_ITERATION) {
        array_append(MP_OBJ_FROM_PTR(array), item);
    }
}

static mp_obj_t array_construct(char typecode, mp_obj_t initializer) {
    // bytearrays can be raw-initialised from anything with the buffer protocol
    // other arrays can only be raw-initialised from bytes and bytearray objects
    mp_buffer_info_t bufinfo;
    if (((MICROPY_PY_BUILTINS_BYTEARRAY
          && typecode == BYTEARRAY_TYPECODE)
         || (MICROPY_PY_ARRAY
             && (mp_obj_is_type(initializer, &mp_type_bytes)
                 || (MICROPY_PY_BUILTINS_BYTEARRAY && mp_obj_is_type(initializer, &mp_type_bytearray)))))
        && mp_get_buffer(initializer, &bufinfo, MP_BUFFER_READ)) {
        // construct array from raw bytes
        // we round-down the len to make it a multiple of sz (CPython raises error)
        size_t sz = mp_binary_get_size('@', typecode, NULL);
        size_t len = bufinfo.len / sz;
        if (bufinfo.len % sz) { // Plan Π
            mp_raise_ValueError(MP_ERROR_TEXT("bytes length not a multiple of item size"));
        }
        mp_obj_array_t *o = array_new(typecode, len);
        memcpy(o->items, bufinfo.buf, len * sz);
        return MP_OBJ_FROM_PTR(o);
    }

    // Plan Π: __len__ is only a hint, which a program can get wrong
    if (typecode != BYTEARRAY_TYPECODE && mp_obj_is_str(initializer)) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("cannot use a str to initialize an array with typecode '%c'"), typecode);
    }
    mp_obj_array_t *array = array_new(typecode, 0);
    mp_obj_t len = mp_obj_len_maybe(initializer);
    if (len != MP_OBJ_NULL && (size_t)MP_OBJ_SMALL_INT_VALUE(len) < 1000000) {
        array_reserve(array, MP_OBJ_SMALL_INT_VALUE(len));
    }
    array_extend_impl(array, initializer);
    return MP_OBJ_FROM_PTR(array);
}
#endif

#if MICROPY_PY_ARRAY
static mp_obj_t array_make_new(const mp_obj_type_t *type_in, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void)type_in;
    mp_arg_check_num(n_args, n_kw, 1, 2, false);

    // get typecode
    const char *typecode = mp_obj_str_get_str(args[0]);
    if (*typecode == 0 || typecode[1] != 0) { // Plan Π
        mp_raise_TypeError(MP_ERROR_TEXT("array() argument 1 must be a unicode character"));
    }

    if (n_args == 1) {
        // 1 arg: make an empty array
        return MP_OBJ_FROM_PTR(array_new(*typecode, 0));
    } else {
        // 2 args: construct the array from the given object
        return array_construct(*typecode, args[1]);
    }
}
#endif

#if MICROPY_PY_BUILTINS_BYTEARRAY
static mp_obj_t bytearray_make_new(const mp_obj_type_t *type_in, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void)type_in;
    // Can take 2nd/3rd arg if constructs from str
    mp_arg_check_num(n_args, n_kw, 0, 3, false);

    if (n_args == 0) {
        // no args: construct an empty bytearray
        return MP_OBJ_FROM_PTR(array_new(BYTEARRAY_TYPECODE, 0));
    } else if (mp_obj_is_int(args[0])) {
        // 1 arg, an integer: construct a blank bytearray of that length
        mp_int_t len = mp_obj_get_int(args[0]);
        if (len < 0) { // Plan Π
            mp_raise_ValueError(MP_ERROR_TEXT("negative count"));
        }
        mp_obj_array_t *o = array_new(BYTEARRAY_TYPECODE, len);
        // If this config is set then the GC clears all memory, so we don't need to.
        #if !MICROPY_GC_CONSERVATIVE_CLEAR
        memset(o->items, 0, len);
        #endif
        return MP_OBJ_FROM_PTR(o);
    } else {
        // 1 arg: construct the bytearray from that
        if (mp_obj_is_str(args[0]) && n_args == 1) {
            #if MICROPY_ERROR_REPORTING <= MICROPY_ERROR_REPORTING_TERSE
            // Match bytes_make_new.
            mp_raise_TypeError(MP_ERROR_TEXT("wrong number of arguments"));
            #else
            mp_raise_TypeError(MP_ERROR_TEXT("string argument without an encoding"));
            #endif
        }
        return array_construct(BYTEARRAY_TYPECODE, args[0]);
    }
}
#endif

#if MICROPY_PY_BUILTINS_MEMORYVIEW

mp_obj_t mp_obj_new_memoryview(byte typecode, size_t nitems, void *items) {
    mp_obj_array_t *self = m_new_obj(mp_obj_array_t);
    mp_obj_memoryview_init(self, typecode, 0, nitems, items);
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t memoryview_make_new(const mp_obj_type_t *type_in, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void)type_in;

    // TODO possibly allow memoryview constructor to take start/stop so that one
    // can do memoryview(b, 4, 8) instead of memoryview(b)[4:8] (uses less RAM)

    mp_arg_check_num(n_args, n_kw, 1, 1, false);

    mp_buffer_info_t bufinfo;
    mp_get_buffer_raise(args[0], &bufinfo, MP_BUFFER_READ);

    mp_obj_array_t *self = MP_OBJ_TO_PTR(mp_obj_new_memoryview(bufinfo.typecode,
        bufinfo.len / mp_binary_get_size('@', bufinfo.typecode, NULL),
        bufinfo.buf));

    // If the input object is a memoryview then need to point the items of the
    // new memoryview to the start of the buffer so the GC can trace it.
    if (mp_obj_get_type(args[0]) == &mp_type_memoryview) {
        mp_obj_array_t *other = MP_OBJ_TO_PTR(args[0]);
        self->memview_offset = other->memview_offset;
        self->items = other->items;
    }

    // test if the object can be written to
    if (mp_get_buffer(args[0], &bufinfo, MP_BUFFER_RW)) {
        self->typecode |= MP_OBJ_ARRAY_TYPECODE_FLAG_RW; // indicate writable buffer
    }

    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t memoryview_cast(mp_obj_t self_in, mp_obj_t format) { // Plan Π
    mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);
    if (!mp_obj_is_type(self_in, &mp_type_memoryview)) {
        mp_raise_TypeError(NULL);
    }
    const char *code = mp_obj_str_get_str(format);
    if (*code == 0 || code[1] != 0 || !strchr("bBhHiIlLqQfd", *code)) {
        mp_raise_ValueError(MP_ERROR_TEXT("memoryview: destination format must be a native single character format"));
    }
    size_t from = mp_binary_get_size('@', self->typecode & TYPECODE_MASK, NULL), to = mp_binary_get_size('@', *code, NULL);
    size_t start = self->memview_offset * from, len = self->len * from;
    if (from != 1 && to != 1) {
        mp_raise_TypeError(MP_ERROR_TEXT("memoryview: cannot cast between two non-byte formats"));
    }
    if (len % to || start % to) {
        mp_raise_TypeError(MP_ERROR_TEXT("memoryview: length is not a multiple of itemsize"));
    }
    mp_obj_array_t *o = m_new_obj(mp_obj_array_t);
    mp_obj_memoryview_init(o, (byte)*code | (self->typecode & MP_OBJ_ARRAY_TYPECODE_FLAG_RW), start / to, len / to, self->items);
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_2(memoryview_cast_obj, memoryview_cast);

static void array_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) { // Plan Π
    mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);
    if (dest[0] == MP_OBJ_NULL && attr == MP_QSTR_itemsize) {
        dest[0] = MP_OBJ_NEW_SMALL_INT(mp_binary_get_size('@', self->typecode, NULL));
    } else if (dest[0] == MP_OBJ_NULL && attr == MP_QSTR_typecode) {
        char code = self->typecode;
        dest[0] = mp_obj_new_str(&code, 1);
    } else if (dest[0] == MP_OBJ_NULL) {
        dest[1] = MP_OBJ_SENTINEL;
    }
}

#if MICROPY_PY_BUILTINS_MEMORYVIEW_ITEMSIZE
static void memoryview_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    if (attr == MP_QSTR_itemsize) {
        mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);
        dest[0] = MP_OBJ_NEW_SMALL_INT(mp_binary_get_size('@', self->typecode & TYPECODE_MASK, NULL));
    } else if (attr == MP_QSTR_nbytes) { // Plan Π
        mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);
        dest[0] = MP_OBJ_NEW_SMALL_INT(self->len * mp_binary_get_size('@', self->typecode & TYPECODE_MASK, NULL));
    } else if (attr == MP_QSTR_readonly) {
        mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);
        dest[0] = mp_obj_new_bool(!(self->typecode & MP_OBJ_ARRAY_TYPECODE_FLAG_RW));
    } else if (attr == MP_QSTR_format) {
        char code = ((mp_obj_array_t *)MP_OBJ_TO_PTR(self_in))->typecode & TYPECODE_MASK;
        dest[0] = mp_obj_new_str(code == BYTEARRAY_TYPECODE ? "B" : &code, 1);
    } else if (attr == MP_QSTR_tolist || attr == MP_QSTR_tobytes || attr == MP_QSTR_cast) {
        dest[0] = attr == MP_QSTR_tolist ? MP_OBJ_FROM_PTR(&planpi_tolist_obj)
            : attr == MP_QSTR_cast ? MP_OBJ_FROM_PTR(&memoryview_cast_obj) : MP_OBJ_FROM_PTR(&planpi_tobytes_obj);
        dest[1] = self_in;
    }
    #if MICROPY_PY_BUILTINS_BYTES_HEX
    else {
        // Need to forward to locals dict.
        dest[1] = MP_OBJ_SENTINEL;
    }
    #endif
}
#endif

#endif

static mp_obj_t array_unary_op(mp_unary_op_t op, mp_obj_t o_in) {
    mp_obj_array_t *o = MP_OBJ_TO_PTR(o_in);
    switch (op) {
        case MP_UNARY_OP_BOOL:
            return mp_obj_new_bool(o->len != 0);
        case MP_UNARY_OP_LEN:
            return MP_OBJ_NEW_SMALL_INT(o->len);
        default:
            return MP_OBJ_NULL;      // op not supported
    }
}

static int typecode_for_comparison(int typecode, bool *is_unsigned) {
    if (typecode == BYTEARRAY_TYPECODE) {
        typecode = 'B';
    }
    if (typecode <= 'Z') {
        typecode += 32; // to lowercase
        *is_unsigned = true;
    }
    return typecode;
}

static mp_obj_t array_binary_op(mp_binary_op_t op, mp_obj_t lhs_in, mp_obj_t rhs_in) {
    mp_obj_array_t *lhs = MP_OBJ_TO_PTR(lhs_in);
    switch (op) {
        // Plan Π: as in CPython
        case MP_BINARY_OP_ADD:
        case MP_BINARY_OP_INPLACE_ADD: {
            if (lhs->base.type == &mp_type_memoryview) {
                return MP_OBJ_NULL;
            }
            mp_buffer_info_t b;
            bool is_array = lhs->base.type == &mp_type_array;
            if (is_array ? !mp_obj_is_type(rhs_in, &mp_type_array)
                : mp_obj_is_str(rhs_in) || !mp_get_buffer(rhs_in, &b, MP_BUFFER_READ)) {
                if (is_array) {
                    mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("can only append array (not \"%s\") to array"), mp_obj_get_type_str(rhs_in));
                }
                mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("can't concat %s to bytearray"), mp_obj_get_type_str(rhs_in));
            }
            if (op == MP_BINARY_OP_ADD) {
                mp_obj_array_t *res = array_new(lhs->typecode, lhs->len);
                memcpy(res->items, lhs->items, lhs->len * mp_binary_get_size('@', lhs->typecode, NULL));
                lhs_in = MP_OBJ_FROM_PTR(res);
            }
            array_extend(lhs_in, rhs_in);
            return lhs_in;
        }

        case MP_BINARY_OP_MULTIPLY:
        case MP_BINARY_OP_REVERSE_MULTIPLY:
        case MP_BINARY_OP_INPLACE_MULTIPLY: {
            mp_int_t n;
            size_t size = mp_binary_get_size('@', lhs->typecode & TYPECODE_MASK, NULL), len = lhs->len, total;
            if (lhs->base.type == &mp_type_memoryview || !mp_obj_get_int_maybe(rhs_in, &n)) {
                return MP_OBJ_NULL;
            }
            if (n < 0) {
                n = 0;
            }
            if (__builtin_mul_overflow(len, (size_t)n, &total)) {
                m_malloc_fail((size_t)-1);
            }
            mp_obj_array_t *res = lhs;
            if (op != MP_BINARY_OP_INPLACE_MULTIPLY) {
                res = array_new(lhs->typecode, total);
            } else if (total > len) {
                array_reserve(lhs, total - len);
                lhs->free -= total - len;
                lhs->len = total;
            } else {
                lhs->free += len - total;
                lhs->len = total;
            }
            byte *to = res->items, *from = lhs->items;
            if (len * size == 1) {
                memset(to, *from, total);
            } else if (len) {
                for (mp_int_t i = res == lhs ? 1 : 0; i < n; i++) {
                    memcpy(to + i * len * size, from, len * size);
                }
            }
            return MP_OBJ_FROM_PTR(res);
        }

        case MP_BINARY_OP_MODULO: {
            if (lhs->base.type != &mp_type_bytearray) {
                return MP_OBJ_NULL;
            }
            mp_buffer_info_t b;
            mp_get_buffer_raise(mp_binary_op(op, mp_obj_new_bytes(lhs->items, lhs->len), rhs_in), &b, MP_BUFFER_READ);
            return mp_obj_new_bytearray(b.len, b.buf);
        }

        case MP_BINARY_OP_CONTAINS: {
            mp_buffer_info_t lhs_bufinfo;
            mp_buffer_info_t rhs_bufinfo;
            if (lhs->base.type == &mp_type_bytearray) {
                if (!mp_obj_is_str(rhs_in) && mp_get_buffer(rhs_in, &rhs_bufinfo, MP_BUFFER_READ)) {
                    array_get_buffer(lhs_in, &lhs_bufinfo, MP_BUFFER_READ);
                    return mp_obj_new_bool(
                        find_subbytes(lhs_bufinfo.buf, lhs_bufinfo.len, rhs_bufinfo.buf, rhs_bufinfo.len, 1) != NULL);
                }
                mp_int_t byte_value = mp_obj_get_int(planpi_array_check(BYTEARRAY_TYPECODE, rhs_in));
                return mp_obj_new_bool(lhs->len && memchr(lhs->items, byte_value, lhs->len));
            }
            return MP_OBJ_NULL; // looks through the items
        }

        case MP_BINARY_OP_EQUAL:
        case MP_BINARY_OP_LESS:
        case MP_BINARY_OP_LESS_EQUAL:
        case MP_BINARY_OP_MORE:
        case MP_BINARY_OP_MORE_EQUAL: {
            mp_buffer_info_t lhs_bufinfo;
            mp_buffer_info_t rhs_bufinfo;
            array_get_buffer(lhs_in, &lhs_bufinfo, MP_BUFFER_READ);
            if (mp_obj_is_str(rhs_in) || !mp_get_buffer(rhs_in, &rhs_bufinfo, MP_BUFFER_READ)) {
                return op == MP_BINARY_OP_EQUAL ? mp_const_false : MP_OBJ_NULL;
            }
            bool is_unsigned = false;
            const int lhs_code = typecode_for_comparison(lhs_bufinfo.typecode, &is_unsigned);
            const int rhs_code = typecode_for_comparison(rhs_bufinfo.typecode, &is_unsigned);
            bool as_bytes = lhs->base.type == &mp_type_bytearray || mp_obj_is_type(rhs_in, &mp_type_bytearray);
            if (as_bytes || (lhs_code == rhs_code && lhs_code == 'b' && is_unsigned)) {
                return mp_obj_new_bool(mp_seq_cmp_bytes(op, lhs_bufinfo.buf, lhs_bufinfo.len, rhs_bufinfo.buf, rhs_bufinfo.len));
            }
            mp_obj_t list = MP_OBJ_FROM_PTR(&mp_type_list);
            return mp_binary_op(op, mp_call_function_1(list, lhs_in), mp_call_function_1(list, rhs_in));
        }

        default:
            return MP_OBJ_NULL; // op not supported
    }
}

#if MICROPY_PY_BUILTINS_BYTEARRAY || MICROPY_PY_ARRAY
static mp_obj_t array_append(mp_obj_t self_in, mp_obj_t arg) {
    // self is not a memoryview, so we don't need to use (& TYPECODE_MASK)
    assert((MICROPY_PY_BUILTINS_BYTEARRAY && mp_obj_is_type(self_in, &mp_type_bytearray))
        || (MICROPY_PY_ARRAY && mp_obj_is_type(self_in, &mp_type_array)));
    mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);

    arg = planpi_array_check(self->typecode, arg); // Plan Π: this can run code that changes the array
    array_reserve(self, 1);
    mp_binary_set_val_array(self->typecode, self->items, self->len, arg);
    // only update length/free if set succeeded
    self->len++;
    self->free--;
    return mp_const_none; // return None, as per CPython
}
MP_DEFINE_CONST_FUN_OBJ_2(mp_obj_array_append_obj, array_append);

static mp_obj_t array_extend(mp_obj_t self_in, mp_obj_t arg_in) {
    // self is not a memoryview, so we don't need to use (& TYPECODE_MASK)
    assert((MICROPY_PY_BUILTINS_BYTEARRAY && mp_obj_is_type(self_in, &mp_type_bytearray))
        || (MICROPY_PY_ARRAY && mp_obj_is_type(self_in, &mp_type_array)));
    mp_obj_array_t *self = MP_OBJ_TO_PTR(self_in);

    // Plan Π: an array takes only arrays of its own kind, or a series of numbers
    mp_buffer_info_t arg_bufinfo;
    if (self->base.type == &mp_type_array && mp_obj_is_type(arg_in, &mp_type_array)
        && ((mp_obj_array_t *)MP_OBJ_TO_PTR(arg_in))->typecode != self->typecode) {
        mp_raise_TypeError(MP_ERROR_TEXT("can only extend with array of same kind"));
    }
    if ((self->base.type == &mp_type_array && !mp_obj_is_type(arg_in, &mp_type_array))
        || mp_obj_is_str(arg_in) || !mp_get_buffer(arg_in, &arg_bufinfo, MP_BUFFER_READ)) {
        array_extend_impl(self, arg_in);
        return mp_const_none;
    }

    size_t sz = mp_binary_get_size('@', self->typecode, NULL);
    size_t len = arg_bufinfo.len / sz;
    array_reserve(self, len); // the old block stays valid
    self->free -= len;

    // extend
    mp_seq_copy((byte *)self->items + self->len * sz, arg_bufinfo.buf, len * sz, byte);
    self->len += len;

    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_2(mp_obj_array_extend_obj, array_extend);
#endif

static mp_obj_t array_subscr(mp_obj_t self_in, mp_obj_t index_in, mp_obj_t value) {
    if (value == MP_OBJ_NULL) {
        planpi_array_delete(self_in, index_in); // Plan Π
        return mp_const_none;
    } else {
        mp_obj_array_t *o = MP_OBJ_TO_PTR(self_in);
        #if MICROPY_PY_BUILTINS_SLICE
        if (mp_obj_is_type(index_in, &mp_type_slice)) {
            mp_bound_slice_t slice;
            if (!mp_seq_get_fast_slice_indexes(o->len, index_in, &slice)) {
                if (value == MP_OBJ_SENTINEL) { // Plan Π: read with a step
                    if (o->base.type == &mp_type_bytearray) {
                        return planpi_slice(self_in, index_in);
                    }
                    mp_obj_t index[2] = { MP_OBJ_FROM_PTR(o->base.type), mp_obj_subscr(mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_list), self_in), index_in, MP_OBJ_SENTINEL) };
                    if (o->base.type == &mp_type_array) {
                        char code[1] = { o->typecode };
                        return mp_call_function_2(index[0], mp_obj_new_str(code, 1), index[1]);
                    }
                    return mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_bytes), index[1]);
                }
                planpi_array_assign_step(self_in, index_in, value);
                return mp_const_none;
            }
            if (value != MP_OBJ_SENTINEL) {
                #if MICROPY_PY_ARRAY_SLICE_ASSIGN
                // Assign
                size_t item_sz = mp_binary_get_size('@', o->typecode & TYPECODE_MASK, NULL);
                mp_buffer_info_t src = planpi_array_source(self_in, value); // Plan Π
                size_t src_len = src.len / item_sz, src_offs = 0;
                uint8_t *src_items = src.buf;
                // Getting the value may have run code that changed the array.
                if (!mp_seq_get_fast_slice_indexes(o->len, index_in, &slice)) {
                    mp_raise_ValueError(NULL);
                }

                // TODO: check src/dst compat
                mp_int_t len_adj = src_len - (slice.stop - slice.start);
                uint8_t *dest_items = o->items;
                #if MICROPY_PY_BUILTINS_MEMORYVIEW
                if (o->base.type == &mp_type_memoryview) {
                    if (len_adj != 0) {
                        mp_raise_ValueError(MP_ERROR_TEXT("memoryview assignment: lvalue and rvalue have different structures"));
                    }
                    dest_items += o->memview_offset * item_sz;
                }
                #endif
                if (len_adj > 0) {
                    array_reserve(o, len_adj);
                    dest_items = o->items;
                    mp_seq_replace_slice_grow_inplace(dest_items, o->len,
                        slice.start, slice.stop, src_items + src_offs, src_len, len_adj, item_sz);
                } else {
                    mp_seq_replace_slice_no_grow(dest_items, o->len,
                        slice.start, slice.stop, src_items + src_offs, src_len, item_sz);
                    // Clear "freed" elements at the end of list
                    // TODO: This is actually only needed for typecode=='O'
                    mp_seq_clear(dest_items, o->len + len_adj, o->len, item_sz);
                    // TODO: alloc policy after shrinking
                }
                if (len_adj != 0) { // in a memoryview, "free" is the offset
                    o->free -= len_adj;
                    o->len += len_adj;
                }
                return mp_const_none;
                #else
                return MP_OBJ_NULL; // op not supported
                #endif
            }

            mp_obj_array_t *res;
            size_t sz = mp_binary_get_size('@', o->typecode & TYPECODE_MASK, NULL);
            assert(sz > 0);
            #if MICROPY_PY_BUILTINS_MEMORYVIEW
            if (o->base.type == &mp_type_memoryview) {
                if (slice.start > memview_offset_max) {
                    mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("memoryview offset too large"));
                }
                res = m_new_obj(mp_obj_array_t);
                *res = *o;
                res->memview_offset += slice.start;
                res->len = slice.stop - slice.start;
            } else
            #endif
            {
                res = array_new(o->typecode, slice.stop - slice.start);
                memcpy(res->items, (uint8_t *)o->items + slice.start * sz, (slice.stop - slice.start) * sz);
            }
            return MP_OBJ_FROM_PTR(res);
        } else
        #endif
        {
            if (value != MP_OBJ_SENTINEL) { // Plan Π: first, because it can run code that changes the array
                if (o->base.type == &mp_type_memoryview && !(o->typecode & MP_OBJ_ARRAY_TYPECODE_FLAG_RW)) {
                    mp_raise_TypeError(MP_ERROR_TEXT("cannot modify read-only memory"));
                }
                value = planpi_array_check(o->typecode & TYPECODE_MASK, value);
            }
            size_t index = mp_get_index(o->base.type, o->len, index_in, false);
            #if MICROPY_PY_BUILTINS_MEMORYVIEW
            if (o->base.type == &mp_type_memoryview) {
                index += o->memview_offset;
                if (value != MP_OBJ_SENTINEL && !(o->typecode & MP_OBJ_ARRAY_TYPECODE_FLAG_RW)) {
                    // store to read-only memoryview
                    return MP_OBJ_NULL;
                }
            }
            #endif
            if (value == MP_OBJ_SENTINEL) {
                // load
                return mp_binary_get_val_array(o->typecode & TYPECODE_MASK, o->items, index);
            } else {
                // store
                mp_binary_set_val_array(o->typecode & TYPECODE_MASK, o->items, index, value);
                return mp_const_none;
            }
        }
    }
}

static mp_int_t array_get_buffer(mp_obj_t o_in, mp_buffer_info_t *bufinfo, mp_uint_t flags) {
    mp_obj_array_t *o = MP_OBJ_TO_PTR(o_in);
    size_t sz = mp_binary_get_size('@', o->typecode & TYPECODE_MASK, NULL);
    bufinfo->buf = o->items;
    bufinfo->len = o->len * sz;
    bufinfo->typecode = o->typecode & TYPECODE_MASK;
    #if MICROPY_PY_BUILTINS_MEMORYVIEW
    if (o->base.type == &mp_type_memoryview) {
        if (!(o->typecode & MP_OBJ_ARRAY_TYPECODE_FLAG_RW) && (flags & MP_BUFFER_WRITE)) {
            // read-only memoryview
            return 1;
        }
        bufinfo->buf = (uint8_t *)bufinfo->buf + (size_t)o->memview_offset * sz;
    }
    #else
    (void)flags;
    #endif
    return 0;
}

#if MICROPY_PY_ARRAY
MP_DEFINE_CONST_OBJ_TYPE(
    mp_type_array,
    MP_QSTR_array,
    MP_TYPE_FLAG_ITER_IS_GETITER,
    make_new, array_make_new,
    print, array_print,
    iter, array_iterator_new,
    unary_op, array_unary_op,
    binary_op, array_binary_op,
    subscr, array_subscr,
    attr, array_attr,
    buffer, array_get_buffer,
    locals_dict, &mp_obj_array_locals_dict
    );
#endif

#if MICROPY_PY_BUILTINS_BYTEARRAY
MP_DEFINE_CONST_OBJ_TYPE(
    mp_type_bytearray,
    MP_QSTR_bytearray,
    MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE | MP_TYPE_FLAG_ITER_IS_GETITER | MP_TYPE_FLAG_SUBSCR_ALLOWS_STACK_SLICE,
    make_new, bytearray_make_new,
    print, array_print,
    iter, array_iterator_new,
    unary_op, array_unary_op,
    binary_op, array_binary_op,
    subscr, array_subscr,
    buffer, array_get_buffer,
    locals_dict, &mp_obj_bytearray_locals_dict
    );
#endif

#if MICROPY_PY_BUILTINS_MEMORYVIEW
#if MICROPY_PY_BUILTINS_MEMORYVIEW_ITEMSIZE
#define MEMORYVIEW_TYPE_ATTR attr, memoryview_attr,
#else
#define MEMORYVIEW_TYPE_ATTR
#endif

#if MICROPY_PY_BUILTINS_BYTES_HEX
#define MEMORYVIEW_TYPE_LOCALS_DICT locals_dict, &mp_obj_memoryview_locals_dict,
#else
#define MEMORYVIEW_TYPE_LOCALS_DICT
#endif

MP_DEFINE_CONST_OBJ_TYPE(
    mp_type_memoryview,
    MP_QSTR_memoryview,
    MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE | MP_TYPE_FLAG_ITER_IS_GETITER | MP_TYPE_FLAG_SUBSCR_ALLOWS_STACK_SLICE,
    make_new, memoryview_make_new,
    iter, array_iterator_new,
    unary_op, array_unary_op,
    binary_op, array_binary_op,
    MEMORYVIEW_TYPE_LOCALS_DICT
    MEMORYVIEW_TYPE_ATTR
    subscr, array_subscr,
    buffer, array_get_buffer
    );
#endif // MICROPY_PY_BUILTINS_MEMORYVIEW

/* unused
size_t mp_obj_array_len(mp_obj_t self_in) {
    return ((mp_obj_array_t *)self_in)->len;
}
*/

#if MICROPY_PY_BUILTINS_BYTEARRAY
mp_obj_t mp_obj_new_bytearray(size_t n, const void *items) {
    mp_obj_array_t *o = array_new(BYTEARRAY_TYPECODE, n);
    memcpy(o->items, items, n);
    return MP_OBJ_FROM_PTR(o);
}

// Create bytearray which references specified memory area
mp_obj_t mp_obj_new_bytearray_by_ref(size_t n, void *items) {
    mp_obj_array_t *o = mp_obj_malloc(mp_obj_array_t, &mp_type_bytearray);
    o->typecode = BYTEARRAY_TYPECODE;
    o->free = 0;
    o->len = n;
    o->items = items;
    return MP_OBJ_FROM_PTR(o);
}
#endif

/******************************************************************************/
// array iterator

typedef struct _mp_obj_array_it_t {
    mp_obj_base_t base;
    mp_obj_array_t *array;
    size_t offset;
    size_t cur;
} mp_obj_array_it_t;

static mp_obj_t array_it_iternext(mp_obj_t self_in) {
    mp_obj_array_it_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->cur < self->array->len) {
        return mp_binary_get_val_array(self->array->typecode & TYPECODE_MASK, self->array->items, self->offset + self->cur++);
    } else {
        return MP_OBJ_STOP_ITERATION;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    mp_type_array_it,
    MP_QSTR_iterator,
    MP_TYPE_FLAG_ITER_IS_ITERNEXT,
    iter, array_it_iternext
    );

static mp_obj_t array_iterator_new(mp_obj_t array_in, mp_obj_iter_buf_t *iter_buf) {
    assert(sizeof(mp_obj_array_t) <= sizeof(mp_obj_iter_buf_t));
    mp_obj_array_t *array = MP_OBJ_TO_PTR(array_in);
    mp_obj_array_it_t *o = (mp_obj_array_it_t *)iter_buf;
    o->base.type = &mp_type_array_it;
    o->array = array;
    o->offset = 0;
    o->cur = 0;
    #if MICROPY_PY_BUILTINS_MEMORYVIEW
    if (array->base.type == &mp_type_memoryview) {
        o->offset = array->memview_offset;
    }
    #endif
    return MP_OBJ_FROM_PTR(o);
}

#endif // MICROPY_PY_ARRAY || MICROPY_PY_BUILTINS_BYTEARRAY || MICROPY_PY_BUILTINS_MEMORYVIEW
