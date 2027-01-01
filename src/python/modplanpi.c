/* The planpi module: what Plan Π offers beyond standard Python. */
#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "port.h"

/* ---- keyboard ---- */
static void need_keyboard(void) {
    if (!has_keyboard()) mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("only the foreground program can read the keyboard"));
}

/* key(): waits for one key. Ctrl-C is then an ordinary key, until input() is used. */
static mp_obj_t planpi_key(void) {
    need_keyboard();
    keys_raw(true);
    for (;;) {
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
        int k = read_key();
        if (k) return MP_OBJ_NEW_SMALL_INT(k);
    }
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_key_obj, planpi_key);

static mp_obj_t planpi_key_ready(void) { need_keyboard(); return mp_obj_new_bool(key_ready()); }
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_key_ready_obj, planpi_key_ready);

/* raw(on): whether Ctrl-C is an ordinary key, before the first key() too */
static mp_obj_t planpi_raw(mp_obj_t on) { need_keyboard(); keys_raw(mp_obj_is_true(on)); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_raw_obj, planpi_raw);

/* ---- screen ---- */
static mp_obj_t planpi_move(mp_obj_t x, mp_obj_t y) {
    int a = mp_obj_get_int(x), b = mp_obj_get_int(y);
    if (!program->out) console_move(a, b);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(planpi_move_obj, planpi_move);

static mp_obj_t planpi_color(size_t n, const mp_obj_t *a) {
    int fg = n > 0 ? mp_obj_get_int(a[0]) : GREY, bg = n > 1 ? mp_obj_get_int(a[1]) : 0;
    if (!program->out) console_style(fg, bg);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_color_obj, 0, 2, planpi_color);

static mp_obj_t planpi_clear(void) { if (!program->out) console_clear(); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_clear_obj, planpi_clear);

/* size(): (columns, rows) of the screen or terminal window now */
static mp_obj_t planpi_size(void) {
    mp_obj_t o[2] = { MP_OBJ_NEW_SMALL_INT(console_columns()), MP_OBJ_NEW_SMALL_INT(console_rows()) };
    return mp_obj_new_tuple(2, o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_size_obj, planpi_size);

/* layout(): the keyboard layout in use; layout(name) chooses one of layouts() */
static mp_obj_t planpi_layout(size_t n, const mp_obj_t *a) {
    if (n) {
        planpi_only_unlimited();
        const char *want = mp_obj_str_get_str(a[0]), *name;
        int i = 0;
        while ((name = keyboard_name(i)) && strcmp(name, want)) i++;
        if (!name) mp_raise_ValueError(MP_ERROR_TEXT("this layout is not in /home/settings/general"));
        keyboard_select(i);
    }
    const char *now = keyboard_name(-1);
    return mp_obj_new_str(now, strlen(now));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_layout_obj, 0, 1, planpi_layout);

static mp_obj_t planpi_layouts(void) {
    mp_obj_t list = mp_obj_new_list(0, NULL);
    const char *name;
    for (int i = 0; (name = keyboard_name(i)); i++) mp_obj_list_append(list, mp_obj_new_str(name, strlen(name)));
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_layouts_obj, planpi_layouts);

/* ---- programs ---- */
static MP_NORETURN void not_found(mp_obj_t name) {
    mp_obj_t e = mp_obj_new_exception_arg1(&planpi_type_FileNotFoundError, MP_OBJ_NEW_SMALL_INT(MP_ENOENT));
    mp_store_attr(e, MP_QSTR_filename, name);
    nlr_raise(e);
}

static MP_NORETURN void not_admin(int why) {
    mp_raise_msg(&planpi_type_PermissionError, why == START_NOBODY ? MP_ERROR_TEXT("nobody can be asked for the administrator's password now") : MP_ERROR_TEXT("the administrator's password was not given"));
}

static int launch(size_t n, const mp_obj_t *a, mp_map_t *named, int how) {     /* LAUNCH_HERE: it takes the place of this one for a while */
    planpi_only_unlimited();
    char path[PATH_CAP];
    mp_obj_t space = mp_const_none;
    for (size_t i = 0; i < named->alloc; i++) {
        if (!mp_map_slot_is_filled(named, i)) continue;
        if (named->table[i].key == MP_OBJ_NEW_QSTR(MP_QSTR_space)) space = named->table[i].value;
        else if (named->table[i].key != MP_OBJ_NEW_QSTR(MP_QSTR_admin)) mp_raise_TypeError(MP_ERROR_TEXT("the only named arguments are space and admin"));
        else if (named->table[i].value != mp_const_none) how |= mp_obj_is_true(named->table[i].value) ? LAUNCH_ADMIN : LAUNCH_ORDINARY;
    }
    if (!path_join(program->cwd, mp_obj_str_get_str(a[0]), path)) mp_raise_OSError(MP_EINVAL);
    if (fs_stat(path) < 0) not_found(a[0]);
    const char *name = space == mp_const_none ? NULL : mp_obj_str_get_str(space);
    vstr_t args;                                /* quoted, for add_arguments to take apart */
    vstr_init(&args, 32);
    for (size_t i = 1; i < n; i++) {
        size_t len;
        const char *s = mp_obj_str_get_data(a[i], &len);
        for (vstr_add_byte(&args, '"'); len--; s++) {
            if (*s == '"') vstr_add_str(&args, "\"'\"'\"");
            else vstr_add_byte(&args, *s);
        }
        vstr_add_str(&args, "\" ");
    }
    if (args.len > 32768) mp_raise_ValueError(MP_ERROR_TEXT("arguments are too long"));
    int pid = program_launch(path, vstr_null_terminated_str(&args), program->cwd, name, how);
    if (pid == START_LONG) mp_raise_ValueError(MP_ERROR_TEXT("arguments are too long"));
    if (pid == START_FORBIDDEN) planpi_forbidden();
    if (pid == START_REFUSED || pid == START_NOBODY) not_admin(pid);
    if (pid == START_NO_SPACE) not_found(space);
    if (pid < START_MISTAKE) mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("mistake in line %d of the space %s"), START_MISTAKE - pid, name);
    if (pid < 0) mp_raise_OSError(MP_ENOMEM);
    return pid;
}

/* spawn(path, *args, space=None, admin=None): starts a program in the background; space: the name of a file in /home/spaces.
 * admin=True: with the administrator's rights: the user sees this line and is asked for the password. False: without
 * them, also if this program has them; else it has what this one has. */
static mp_obj_t planpi_spawn(size_t n, const mp_obj_t *a, mp_map_t *named) { return MP_OBJ_NEW_SMALL_INT(launch(n, a, named, 0)); }
static MP_DEFINE_CONST_FUN_OBJ_KW(planpi_spawn_obj, 1, planpi_spawn);

/* run(path, *args): starts a program, lends it the keyboard, returns its exit status. */
static mp_obj_t planpi_run(size_t n, const mp_obj_t *a, mp_map_t *named) {
    int pid = launch(n, a, named, LAUNCH_HERE);
    while (!program_lend(pid)) {
        task_interrupted();
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    }
    return MP_OBJ_NEW_SMALL_INT(task_exit_status(pid));
}
static MP_DEFINE_CONST_FUN_OBJ_KW(planpi_run_obj, 1, planpi_run);

/* shell(line, folder, output, input=None, terminal=None): what the shell does with a line, such as "ls | sort", without
 * waiting for it. All that it shows goes to the file output. input: a file, or True: then it reads what feed() gives it.
 * terminal: the window that it is started in. Returns (the folder afterwards, [pid]), with True also the number for feed(). */
static mp_obj_t planpi_shell(size_t n, const mp_obj_t *a) {
    planpi_only_unlimited();
    char folder[PATH_CAP], out[PATH_CAP], in[PATH_CAP], terminal[sizeof program->terminal] = "";
    bool file = n > 3 && a[3] != mp_const_none && a[3] != mp_const_true, feeds = n > 3 && a[3] == mp_const_true;
    int pids[MAX_STAGES] = { 0 };
    size_t size;
    const char *line = mp_obj_str_get_data(a[0], &size);
    if (size >= LINE_CAP) mp_raise_ValueError(MP_ERROR_TEXT("the line is too long"));
    for (size_t i = 0; i < size; i++) if ((uint8_t)line[i] < ' ') mp_raise_ValueError(MP_ERROR_TEXT("only one line"));
    while (*line == ' ') line++;
    if (!path_join(program->cwd, mp_obj_str_get_str(a[1]), folder) || !path_join(program->cwd, mp_obj_str_get_str(a[2]), out)
        || (file && !path_join(program->cwd, mp_obj_str_get_str(a[3]), in))) mp_raise_OSError(MP_EINVAL);
    if (fs_stat(folder) != FS_DIR) mp_raise_OSError(far_error(folder) ? far_error(folder) : MP_ENOENT);
    if (n > 4 && a[4] != mp_const_none) strlcpy(terminal, mp_obj_str_get_str(a[4]), sizeof terminal);
    int number = program_shell(line, folder, file ? in : NULL, feeds, out, terminal, pids);
    if (number == START_FORBIDDEN) planpi_forbidden();       /* in a space: its files have other names */
    if (number < 0) mp_raise_OSError(MP_ENOMEM);
    mp_obj_t list = mp_obj_new_list(0, NULL);
    for (int i = 0; i < MAX_STAGES; i++) if (pids[i]) mp_obj_list_append(list, MP_OBJ_NEW_SMALL_INT(pids[i]));
    mp_obj_t o[3] = { mp_obj_new_str(folder, strlen(folder)), list, MP_OBJ_NEW_SMALL_INT(number) };
    return mp_obj_new_tuple(feeds ? 3 : 2, o);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_shell_obj, 3, 5, planpi_shell);

/* feed(number, text): gives a program that shell() has started something to read; None: that was all. Returns whether
 * anybody still reads it. */
static mp_obj_t planpi_feed(mp_obj_t number, mp_obj_t text) {
    size_t size = 0;
    int n = mp_obj_get_int(number);
    const char *data = text == mp_const_none ? NULL : mp_obj_str_get_data(text, &size);
    planpi_only_unlimited();
    int r = program_feed(n, data, size);
    if (r < 0) mp_raise_ValueError(MP_ERROR_TEXT("nothing reads that"));
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(planpi_feed_obj, planpi_feed);

/* space(): the name of the space that this program is in, or None */
static mp_obj_t planpi_space(void) {
    const char *name = view_name(program->view);
    return name ? mp_obj_new_str(name, strlen(name)) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_space_obj, planpi_space);

static mp_obj_t planpi_wait(mp_obj_t pid_in) {
    int pid = mp_obj_get_int(pid_in);
    if (pid == task_pid()) mp_raise_ValueError(MP_ERROR_TEXT("a program cannot wait for itself"));
    while (!task_wait(pid)) {
        task_interrupted();
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    }
    return MP_OBJ_NEW_SMALL_INT(task_exit_status(pid));
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_wait_obj, planpi_wait);

static mp_obj_t planpi_running(mp_obj_t pid) { return mp_obj_new_bool(task_alive(mp_obj_get_int(pid))); }
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_running_obj, planpi_running);

static mp_obj_t planpi_kill(mp_obj_t pid_in) {
    int pid = mp_obj_get_int(pid_in);
    if (pid == task_pid()) task_exit(STATUS_KILLED);
    planpi_only_unlimited();
    return mp_obj_new_bool(task_kill(pid));
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_kill_obj, planpi_kill);

/* graphics(): whether windows can be seen now: the desktop has the screen */
extern bool graphics_on(void);
static mp_obj_t planpi_graphics(void) { return mp_obj_new_bool(graphics_on()); }
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_graphics_obj, planpi_graphics);

