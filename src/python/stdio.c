/* sys.stdin (line by line, with echo), sys.stdout and sys.stderr. */
#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "port.h"

struct stdio { mp_obj_base_t base; int fd; };

static void stdio_print(const mp_print_t *print, mp_obj_t self, mp_print_kind_t kind) {
    static const char *const names[] = { "stdin", "stdout", "stderr" };
    (void)kind;
    mp_printf(print, "<io.TextIOWrapper name='<%s>'>", names[((struct stdio *)MP_OBJ_TO_PTR(self))->fd]);
}

static mp_uint_t stdio_read(mp_obj_t self, void *buf, mp_uint_t size, int *errcode) {
    struct program *p = program;
    if (((struct stdio *)MP_OBJ_TO_PTR(self))->fd) { *errcode = MP_EPERM; return MP_STREAM_ERROR; }
    if (p->in) {
        mp_uint_t done = 0;                     /* less than asked for would mean the end */
        while (done < size) {
            int n = stream_read(p->in, (char *)buf + done, size - done);
            if (n < 0) mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
            else if (!n) break;
            else done += n;
        }
        return done;
    }
    if (p->line_pos == p->line_len) {
        vstr_t line;
        vstr_init(&line, 64);
        p->line_pos = p->line_len = 0;
        int end = planpi_input_line(&line, "");
        if (end == 3) mp_raise_type(&mp_type_KeyboardInterrupt);
        if (end) return 0;                      /* end of file */
        memcpy(p->line, line.buf, line.len);
        p->line[line.len] = '\n';
        p->line_len = line.len + 1;
        vstr_clear(&line);
    }
    if (size > (mp_uint_t)(p->line_len - p->line_pos)) size = p->line_len - p->line_pos;
    memcpy(buf, p->line + p->line_pos, size);
    p->line_pos += size;
    return size;
}

/* read1(size): what there is, at most size bytes; waits only if there is nothing */
static mp_obj_t stdio_read1(size_t n_args, const mp_obj_t *args) {
    mp_int_t size = n_args > 1 ? mp_obj_get_int(args[1]) : 4096;
    struct stdio *self = MP_OBJ_TO_PTR(args[0]);
    int error;
    if (self->fd || size < 0) mp_raise_OSError(MP_EINVAL);
    if (size > 4096) size = 4096;
    vstr_t v;
    vstr_init(&v, size + 1);
    if (program->in) {
        int n;
        while ((n = stream_read(program->in, v.buf, size)) < 0) mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
        v.len = n;
    } else {
        v.len = stdio_read(args[0], v.buf, size, &error);
    }
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(stdio_read1_obj, 1, 2, stdio_read1);

static mp_uint_t stdio_write(mp_obj_t self, const void *buf, mp_uint_t size, int *errcode) {
    if (!((struct stdio *)MP_OBJ_TO_PTR(self))->fd) { *errcode = MP_EPERM; return MP_STREAM_ERROR; }
    if (((struct stdio *)MP_OBJ_TO_PTR(self))->fd == 1 && program->out) {
        enum stream_result r = stream_write(program->out, buf, size);
        if (r) planpi_raise_stream(r);
        return size;
    }
    planpi_say(buf, size);
    return size;
}

static mp_uint_t stdio_ioctl(mp_obj_t self, mp_uint_t request, uintptr_t arg, int *errcode) {
    struct program *p = program;
    if (request == MP_STREAM_FLUSH || request == MP_STREAM_CLOSE) return 0;
    if (request == MP_STREAM_POLL) {
        bool in = p->in ? stream_ready(p->in) : p->line_pos < p->line_len || (has_keyboard() && key_ready());
        if (((struct stdio *)MP_OBJ_TO_PTR(self))->fd) return arg & MP_STREAM_POLL_WR;
        return in ? arg & MP_STREAM_POLL_RD : 0;
    }
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

static mp_obj_t stdio_isatty(mp_obj_t self) {
    int fd = ((struct stdio *)MP_OBJ_TO_PTR(self))->fd;
    return mp_obj_new_bool(fd == 0 ? !program->in : fd == 2 || !program->out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(stdio_isatty_obj, stdio_isatty);

static mp_obj_t stdio_fileno(mp_obj_t self) { return MP_OBJ_NEW_SMALL_INT(((struct stdio *)MP_OBJ_TO_PTR(self))->fd); }
static MP_DEFINE_CONST_FUN_OBJ_1(stdio_fileno_obj, stdio_fileno);

static const mp_rom_map_elem_t stdio_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&mp_stream_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_read1), MP_ROM_PTR(&stdio_read1_obj) },
    { MP_ROM_QSTR(MP_QSTR_readline), MP_ROM_PTR(&mp_stream_unbuffered_readline_obj) },
    { MP_ROM_QSTR(MP_QSTR_readlines), MP_ROM_PTR(&mp_stream_unbuffered_readlines_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&mp_stream_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&mp_stream_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_fileno), MP_ROM_PTR(&stdio_fileno_obj) },
    { MP_ROM_QSTR(MP_QSTR_isatty), MP_ROM_PTR(&stdio_isatty_obj) },
};
static MP_DEFINE_CONST_DICT(stdio_locals, stdio_locals_table);
static const mp_stream_p_t stdio_stream = { .read = stdio_read, .write = stdio_write, .ioctl = stdio_ioctl, .is_text = true };

static const mp_stream_p_t buffer_stream = { .read = stdio_read, .write = stdio_write, .ioctl = stdio_ioctl };

static void stdio_attr(mp_obj_t self, qstr attr, mp_obj_t *dest);
static MP_DEFINE_CONST_OBJ_TYPE(stdio_type, MP_QSTR_TextIOWrapper, MP_TYPE_FLAG_ITER_IS_STREAM,
    print, stdio_print, attr, stdio_attr, protocol, &stdio_stream, locals_dict, &stdio_locals);
static MP_DEFINE_CONST_OBJ_TYPE(buffer_type, MP_QSTR_BufferedIO, MP_TYPE_FLAG_ITER_IS_STREAM,
    protocol, &buffer_stream, locals_dict, &stdio_locals);

/* sys.stdout.buffer and so on, for bytes */
static void stdio_attr(mp_obj_t self, qstr attr, mp_obj_t *dest) {
    static const struct stdio buffers[] = { { { &buffer_type }, 0 }, { { &buffer_type }, 1 }, { { &buffer_type }, 2 } };
    if (dest[0] != MP_OBJ_NULL) return;
    if (attr == MP_QSTR_buffer) dest[0] = MP_OBJ_FROM_PTR(&buffers[((struct stdio *)MP_OBJ_TO_PTR(self))->fd]);
    else dest[1] = MP_OBJ_SENTINEL;             /* a method */
}

const struct stdio mp_sys_stdin_obj = { { &stdio_type }, 0 };
const struct stdio mp_sys_stdout_obj = { { &stdio_type }, 1 };
const struct stdio mp_sys_stderr_obj = { { &stdio_type }, 2 };
