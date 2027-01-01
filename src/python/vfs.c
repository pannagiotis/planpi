/* Connects Python's files and folders to the kernel's file system. */
#include <string.h>

#include "py/builtin.h"
#include "py/mperrno.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "py/unicode.h"
#include "extmod/vfs.h"
#include "port.h"

static MP_NORETURN void raise_path_error(int code, mp_obj_t path) {
    mp_obj_t e = mp_obj_new_exception_arg1(planpi_oserror_type(code), MP_OBJ_NEW_SMALL_INT(code));
    if (path != MP_OBJ_NULL) mp_store_attr(e, MP_QSTR_filename, path);
    nlr_raise(e);
}
static MP_NORETURN void raise_os_error(int code) { raise_path_error(code, MP_OBJ_NULL); }

/* Resolves a path against the program's current folder, into out. */
static bool resolve(const char *path, char out[PATH_CAP]) { return path_join(program->cwd, path, out); }

static void path_arg(mp_obj_t path_in, char out[PATH_CAP]) {
    size_t len;
    const char *path = mp_obj_str_get_data(path_in, &len);
    if (memchr(path, 0, len)) mp_raise_ValueError(MP_ERROR_TEXT("embedded null byte"));
    if (!len) raise_path_error(MP_ENOENT, path_in);
    if (!resolve(path, out)) raise_path_error(MP_EINVAL, path_in);
}

static void check(const char *path, int what, mp_obj_t path_in) {
    if (!planpi_may(path, what)) raise_path_error(MP_EACCES, path_in);
}

static mp_obj_t text(const char *s) { return mp_obj_new_str(s, strlen(s)); }

/* There is no such file; or its computer can't be reached. */
static int missing(const char *path) { int e = far_error(path); return e ? e : MP_ENOENT; }

/* Something there couldn't be changed. */
static int why_not(const char *path) { int e = far_error(path); return e ? e : !memcmp(path, "/proc/", 6) ? MP_EACCES : MP_ENOSPC; }

/* The kernel only says that something failed; work out why for the exception. */
static MP_NORETURN void fail_create(const char *path, mp_obj_t path_in) {
    char parent[PATH_CAP];
    int far = far_error(path), there;           /* before anything else is asked there */
    if (far) raise_path_error(far, path_in);
    there = fs_stat(path);
    if (there != FS_NONE) raise_path_error(there == FS_DIR ? MP_EISDIR : why_not(path), path_in);
    path_join(path, "..", parent);
    there = fs_stat(parent);
    raise_path_error(there == FS_DIR ? why_not(path) : there == FS_NONE ? missing(parent) : MP_ENOTDIR, path_in);
    __builtin_unreachable();
}

/* ---- open files ---- */
#define AT_ONCE (256u << 10)                    /* while the kernel copies, other programs wait */
struct file {
    mp_obj_base_t base;
    char *path;                                 /* NULL when closed */
    uint32_t pos;
    bool readable, writable, append;
    bool anew;                                  /* the disk keeps the old contents until it is closed */
    uint16_t buf_pos, buf_len;                  /* read ahead; pos is after the buffer */
    char buf[512];
};

static const mp_obj_type_t type_textio, type_fileio;

static void check_open(const struct file *f) {
    if (!f->path) mp_raise_ValueError(MP_ERROR_TEXT("I/O operation on closed file"));
}

/* Fills buf completely unless the file ends: MicroPython takes less as the end. */
static mp_uint_t file_read(mp_obj_t self, void *buf, mp_uint_t size, int *errcode) {
    struct file *f = MP_OBJ_TO_PTR(self);
    check_open(f);
    if (!f->readable) { *errcode = MP_EBADF; return MP_STREAM_ERROR; }
    mp_uint_t done = 0;
    while (done < size) {
        mp_uint_t left = size - done, ready = f->buf_len - f->buf_pos;
        if (ready) {
            if (ready > left) ready = left;
            memcpy((char *)buf + done, f->buf + f->buf_pos, ready);
            f->buf_pos += ready;
            done += ready;
            continue;
        }
        bool direct = left >= sizeof f->buf;
        int n = fs_read_at(f->path, f->pos, direct ? (char *)buf + done : f->buf, !direct ? sizeof f->buf : left < AT_ONCE ? left : AT_ONCE);
        if (n < 0) { *errcode = n == FS_DAMAGED ? MP_EIO : missing(f->path); return MP_STREAM_ERROR; }
        if (!n) break;
        f->pos += n;
        if (direct) done += n;
        else f->buf_pos = 0, f->buf_len = n;
    }
    return done;
}