/* admin(): whether this program has the administrator's rights */
static mp_obj_t planpi_admin(void) { return mp_obj_new_bool(program->admin); }
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_admin_obj, planpi_admin);

/* new_password(): lets the user choose another password for the administrator. This program doesn't get to know it. */
static mp_obj_t planpi_new_password(void) {
    planpi_only_unlimited();
    int answer = admin_ask(NULL, false);
    if (answer == START_MEMORY) mp_raise_OSError(MP_ENOSPC);
    if (answer) not_admin(answer);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_new_password_obj, planpi_new_password);

static mp_obj_t planpi_getpid(void) { return MP_OBJ_NEW_SMALL_INT(task_pid()); }
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_getpid_obj, planpi_getpid);

/* tasks(): [(pid, name, state, cpu seconds)] */
static mp_obj_t planpi_tasks(void) {
    static const char *const states[] = { "unused", "ready", "running", "sleeping", "blocked", "dead" };
    mp_obj_t list = mp_obj_new_list(0, NULL);
    struct task t;
    for (int i = 0; i < MAX_TASKS; i++) {
        if (!task_info(i, &t) || (program->limits && t.pid != task_pid())) continue;
        mp_obj_t item[4] = { MP_OBJ_NEW_SMALL_INT(t.pid), mp_obj_new_str(t.name, strlen(t.name)),
                             mp_obj_new_str(states[t.state], strlen(states[t.state])),
                             mp_obj_new_float((mp_float_t)t.cpu_ticks / TIMER_HZ) };
        mp_obj_list_append(list, mp_obj_new_tuple(4, item));
    }
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_tasks_obj, planpi_tasks);

