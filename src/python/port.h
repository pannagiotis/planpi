#pragma once
#include "py/obj.h"
const mp_obj_type_t *planpi_oserror_type(int code);      /* 2: FileNotFoundError, and so on */
#include "py/mpstate.h"
#include "../program.h"

size_t program_heap_most(void);         /* limit for one program's Python objects, pages and pictures */
#define PROGRAM_HEAP program_heap_most()
#define PROGRAM_HEAP_START (128u << 10)

void program_main(void *program);        /* runs its interpreter */

/* A Python library variable, so each program sees its own. */
extern struct program *program;
MP_NORETURN void planpi_raise_stream(int result);    /* why a stream_write failed */
extern const mp_obj_type_t planpi_vfs_type;

/* ---- spaces; see ../spaces.c ---- */
#define fs_stat(path) view_stat(program->view, path)
#define fs_changes(path) view_changes(program->view, path)
#define fs_wait(...) view_wait(program->view, __VA_ARGS__)
#define fs_list(path) view_list(program->view, path)
#define fs_mtime(path) view_mtime(program->view, path)
#define fs_owner(path) view_owner(program->view, path)
#define fs_read_at(...) view_read_at(program->view, __VA_ARGS__)
#define fs_write(...) view_write(program->view, __VA_ARGS__)
#define fs_write_at(...) view_write_at(program->view, __VA_ARGS__)
#define fs_replace(...) view_replace(program->view, __VA_ARGS__)
#define fs_create(path) view_create(program->view, path)
#define fs_take(...) view_take(program->view, __VA_ARGS__)
#define fs_mkdir(path) view_mkdir(program->view, path)
#define fs_mkdir_owned(...) view_mkdir_owned(program->view, __VA_ARGS__)
#define fs_remove(path) view_remove(program->view, path)
#define fs_remove_empty(path) view_remove_empty(program->view, path)
#define fs_rename(...) view_rename(program->view, __VA_ARGS__)

/* ---- limits; see ../limits.c ---- */
bool planpi_may(const char *path, int what);
MP_NORETURN void planpi_forbidden(void);     /* raises PermissionError */
void planpi_check(const char *path, int what);
void planpi_check_new(const char *path);     /* to write it, whether it exists or not */
void planpi_only_unlimited(void);
int moving(int what, uint32_t a, uint32_t b, uint32_t c, uint32_t d);

/* ---- network ---- */
struct socket { mp_obj_base_t base; int handle, kind, timeout; };   /* ticks; -1: wait forever, 0: never */
extern const mp_obj_type_t planpi_type_socket;
bool planpi_socket_wait(const struct socket *s, int what, uint32_t started);
MP_NORETURN void planpi_raise_net(int error);