static void drop_buffer(struct file *f) {
    f->pos -= f->buf_len - f->buf_pos;
    f->buf_pos = f->buf_len = 0;
}

static mp_uint_t file_write(mp_obj_t self, const void *buf, mp_uint_t size, int *errcode) {
    struct file *f = MP_OBJ_TO_PTR(self);
    check_open(f);
    if (!f->writable) { *errcode = MP_EBADF; return MP_STREAM_ERROR; }
    drop_buffer(f);
    int length = fs_stat(f->path);
    if (length < 0) { *errcode = missing(f->path); return MP_STREAM_ERROR; }
    if (f->append && far_is(f->path)) {         /* that computer knows best where the end is */
        if (!fs_write(f->path, buf, size, true)) { *errcode = why_not(f->path); return MP_STREAM_ERROR; }
        f->pos = length + size;
        return size;
    }
    if (f->append) f->pos = length;
    /* Straight to the file system, so nothing is lost without close(). */
    mp_uint_t done = 0;
    do {
        mp_uint_t some = size - done < AT_ONCE ? size - done : AT_ONCE;
        if (!fs_write_at(f->path, f->pos, (const char *)buf + done, some)) { *errcode = why_not(f->path); return MP_STREAM_ERROR; }
        f->pos += some;
        done += some;
    } while (done < size);
    return size;
}

static mp_uint_t file_ioctl(mp_obj_t self, mp_uint_t request, uintptr_t arg, int *errcode) {
    struct file *f = MP_OBJ_TO_PTR(self);
    if (request == MP_STREAM_CLOSE) {
        if (f->path && f->anew) fs_finish(f->path);
        f->path = NULL;
        return 0;
    }
    check_open(f);
    switch (request) {
    case MP_STREAM_FLUSH: return 0;
    case MP_STREAM_SEEK: {
        struct mp_stream_seek_t *s = (struct mp_stream_seek_t *)arg;
        drop_buffer(f);
        int length = fs_stat(f->path);
        int64_t to = s->offset;
        if (s->whence == MP_SEEK_CUR) to += f->pos;
        if (s->whence == MP_SEEK_END) to += length > 0 ? length : 0;
        if (to < 0 || to > FS_LONGEST) { *errcode = MP_EINVAL; return MP_STREAM_ERROR; }
        f->pos = s->offset = to;
        return 0;
    }
    case MP_STREAM_POLL: return arg;
    }
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

static mp_obj_t open_file(const char *path, mp_obj_t path_in, const char *mode) {
    bool r = false, w = false, a = false, x = false, plus = false, binary = false;
    for (const char *m = mode; *m; m++) {
        switch (*m) {
        case 'r': r = true; break;
        case 'w': w = true; break;
        case 'a': a = true; break;
        case 'x': x = true; break;
        case '+': plus = true; break;
        case 'b': binary = true; break;
        case 't': break;
        default: mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("invalid mode: '%s'"), mode);
        }
    }
    if (r + w + a + x != 1) mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("invalid mode: '%s'"), mode);
    int size = fs_stat(path);
    if (size == FS_NONE && !r) check(path, ADD, path_in);
    else if (x) check(path, LOOK, path_in);
    else check(path, (r || plus ? READ : 0) | (!r || plus ? WRITE : 0), path_in);
    if (size == FS_DIR) raise_path_error(MP_EISDIR, path_in);
    if (x && size != FS_NONE) raise_path_error(MP_EEXIST, path_in);
    if (r && size == FS_NONE) raise_path_error(missing(path), path_in);

    struct file *f = m_new0(struct file, 1);
    f->base.type = binary ? &type_fileio : &type_textio;
    f->path = m_new(char, strlen(path) + 1);
    strcpy(f->path, path);
    f->readable = r || plus;
    f->writable = !r || plus;
    f->append = a;
    f->anew = w && size > 0;
    if (!r) {
        /* A new file must still be new. */
        int made = size == FS_NONE && (x || program->limits) ? fs_create(path) : fs_write(path, "", 0, a) ? 1 : -1;
        if (!made) raise_path_error(MP_EEXIST, path_in);
        if (made < 0) fail_create(path, path_in);
    }
    return MP_OBJ_FROM_PTR(f);
}

static void file_print(const mp_print_t *print, mp_obj_t self, mp_print_kind_t kind) {
    struct file *f = MP_OBJ_TO_PTR(self);
    (void)kind;
    mp_printf(print, "<io.%s name='%s'>", mp_obj_get_type_str(self), f->path ? f->path : "(closed)");
}