/* ---- files that change ---- */
static void path_of(mp_obj_t in, char out[PATH_CAP], int what) {
    if (!path_join(program->cwd, mp_obj_str_get_str(in), out)) mp_raise_OSError(MP_EINVAL);
    if (what) planpi_check(out, what);
}

/* owner(path): the program that a folder in /windows or /net belongs to, if the kernel vouches for it; else 0 */
static mp_obj_t planpi_owner(mp_obj_t path_in) {
    char path[PATH_CAP];
    path_of(path_in, path, LOOK);
    int owner = fs_owner(path);
    return MP_OBJ_NEW_SMALL_INT(owner > 0 ? owner : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_owner_obj, planpi_owner);

/* real(path): what it is called outside of the space of this program; None if it is hidden here */
static mp_obj_t planpi_real(mp_obj_t path_in) {
    char path[PATH_CAP], buf[PATH_CAP];
    path_of(path_in, path, 0);
    const char *real = view_real(program->view, path, buf);
    return real ? mp_obj_new_str(real, strlen(real)) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_real_obj, planpi_real);

/* changes(path): a number that grows with each change to a file, or to anything in a folder; 0: no such path */
static mp_obj_t planpi_changes(mp_obj_t path_in) {
    char path[PATH_CAP];
    path_of(path_in, path, LOOK);
    return mp_obj_new_int_from_uint(fs_changes(path));
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_changes_obj, planpi_changes);

/* wait_change(path, seen[, seconds]): waits until changes(path) isn't seen any more, and returns it */
static mp_obj_t planpi_wait_change(size_t n, const mp_obj_t *args) {
    char path[PATH_CAP];
    path_of(args[0], path, LOOK);
    uint32_t seen = mp_obj_get_int_truncated(args[1]), now;
    bool forever = n < 3 || args[2] == mp_const_none;
    mp_float_t s = forever ? 0 : mp_obj_get_float(args[2]);
    uint32_t end = uptime_ticks() + (s > 0 ? s < 1000000 ? (uint32_t)(s * TIMER_HZ) + 1 : 1000000 * TIMER_HZ : 0);
    for (;;) {
        now = fs_changes(path);
        if (now != seen || (!forever && (int32_t)(end - uptime_ticks()) <= 0)) return mp_obj_new_int_from_uint(now);
        fs_wait(path, seen, forever, end);
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    }
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_wait_change_obj, 2, 3, planpi_wait_change);

/* Watch(path): for select: it can be "read" when the file, or anything in the folder, has changed since look() */
struct watch { mp_obj_base_t base; uint32_t seen; char path[]; };
static const mp_obj_type_t type_watch;

static mp_obj_t watch_make_new(const mp_obj_type_t *type, size_t n, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n, n_kw, 1, 1, false);
    char path[PATH_CAP];
    path_of(args[0], path, LOOK);
    struct watch *w = mp_obj_malloc_var(struct watch, path, char, strlen(path) + 1, type);
    w->seen = 0;
    strcpy(w->path, path);
    return MP_OBJ_FROM_PTR(w);
}

static mp_obj_t watch_look(mp_obj_t self) {
    struct watch *w = MP_OBJ_TO_PTR(self);
    return mp_obj_new_int_from_uint(w->seen = fs_changes(w->path));
}
static MP_DEFINE_CONST_FUN_OBJ_1(watch_look_obj, watch_look);

static mp_uint_t watch_ioctl(mp_obj_t self, mp_uint_t request, uintptr_t arg, int *errcode) {
    struct watch *w = MP_OBJ_TO_PTR(self);
    if (request == MP_STREAM_POLL) return arg & MP_STREAM_POLL_RD && fs_changes(w->path) != w->seen ? MP_STREAM_POLL_RD : 0;
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

static const mp_rom_map_elem_t watch_locals_table[] = { { MP_ROM_QSTR(MP_QSTR_look), MP_ROM_PTR(&watch_look_obj) } };
static MP_DEFINE_CONST_DICT(watch_locals, watch_locals_table);
static const mp_stream_p_t watch_stream = { .ioctl = watch_ioctl };
static MP_DEFINE_CONST_OBJ_TYPE(type_watch, MP_QSTR_Watch, MP_TYPE_FLAG_NONE, make_new, watch_make_new, protocol, &watch_stream, locals_dict, &watch_locals);

/* serve(name, writable=False, only=0): this program answers for /far/name from now on (see far.c); only: the number
 * of the one program that may use it. The result works with select: there is a question.
 *   next()                     None, or (id, kind, path, offset, size, to). kind: 0 about a file, 1 what is in a folder, 2 read; and if
 *                              writable: 3 write at offset (0xffffffff: at the end; 0xfffffffe: after emptying it; to: the bytes), 4 a new
 *                              file, 5 make it offset bytes long, 6 a new folder, 7 remove, 8 rename (to: the new name). 9: about it: 1 for a link,
 *                              plus twice the number of names that were left out of the list of a folder
 *   wanted()                   False if the one program that may use it has ended
 *   reply(id, result, time, data)     result: the size, -1 there is no such file, -2 a folder; data: what was read; for a
 *                              folder, for each file 4 bytes with its size (or -2), 4 with its time, its name and a 0
 *   fail(id, number)           of errno */
struct served { mp_obj_base_t base; };
static const mp_obj_type_t type_served;

static mp_obj_t planpi_serve(size_t n, const mp_obj_t *args) {
    if (!far_serve(mp_obj_str_get_str(args[0]), n > 1 && mp_obj_is_true(args[1]), n > 2 ? mp_obj_get_int(args[2]) : 0)) return mp_const_none;
    return MP_OBJ_FROM_PTR(mp_obj_malloc(struct served, &type_served));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_serve_obj, 1, 3, planpi_serve);

static mp_obj_t served_wanted(mp_obj_t self) { (void)self; return mp_obj_new_bool(far_wanted()); }
static MP_DEFINE_CONST_FUN_OBJ_1(served_wanted_obj, served_wanted);

static mp_obj_t served_next(mp_obj_t self) {
    struct far_question q;
    (void)self;
    if (!far_next(&q, true)) return mp_const_none;
    mp_obj_t to = mp_const_none;
    if (q.kind == FAR_RENAME) to = mp_obj_new_str(q.to, strlen(q.to));
    if (q.kind == FAR_WRITE) {
        vstr_t v;
        vstr_init_len(&v, q.size);
        if (!far_data(q.id, v.buf, q.size)) return mp_const_none;           /* whoever asked has been stopped meanwhile */
        to = mp_obj_new_bytes_from_vstr(&v);
    }
    mp_obj_t item[] = { MP_OBJ_NEW_SMALL_INT(q.id), MP_OBJ_NEW_SMALL_INT(q.kind), mp_obj_new_str(q.path, strlen(q.path)),
        mp_obj_new_int_from_uint(q.offset), mp_obj_new_int_from_uint(q.size), to };
    return mp_obj_new_tuple(MP_ARRAY_SIZE(item), item);
}
static MP_DEFINE_CONST_FUN_OBJ_1(served_next_obj, served_next);

static mp_obj_t served_reply(size_t n, const mp_obj_t *args) {
    struct far_answer a = { .result = mp_obj_get_int_truncated(args[2]), .time = mp_obj_get_int_truncated(args[3]) };
    mp_buffer_info_t b = { 0 };
    if (args[4] != mp_const_none) { mp_get_buffer_raise(args[4], &b, MP_BUFFER_READ); a.result = b.len; }
    return mp_obj_new_bool(far_reply(mp_obj_get_int(args[1]), a, args[4] == mp_const_none ? NULL : b.buf));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(served_reply_obj, 5, 5, served_reply);

static mp_obj_t served_fail(mp_obj_t self, mp_obj_t id, mp_obj_t number) {
    (void)self;
    return mp_obj_new_bool(far_reply(mp_obj_get_int(id), (struct far_answer){ .error = mp_obj_get_int(number) }, NULL));
}
static MP_DEFINE_CONST_FUN_OBJ_3(served_fail_obj, served_fail);

static mp_uint_t served_ioctl(mp_obj_t self, mp_uint_t request, uintptr_t arg, int *errcode) {
    (void)self;
    if (request == MP_STREAM_POLL) return arg & MP_STREAM_POLL_RD && far_next(NULL, false) ? MP_STREAM_POLL_RD : 0;
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

static const mp_rom_map_elem_t served_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_next), MP_ROM_PTR(&served_next_obj) }, { MP_ROM_QSTR(MP_QSTR_reply), MP_ROM_PTR(&served_reply_obj) },
    { MP_ROM_QSTR(MP_QSTR_fail), MP_ROM_PTR(&served_fail_obj) }, { MP_ROM_QSTR(MP_QSTR_wanted), MP_ROM_PTR(&served_wanted_obj) } };