static void file_attr(mp_obj_t self, qstr attr, mp_obj_t *dest) {
    struct file *f = MP_OBJ_TO_PTR(self);
    if (dest[0] != MP_OBJ_NULL) return;
    if (attr == MP_QSTR_closed) dest[0] = mp_obj_new_bool(!f->path);
    else if (attr == MP_QSTR_name && f->path) dest[0] = text(f->path);
    else dest[1] = MP_OBJ_SENTINEL;             /* look among the methods */
}

/* write() to a text file counts characters, not bytes. */
static mp_obj_t file_write_text(mp_obj_t self, mp_obj_t data) {
    if (!mp_obj_is_str(data)) mp_raise_TypeError(MP_ERROR_TEXT("write() argument must be str"));
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    mp_stream_write(self, b.buf, b.len, MP_STREAM_RW_WRITE);
    return MP_OBJ_NEW_SMALL_INT(utf8_charlen(b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_2(file_write_text_obj, file_write_text);

static mp_obj_t file_writelines(mp_obj_t self, mp_obj_t lines) {
    mp_obj_t iter = mp_getiter(lines, NULL), line;
    while ((line = mp_iternext(iter)) != MP_OBJ_STOP_ITERATION) {
        mp_buffer_info_t b;
        mp_get_buffer_raise(line, &b, MP_BUFFER_READ);
        mp_stream_write(self, b.buf, b.len, MP_STREAM_RW_WRITE);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(file_writelines_obj, file_writelines);

static mp_obj_t file_truncate(size_t n, const mp_obj_t *args) {
    struct file *f = MP_OBJ_TO_PTR(args[0]);
    check_open(f);
    if (!f->writable) raise_os_error(MP_EBADF);
    drop_buffer(f);
    mp_int_t want = n > 1 ? mp_obj_get_int(args[1]) : (mp_int_t)f->pos;
    int size = fs_stat(f->path);
    if (size < 0 || want < 0) raise_os_error(size < 0 ? missing(f->path) : MP_EINVAL);
    if (want > (mp_int_t)FS_LONGEST) raise_os_error(MP_EINVAL);
    if (!(far_is(f->path) ? far_resize(f->path, want) : fs_resize(f->path, want))) raise_os_error(why_not(f->path));
    return mp_obj_new_int(want);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(file_truncate_obj, 1, 2, file_truncate);

#define FILE_METHODS \
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&mp_stream_read_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&mp_stream_readinto_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_readline), MP_ROM_PTR(&mp_stream_unbuffered_readline_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_readlines), MP_ROM_PTR(&mp_stream_unbuffered_readlines_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_writelines), MP_ROM_PTR(&file_writelines_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_seek), MP_ROM_PTR(&mp_stream_seek_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_tell), MP_ROM_PTR(&mp_stream_tell_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_truncate), MP_ROM_PTR(&file_truncate_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&mp_stream_flush_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mp_stream_close_obj) }, \
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&mp_identity_obj) }, \
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&mp_stream___exit___obj) },

static const mp_rom_map_elem_t textio_locals_table[] = {
    FILE_METHODS
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&file_write_text_obj) },
};
static MP_DEFINE_CONST_DICT(textio_locals, textio_locals_table);
static const mp_rom_map_elem_t fileio_locals_table[] = {
    FILE_METHODS
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&mp_stream_write_obj) },
};
static MP_DEFINE_CONST_DICT(fileio_locals, fileio_locals_table);

static const mp_stream_p_t textio_stream = { .read = file_read, .write = file_write, .ioctl = file_ioctl, .is_text = true };
static const mp_stream_p_t fileio_stream = { .read = file_read, .write = file_write, .ioctl = file_ioctl };

static MP_DEFINE_CONST_OBJ_TYPE(type_textio, MP_QSTR_TextIOWrapper, MP_TYPE_FLAG_ITER_IS_STREAM,
    print, file_print, attr, file_attr, protocol, &textio_stream, locals_dict, &textio_locals);
static MP_DEFINE_CONST_OBJ_TYPE(type_fileio, MP_QSTR_FileIO, MP_TYPE_FLAG_ITER_IS_STREAM,
    print, file_print, attr, file_attr, protocol, &fileio_stream, locals_dict, &fileio_locals);