static MP_DEFINE_CONST_DICT(served_locals, served_locals_table);
static const mp_stream_p_t served_stream = { .ioctl = served_ioctl };
static MP_DEFINE_CONST_OBJ_TYPE(type_served, MP_QSTR_Served, MP_TYPE_FLAG_NONE, protocol, &served_stream, locals_dict, &served_locals);

/* is_far(path): whether it is a file or folder of another computer, in a folder of far */
static mp_obj_t planpi_is_far(mp_obj_t path_in) {
    char path[PATH_CAP];
    return mp_obj_new_bool(path_join(program->cwd, mp_obj_str_get_str(path_in), path) && far_is(path));
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_is_far_obj, planpi_is_far);

/* far_about(path): (whether it is a link, how many names were left out of the list of this folder), if is_far(path); else (False, 0) */
static mp_obj_t planpi_far_about(mp_obj_t path_in) {
    char path[PATH_CAP];
    path_of(path_in, path, LOOK);
    int r = far_is(path) ? far_about(path) : 0;
    if (r < 0) mp_raise_OSError(far_error(path) ? far_error(path) : MP_ENOENT);
    mp_obj_t item[] = { mp_obj_new_bool(r & 1), MP_OBJ_NEW_SMALL_INT(r >> 1) };
    return mp_obj_new_tuple(2, item);
}
static MP_DEFINE_CONST_FUN_OBJ_1(planpi_far_about_obj, planpi_far_about);