/* ---- folders ---- */
static mp_obj_t vfs_mount(mp_obj_t self, mp_obj_t readonly, mp_obj_t mkfs) {
    (void)self; (void)readonly; (void)mkfs;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(vfs_mount_obj, vfs_mount);

static mp_obj_t vfs_open(mp_obj_t self, mp_obj_t path_in, mp_obj_t mode) {
    char path[PATH_CAP];
    (void)self;
    path_arg(path_in, path);
    return open_file(path, path_in, mp_obj_str_get_str(mode));
}
static MP_DEFINE_CONST_FUN_OBJ_3(vfs_open_obj, vfs_open);

static mp_obj_t vfs_chdir(mp_obj_t self, mp_obj_t path_in) {
    char path[PATH_CAP];
    (void)self;
    path_arg(path_in, path);
    check(path, LIST, path_in);
    int there = fs_stat(path);
    if (there != FS_DIR) raise_path_error(there == FS_NONE ? missing(path) : MP_ENOTDIR, path_in);
    strlcpy(program->cwd, path, PATH_CAP);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_chdir_obj, vfs_chdir);

static mp_obj_t vfs_getcwd(mp_obj_t self) { (void)self; return text(program->cwd); }
static MP_DEFINE_CONST_FUN_OBJ_1(vfs_getcwd_obj, vfs_getcwd);

static mp_obj_t vfs_ilistdir(mp_obj_t self, mp_obj_t path_in) {
    char path[PATH_CAP], full[PATH_CAP];
    size_t len;
    (void)self;
    if (mp_obj_str_get_data(path_in, &len), len) path_arg(path_in, path); /* "" is the current folder */
    else strlcpy(path, program->cwd, PATH_CAP);
    check(path, LIST, path_in);
    int there = fs_stat(path);
    if (there != FS_DIR) raise_path_error(there == FS_NONE ? missing(path) : MP_ENOTDIR, path_in);
    mp_obj_t result = mp_obj_new_list(0, NULL);

    /* Move the names to Python's memory before anything can go wrong. */
    preempt_disable();
    char *names = fs_list(path);
    len = names ? strlen(names) : 0;
    preempt_enable();
    if (!names) raise_path_error(missing(path) == MP_ENOENT ? MP_ENOMEM : missing(path), path_in);
    char *copy = m_new_maybe(char, len + 1);
    if (copy) memcpy(copy, names, len + 1);
    kfree(names);
    if (!copy) m_malloc_fail(len + 1);

    for (char *s = copy; *s;) {
        char *end = strchr(s, '\n');
        *end = 0;
        int size = path_join(path, s, full) ? fs_stat(full) : FS_NONE;
        mp_obj_t item[4] = {
            text(s), MP_OBJ_NEW_SMALL_INT(size == FS_DIR ? MP_S_IFDIR : MP_S_IFREG),
            MP_OBJ_NEW_SMALL_INT(0), mp_obj_new_int(size < 0 ? 0 : size) };
        mp_obj_list_append(result, mp_obj_new_tuple(4, item));
        s = end + 1;
    }
    m_del(char, copy, len + 1);
    return mp_getiter(result, NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_ilistdir_obj, vfs_ilistdir);

static mp_obj_t vfs_mkdir(mp_obj_t self, mp_obj_t path_in) {
    char path[PATH_CAP];
    (void)self;
    path_arg(path_in, path);
    bool own = limits_makes_owned(program->limits, path);
    bool there = fs_stat(path) != FS_NONE;
    check(path, there || own ? LOOK : ADD, path_in);
    if (there) raise_path_error(MP_EEXIST, path_in);
    if (!(own ? fs_mkdir_owned(path, task_pid()) : fs_mkdir(path))) fail_create(path, path_in);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_mkdir_obj, vfs_mkdir);

static mp_obj_t vfs_remove(mp_obj_t self, mp_obj_t path_in) {
    char path[PATH_CAP];
    (void)self;
    path_arg(path_in, path);
    check(path, REMOVE, path_in);
    int there = fs_stat(path);
    if (there < 0) raise_path_error(there == FS_NONE ? missing(path) : MP_EISDIR, path_in);
    if (!fs_remove(path) && far_error(path)) raise_path_error(far_error(path), path_in);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_remove_obj, vfs_remove);

static mp_obj_t vfs_rmdir(mp_obj_t self, mp_obj_t path_in) {
    char path[PATH_CAP];
    (void)self;
    path_arg(path_in, path);
    check(path, REMOVE, path_in);
    int there = fs_stat(path);
    if (there != FS_DIR) raise_path_error(there == FS_NONE ? missing(path) : MP_ENOTDIR, path_in);
    if (!fs_remove_empty(path)) raise_path_error(far_error(path) ? far_error(path) : path[1] ? 39 /* ENOTEMPTY */ : MP_EPERM, path_in);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_rmdir_obj, vfs_rmdir);

static mp_obj_t vfs_rename(mp_obj_t self, mp_obj_t from_in, mp_obj_t to_in) {
    char from[PATH_CAP], to[PATH_CAP];
    (void)self;
    path_arg(from_in, from);
    path_arg(to_in, to);
    check(from, REMOVE, from_in);
    check(to, fs_stat(to) == FS_NONE ? ADD : WRITE | REMOVE, to_in);
    if (fs_stat(from) == FS_NONE) raise_path_error(missing(from), from_in);
    if (far_is(from) != far_is(to)) raise_path_error(FAR_ELSEWHERE, from_in);
    if (!fs_rename(from, to)) raise_path_error(far_error(from) ? far_error(from) : fs_stat(to) == FS_NONE ? MP_EINVAL : MP_EEXIST, from_in);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(vfs_rename_obj, vfs_rename);

static mp_obj_t vfs_stat(mp_obj_t self, mp_obj_t path_in) {
    char path[PATH_CAP];
    (void)self;
    path_arg(path_in, path);
    check(path, LOOK, path_in);
    int size = fs_stat(path);
    if (size == FS_NONE) raise_path_error(missing(path), path_in);
    mp_obj_t t[10], time = mp_obj_new_int_from_uint(fs_mtime(path));
    for (int i = 0; i < 7; i++) t[i] = MP_OBJ_NEW_SMALL_INT(0);
    t[0] = MP_OBJ_NEW_SMALL_INT(size == FS_DIR ? MP_S_IFDIR : MP_S_IFREG);
    t[6] = mp_obj_new_int(size < 0 ? 0 : size);
    t[7] = t[8] = t[9] = time;
    return mp_obj_new_tuple(10, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_stat_obj, vfs_stat);

static mp_obj_t vfs_statvfs(mp_obj_t self, mp_obj_t path_in) {
    (void)self; (void)path_in;
    uint32_t total, free = fs_space(&total);
    mp_obj_t t[10];
    for (int i = 0; i < 10; i++) t[i] = MP_OBJ_NEW_SMALL_INT(0);
    t[0] = t[1] = MP_OBJ_NEW_SMALL_INT(1024);
    t[2] = mp_obj_new_int(total);
    t[3] = t[4] = mp_obj_new_int(free);
    t[9] = MP_OBJ_NEW_SMALL_INT(NAME_CAP - 1);
    return mp_obj_new_tuple(10, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(vfs_statvfs_obj, vfs_statvfs);

static mp_import_stat_t vfs_import_stat(void *self, const char *path_in) {
    char path[PATH_CAP];
    (void)self;
    if (!resolve(path_in, path) || !planpi_may(path, READ)) return MP_IMPORT_STAT_NO_EXIST;
    int size = fs_stat(path);
    return size == FS_NONE ? MP_IMPORT_STAT_NO_EXIST : size == FS_DIR ? MP_IMPORT_STAT_DIR : MP_IMPORT_STAT_FILE;
}

static const mp_rom_map_elem_t vfs_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_mount), MP_ROM_PTR(&vfs_mount_obj) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&vfs_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_chdir), MP_ROM_PTR(&vfs_chdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_getcwd), MP_ROM_PTR(&vfs_getcwd_obj) },
    { MP_ROM_QSTR(MP_QSTR_ilistdir), MP_ROM_PTR(&vfs_ilistdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_mkdir), MP_ROM_PTR(&vfs_mkdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_remove), MP_ROM_PTR(&vfs_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_rmdir), MP_ROM_PTR(&vfs_rmdir_obj) },
    { MP_ROM_QSTR(MP_QSTR_rename), MP_ROM_PTR(&vfs_rename_obj) },
    { MP_ROM_QSTR(MP_QSTR_stat), MP_ROM_PTR(&vfs_stat_obj) },
    { MP_ROM_QSTR(MP_QSTR_statvfs), MP_ROM_PTR(&vfs_statvfs_obj) },
};
static MP_DEFINE_CONST_DICT(vfs_locals, vfs_locals_table);
static const mp_vfs_proto_t vfs_proto = { .import_stat = vfs_import_stat };

MP_DEFINE_CONST_OBJ_TYPE(planpi_vfs_type, MP_QSTR_VfsPlanpi, MP_TYPE_FLAG_NONE,
    protocol, &vfs_proto, locals_dict, &vfs_locals);