/* release(): whoever waits for this program, such as the shell, goes on; it stays in the background, without a pipe */
static mp_obj_t planpi_release(void) { program_release(); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_release_obj, planpi_release);

/* replace(path, old, new): writes a file in one step, but only if it holds old (None: in any case) */
static mp_obj_t planpi_replace(mp_obj_t path_in, mp_obj_t old_in, mp_obj_t new_in) {
    char path[PATH_CAP];
    size_t old_size = 0, size;
    path_of(path_in, path, old_in == mp_const_none ? 0 : READ);
    planpi_check_new(path);
    const char *old = old_in == mp_const_none ? NULL : mp_obj_str_get_data(old_in, &old_size);
    const char *data = mp_obj_str_get_data(new_in, &size);
    int done = fs_replace(path, old, old_size, data, size);
    if (done < 0) mp_raise_OSError(far_error(path) ? far_error(path) : MP_ENOSPC);
    return mp_obj_new_bool(done);
}
static MP_DEFINE_CONST_FUN_OBJ_3(planpi_replace_obj, planpi_replace);

/* sync(): waits until all files are on the disk; False if they can't be saved */
static mp_obj_t planpi_sync(void) {
    bool ok = store_sync();
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_sync_obj, planpi_sync);

/* snapshot(): how all files are now, to look at later; returns its folder. an OSError if the disk has no room for it, or there is none */
static mp_obj_t planpi_snapshot(void) {
    char name[16], path[40];
    int r = store_snapshot(name);
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    if (r != SNAPSHOT_MADE) mp_raise_OSError(r == SNAPSHOT_FULL ? MP_ENOSPC : r == SNAPSHOT_NONE ? MP_ENODEV : MP_EIO);
    ksnprintf(path, sizeof path, "/snapshots/%s", name);
    return mp_obj_new_str(path, strlen(path));
}
static MP_DEFINE_CONST_FUN_OBJ_0(planpi_snapshot_obj, planpi_snapshot);

/* append(path, text): adds to the end of a file in one step, creating it if needed */
static mp_obj_t planpi_append(mp_obj_t path_in, mp_obj_t text_in) {
    char path[PATH_CAP];
    size_t size;
    path_of(path_in, path, 0);
    planpi_check_new(path);
    const char *data = mp_obj_str_get_data(text_in, &size);
    if (!fs_write(path, data, size, true)) mp_raise_OSError(far_error(path) ? far_error(path) : fs_stat(path) == FS_NONE ? MP_ENOENT : MP_ENOSPC);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(planpi_append_obj, planpi_append);

/* take(path): the contents of a file, which is removed in the same step; None if there is none */
static mp_obj_t planpi_take(size_t n, const mp_obj_t *a) {
    char path[PATH_CAP];
    bool bytes = n > 1 && mp_obj_is_true(a[1]);
    path_of(a[0], path, READ | REMOVE);
    int size = fs_stat(path);
    if (size < 0) return mp_const_none;
    vstr_t v;
    vstr_init(&v, size + 1);
    for (;;) {                                  /* room first: failing later would lose the data */
        size = fs_take(path, v.buf, v.alloc - 1);
        if (size < 0) return mp_const_none;
        v.len = size;
        if (v.len < v.alloc) return bytes ? mp_obj_new_bytes_from_vstr(&v) : mp_obj_new_str_from_vstr(&v);
        vstr_init(&v, size + 256);
    }
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(planpi_take_obj, 1, 2, planpi_take);

static MP_DEFINE_STR_OBJ(version_obj, PLANPI_VERSION);
#define INT(name, value) { MP_ROM_QSTR(MP_QSTR_##name), MP_ROM_INT(value) }
static const mp_rom_map_elem_t planpi_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_planpi) },
    { MP_ROM_QSTR(MP_QSTR_version), MP_ROM_PTR(&version_obj) },
    { MP_ROM_QSTR(MP_QSTR_space), MP_ROM_PTR(&planpi_space_obj) },
    { MP_ROM_QSTR(MP_QSTR_real), MP_ROM_PTR(&planpi_real_obj) },
    { MP_ROM_QSTR(MP_QSTR_key), MP_ROM_PTR(&planpi_key_obj) },
    { MP_ROM_QSTR(MP_QSTR_key_ready), MP_ROM_PTR(&planpi_key_ready_obj) },
    { MP_ROM_QSTR(MP_QSTR_raw), MP_ROM_PTR(&planpi_raw_obj) },
    { MP_ROM_QSTR(MP_QSTR_move), MP_ROM_PTR(&planpi_move_obj) },
    { MP_ROM_QSTR(MP_QSTR_color), MP_ROM_PTR(&planpi_color_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&planpi_clear_obj) },
    { MP_ROM_QSTR(MP_QSTR_size), MP_ROM_PTR(&planpi_size_obj) },
    { MP_ROM_QSTR(MP_QSTR_layout), MP_ROM_PTR(&planpi_layout_obj) },
    { MP_ROM_QSTR(MP_QSTR_layouts), MP_ROM_PTR(&planpi_layouts_obj) },
    { MP_ROM_QSTR(MP_QSTR_shell), MP_ROM_PTR(&planpi_shell_obj) },
    { MP_ROM_QSTR(MP_QSTR_feed), MP_ROM_PTR(&planpi_feed_obj) },
    { MP_ROM_QSTR(MP_QSTR_spawn), MP_ROM_PTR(&planpi_spawn_obj) },
    { MP_ROM_QSTR(MP_QSTR_is_far), MP_ROM_PTR(&planpi_is_far_obj) }, { MP_ROM_QSTR(MP_QSTR_far_about), MP_ROM_PTR(&planpi_far_about_obj) }, { MP_ROM_QSTR(MP_QSTR_serve), MP_ROM_PTR(&planpi_serve_obj) }, { MP_ROM_QSTR(MP_QSTR_release), MP_ROM_PTR(&planpi_release_obj) },
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&planpi_run_obj) },
    { MP_ROM_QSTR(MP_QSTR_wait), MP_ROM_PTR(&planpi_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_running), MP_ROM_PTR(&planpi_running_obj) },
    { MP_ROM_QSTR(MP_QSTR_kill), MP_ROM_PTR(&planpi_kill_obj) },
    { MP_ROM_QSTR(MP_QSTR_admin), MP_ROM_PTR(&planpi_admin_obj) },
    { MP_ROM_QSTR(MP_QSTR_graphics), MP_ROM_PTR(&planpi_graphics_obj) },
    { MP_ROM_QSTR(MP_QSTR_new_password), MP_ROM_PTR(&planpi_new_password_obj) },
    { MP_ROM_QSTR(MP_QSTR_getpid), MP_ROM_PTR(&planpi_getpid_obj) },
    { MP_ROM_QSTR(MP_QSTR_tasks), MP_ROM_PTR(&planpi_tasks_obj) },
    { MP_ROM_QSTR(MP_QSTR_changes), MP_ROM_PTR(&planpi_changes_obj) },
    { MP_ROM_QSTR(MP_QSTR_owner), MP_ROM_PTR(&planpi_owner_obj) },
    { MP_ROM_QSTR(MP_QSTR_wait_change), MP_ROM_PTR(&planpi_wait_change_obj) },
    { MP_ROM_QSTR(MP_QSTR_Watch), MP_ROM_PTR(&type_watch) },
    { MP_ROM_QSTR(MP_QSTR_replace), MP_ROM_PTR(&planpi_replace_obj) },
    { MP_ROM_QSTR(MP_QSTR_sync), MP_ROM_PTR(&planpi_sync_obj) },
    { MP_ROM_QSTR(MP_QSTR_snapshot), MP_ROM_PTR(&planpi_snapshot_obj) },
    { MP_ROM_QSTR(MP_QSTR_append), MP_ROM_PTR(&planpi_append_obj) },
    { MP_ROM_QSTR(MP_QSTR_take), MP_ROM_PTR(&planpi_take_obj) },
    INT(WIDTH, SCREEN_W), INT(HEIGHT, SCREEN_H),
    INT(UP, KEY_UP), INT(DOWN, KEY_DOWN), INT(LEFT, KEY_LEFT), INT(RIGHT, KEY_RIGHT),
    INT(HOME, KEY_HOME), INT(END, KEY_END), INT(PAGE_UP, KEY_PGUP), INT(PAGE_DOWN, KEY_PGDN),
    INT(DELETE, KEY_DELETE), INT(INSERT, KEY_INSERT), INT(F1, KEY_F1), INT(RESIZED, KEY_RESIZED), INT(MENU, KEY_MENU), INT(SHIFT, KEY_SHIFT), INT(CTRL, KEY_CTRL), INT(ALT, KEY_ALT), INT(SUPER, KEY_SUPER), INT(SPECIAL, KEY_UP),
    INT(BLACK, 0), INT(BLUE, 1), INT(DARK_GREEN, 2), INT(DARK_CYAN, 3), INT(DARK_RED, 4), INT(PURPLE, 5),
    INT(BROWN, 6), INT(GREY, 7), INT(DARK_GREY, 8), INT(LIGHT_BLUE, 9), INT(GREEN, 10), INT(CYAN, 11),
    INT(RED, 12), INT(PINK, 13), INT(YELLOW, 14), INT(WHITE, 15),
};
static MP_DEFINE_CONST_DICT(planpi_globals, planpi_globals_table);

const mp_obj_module_t planpi_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&planpi_globals };
MP_REGISTER_MODULE(MP_QSTR_planpi, planpi_module);
