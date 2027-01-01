/* Programs, and all they can ask of the kernel. They run in user mode:
 * the processor keeps them to their own memory and away from the machine, whatever code they
 * run, and this file holds those with limits to them. So nothing here believes what a program says:
 * every address, path, number and permission is checked, even if its own library did that. */
#include "program.h"
#include "user/calls.h"

/* New files that it made in folders where it may only add: it may write those until somebody else does. */
struct made { char path[PATH_CAP]; uint32_t stamp; };
#define MAX_MADE 16
struct user_state {
    volatile bool interrupt;                    /* Ctrl-C: tell it on the way back */
    int next_made;
    struct made made[MAX_MADE];
};

struct user_state *user_state_new(void) {
    struct user_state *u = kmalloc(sizeof *u);
    if (u) memset(u, 0, sizeof *u);
    return u;
}

/* ---- in and out of user mode ---- */
struct user_frame { struct frame f; uint32_t esp, ss; };        /* what the CPU saves when it leaves user mode */
void user_enter(struct user_frame *f) __attribute__((noreturn));
extern const char user_image[];
#define HEADER ((const struct user_header *)user_image)

void user_main(void *program) {
    (void)program;
    struct user_frame u;
    memset(&u, 0, sizeof u);
    u.f.ds = u.f.es = u.ss = 0x23;
    u.f.cs = 0x1B;
    u.f.eip = HEADER->start;
    u.f.eflags = 0x202;                         /* interrupts on, I/O ports off */
    u.esp = USER_STACK - 20;                    /* as after a call: SSE code counts on 16-byte alignment */
    user_enter(&u);
}

/* An exception in its own code. Only the program ends. */
void user_fault(const struct frame *f, const char *why) {
    uint32_t at;
    asm volatile("mov %%cr2, %0" : "=r"(at));
    asm volatile("sti");
    const struct program *p = task_program();
    if (f->vector == 14) kprintf("\n%s was stopped: it tried to %s memory at %p that isn't its own (eip %p)\n", p->path, f->error & 2 ? "write" : "read", (void *)at, (void *)f->eip);
    else kprintf("\n%s was stopped: %s (eip %p)\n", p->path, why ? why : "forbidden", (void *)f->eip);
    task_exit(STATUS_KILLED);
}

bool user_grow(const struct frame *f) {
    uint32_t at;
    asm volatile("mov %%cr2, %0" : "=r"(at));
    return !(f->error & 1) && user_space_stack(((struct program *)task_program())->space, at);
}

void user_interrupt(struct program *p) { p->user->interrupt = true; }

/* Ctrl-C: makes it seem as if the program had just called its handler. */
bool user_resume(struct frame *f) {
    struct user_frame *u = (struct user_frame *)f;
    struct program *p = task_program();
    if (task_should_switch() || task_freezes()) return false;
    if (!p->user->interrupt) return true;
    p->user->interrupt = false;
    if (u->esp < 4 || !user_range(p->space, u->esp - 4, 4, true)) { task_stop(); return false; }
    u->esp -= 4;
    user_open();
    *(uint32_t *)u->esp = f->eip;
    user_shut();
    f->eip = HEADER->interrupt;
    return true;
}

/* ---- checks ---- */
static void broken(const char *what) __attribute__((noreturn));
static void broken(const char *what) {
    kprintf("\n%s was stopped: a system call with a bad %s\n", ((struct program *)task_program())->path, what);
    task_exit(STATUS_KILLED);
}

static void need(struct program *p, uint32_t at, size_t size, bool write) {
    if (!user_range(p->space, at, size, write)) broken("address");
}

static void give(struct program *p, uint32_t to, const void *from, size_t size) {
    need(p, to, size, true);
    user_open();
    memcpy((void *)to, from, size);
    user_shut();
}

/* The length of a text that ends with 0, or cap if that comes too late. */
static size_t text_size(struct program *p, uint32_t from, size_t cap) {
    for (size_t n = 0; n < cap;) {
        size_t part = PAGE_SIZE - (from + n) % PAGE_SIZE;
        if (part > cap - n) part = cap - n;
        need(p, from + n, part, false);
        const char *s = (const char *)(from + n), *end = s + part;
        user_open();
        while (s < end && *s) s++;
        user_shut();
        n = (uint32_t)s - from;
        if (s < end) return n;
    }
    return cap;
}

/* Copies a text that ends with 0. False: it doesn't fit. */
static bool take_text(struct program *p, uint32_t from, char *to, size_t cap) {
    size_t n = text_size(p, from, cap);
    if (n == cap) return false;
    user_open();
    memcpy(to, (const void *)from, n);
    user_shut();
    to[n] = 0;
    return true;
}

/* The kernel relies on paths being the way path_join makes them. */
static bool take_path(struct program *p, uint32_t from, char to[PATH_CAP]) {
    char given[PATH_CAP];
    return take_text(p, from, given, PATH_CAP) && given[0] == '/' && path_join("/", given, to);
}

static void take(struct program *p, void *to, uint32_t from, size_t size) {
    need(p, from, size, false);
    user_open();
    memcpy(to, (const void *)from, size);
    user_shut();
}

/* As much of a text as fits, with a 0. Returns its whole length. */
static uint32_t give_text(struct program *p, uint32_t to, size_t cap, const char *text) {
    size_t n = strlen(text);
    if (cap) {
        size_t fits = n < cap ? n : cap - 1;
        give(p, to, text, fits);
        give(p, to + fits, "", 1);
    }
    return n;
}

/* What counts is the real file, whatever it is called in a space. Limits from a file, which only the administrator can
 * write, are exactly what they say. */
static bool entitled(const struct program *p, const char *path, int what) {
    char buf[PATH_CAP];
    const char *real = p->admin ? NULL : view_real(p->view, path, buf);
    return !real || rights_allow(real, what, p->limits, !p->limits || p->view);
}

static bool may(const struct program *p, const char *path, int what) {
    if (!view_may(p->view, path, what)) return false;
    if (!(what & ~(LOOK | READ)) && !strcmp(path, p->path)) return true;        /* its own source */
    if (!entitled(p, path, what)) return false;
    return limits_allow(p->limits, view_owner(p->view, path) == task_pid(), path, what);
}

static struct made *made(const struct program *p, const char *path) {
    for (int i = 0; i < MAX_MADE; i++) {
        struct made *m = &p->user->made[i];
        if (m->stamp && !strcmp(m->path, path) && view_changes(p->view, path) == m->stamp) return m;
    }
    return NULL;
}

/* Is it allowed to put size bytes there? With preemption off, so that it stays true. */
static bool may_write(const struct program *p, const char *path, size_t size) {
    int what = view_stat(p->view, path) == FS_NONE ? ADD : WRITE;
    if (!entitled(p, path, what)) return false;
    if (!p->limits) return view_may(p->view, path, what);
    return limits_room(size) && view_may(p->view, path, WRITE) && (may(p, path, what) || made(p, path));
}

static void wrote(const struct program *p, const char *path, bool is_new) {
    struct user_state *u = p->user;
    struct made *m = NULL;
    if (!p->limits) return;
    for (int i = 0; i < MAX_MADE; i++) if (u->made[i].stamp && !strcmp(u->made[i].path, path)) m = &u->made[i];
    if (!m) {
        if (!is_new) return;
        m = &u->made[u->next_made++ % MAX_MADE];
        strlcpy(m->path, path, PATH_CAP);
    }
    m->stamp = view_changes(p->view, path);
}

static bool is_window(const char *path) {
    if (memcmp(path, "/windows/", 9)) return false;
    for (path += 9; *path; path++) if (*path == '/') return false;
    return true;
}

/* ---- files ---- */
static void to_program(void *to, const char *from, size_t size) { give(task_program(), (uint32_t)to, from, size); }

/* In a folder of far.c, with files of another computer: real is its name there. It may wait, so nothing may be held. */
static bool may_change(const struct program *p, const char *path, const char *real, int what) {
    bool ok = far_writable(real) && may(p, path, what);
    if (!ok) far_failed(FAR_DENIED);
    return ok;
}

/* The same, for something that is to be written, whether it exists or not. */
static bool may_put(const struct program *p, const char *path, const char *real) {
    uint32_t time;
    if (!far_writable(real)) return may_change(p, path, real, WRITE);
    int size = far_stat(real, &time);
    return (size != FS_NONE || !far_last_error()) && may_change(p, path, real, size == FS_NONE ? ADD : WRITE);
}

static int far_call(struct program *p, uint32_t call, const char *path, const char *real, uint32_t b, uint32_t c, uint32_t d) {
    uint32_t time;
    int r;
    switch (call) {
    case CALL_MAY: return (!(b & (WRITE | ADD | REMOVE)) || far_writable(real)) && may(p, path, b);
    case CALL_STAT: return may(p, path, LOOK) ? far_stat(real, &time) : FS_NONE;
    case CALL_MTIME: return may(p, path, LOOK) ? (far_stat(real, &time), time) : 0;
    case CALL_CHANGES: return may(p, path, LOOK) ? view_changes(p->view, path) : 0;
    case CALL_CHANGE_WAIT: if (may(p, path, LOOK)) view_wait(p->view, path, b, c, d); return 0;
    case CALL_READ:
        need(p, c, d, true);
        return may(p, path, READ) ? far_read(real, b, d, to_program, (void *)c) : FS_NONE;
    case CALL_LIST:
        need(p, b, c, true);
        if (!may(p, path, LIST) || !far_fetch(real)) return FS_NONE;
        preempt_disable();
        char *names = view_names(p->view, path, far_names(real));
        r = names ? (int)strlen(names) + 1 : -1;
        if (r > 0 && (uint32_t)r <= c) {
            user_open();
            memcpy((void *)b, names, r);
            user_shut();
        }
        kfree(names);
        preempt_enable();
        return r;
    case CALL_WRITE:                            /* path, data, size, append */
        need(p, b, c, false);
        return may_put(p, path, real) && fs_write(real, (const char *)b, c, d);
    case CALL_WRITE_AT:                         /* path, offset, data, size */
        need(p, c, d, false);
        return may_change(p, path, real, WRITE) && fs_write_at(real, b, (const char *)c, d);
    case CALL_REPLACE: {
        uint32_t sizes[2];
        take(p, sizes, d, sizeof sizes);
        need(p, sizes[0], sizes[1], false);
        return may_put(p, path, real) ? fs_replace(real, b ? "" : NULL, 0, (const char *)sizes[0], sizes[1]) : -1;
    }
    case CALL_CREATE: return may_change(p, path, real, ADD) ? fs_create(real) : -1;
    case CALL_FAR_RESIZE: return may_change(p, path, real, WRITE) && far_resize(real, b);
    case CALL_FAR_ABOUT: return may(p, path, LOOK) ? far_about(real) : -1;
    case CALL_MKDIR: return may_change(p, path, real, ADD) && fs_mkdir(real);
    case CALL_REMOVE: case CALL_REMOVE_EMPTY: return may_change(p, path, real, REMOVE) && fs_remove(real);
    case CALL_RENAME: {
        char to[PATH_CAP], buf[PATH_CAP];
        const char *real_to = take_path(p, b, to) ? view_real(p->view, to, buf) : NULL;
        if (!real_to || !may_change(p, path, real, REMOVE)) return 0;
        if (!far_is(real_to)) return fs_rename(real, real_to);                  /* only says that this can't be */
        if (!far_writable(real_to)) return may_change(p, to, real_to, ADD);
        r = far_stat(real_to, &time);
        if (r == FS_NONE && far_last_error()) return 0;
        return may_change(p, to, real_to, r == FS_NONE ? ADD : WRITE | REMOVE) && fs_rename(real, real_to);
    }
    case CALL_TAKE: return FS_NONE;
    case CALL_FINISH: return 0;
    case CALL_RESIZE: return 0;                 /* there is CALL_FAR_RESIZE */
    }
    return 0;
}

/* On a full disk, what was deleted or replaced is free as soon as that is saved. */
static bool more_room(bool *tried) {
    if (*tried || !fs_room_waits()) return false;
    *tried = true;
    return store_sync();
}

static int file_call(struct program *p, uint32_t call, uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    char path[PATH_CAP], other[PATH_CAP];
    if (call == CALL_CHANGE_WAIT) d -= p->shift;
    if (!take_path(p, a, path)) {
        bool number = call == CALL_STAT || call == CALL_READ || call == CALL_LIST || call == CALL_REPLACE || call == CALL_CREATE || call == CALL_TAKE;
        return number ? FS_NONE : 0;
    }
    int r = -1, size;
    bool is_new, ok, tried = false;
    const char *real = view_real(p->view, path, other);
    if (real && far_is(real)) return far_call(p, call, path, real, b, c, d);
    if (call == CALL_READ || call == CALL_WRITE || call == CALL_WRITE_AT || call == CALL_REPLACE || call == CALL_CREATE || call == CALL_RESIZE) moving_used(p, path);
    switch (call) {
    case CALL_MAY: return may(p, path, b);
    case CALL_FAR_RESIZE: case CALL_FAR_ABOUT: return 0;
    case CALL_OWNS: return limits_makes_owned(p->limits, path) && view_may(p->view, path, ADD) && entitled(p, path, ADD);
    case CALL_STAT: return may(p, path, LOOK) ? view_stat(p->view, path) : FS_NONE;
    case CALL_MTIME: return may(p, path, LOOK) ? view_mtime(p->view, path) : 0;
    case CALL_CHANGES: return may(p, path, LOOK) ? view_changes(p->view, path) : 0;
    case CALL_OWNER: return may(p, path, LOOK) ? view_owner(p->view, path) : 0;
    case CALL_CHANGE_WAIT: if (may(p, path, LOOK)) view_wait(p->view, path, b, c, d); return 0;
    case CALL_READ:
        need(p, c, d, true);
        if (!may(p, path, READ)) return FS_NONE;
        user_open();
        r = view_read_at(p->view, path, b, (char *)c, d);
        user_shut();
        return r;
    case CALL_LIST:                             /* the length of it all, whether it fits or not */
        need(p, b, c, true);
        if (!may(p, path, LIST)) return FS_NONE;
        preempt_disable();                      /* being stopped now would leave the list behind */
        char *names = view_list(p->view, path);
        if (names) {
            size_t size = strlen(names) + 1;
            user_open();
            if (size <= c) memcpy((void *)b, names, size);
            user_shut();
            kfree(names);
            r = size;
        }
        preempt_enable();
        return r;
    case CALL_WRITE:                            /* path, data, size, append */
        need(p, b, c, false);
    write_again:
        preempt_disable();
        is_new = view_stat(p->view, path) == FS_NONE;
        if ((ok = may_write(p, path, c))) {
            user_open();
            ok = view_write(p->view, path, (const char *)b, c, d);
            user_shut();
            if (ok) wrote(p, path, is_new);
        }
        preempt_enable();
        if (!ok && more_room(&tried)) goto write_again;
        return ok;
    case CALL_WRITE_AT:                         /* path, offset, data, size */
        need(p, c, d, false);
    write_at_again:
        preempt_disable();
        size = view_stat(p->view, path);
        uint64_t end = (uint64_t)b + d;
        ok = size >= 0 && end <= FS_LONGEST && may_write(p, path, end > (uint32_t)size ? end - size : 0);
        if (ok) {
            user_open();
            ok = view_write_at(p->view, path, b, (const char *)c, d);
            user_shut();
            if (ok) wrote(p, path, false);
        }
        preempt_enable();
        if (!ok && more_room(&tried)) goto write_at_again;
        return ok;
    case CALL_RESIZE:
        preempt_disable();
        size = view_stat(p->view, path);
        ok = size >= 0 && b <= FS_LONGEST && may_write(p, path, b > (uint32_t)size ? b - size : 0) && view_resize(p->view, path, b);
        if (ok) wrote(p, path, false);
        preempt_enable();
        return ok;
    case CALL_REPLACE:                          /* path, old or 0, its size, data, size */
        if (b) need(p, b, c, false);
        uint32_t sizes[2];                      /* the last two come in memory */
        take(p, sizes, d, sizeof sizes);
        need(p, sizes[0], sizes[1], false);
    replace_again:
        preempt_disable();
        is_new = view_stat(p->view, path) == FS_NONE;
        if ((!b || may(p, path, READ)) && may_write(p, path, sizes[1])) {
            user_open();
            r = view_replace(p->view, path, (const char *)b, c, (const char *)sizes[0], sizes[1]);
            user_shut();
            if (r == 1) wrote(p, path, is_new);
        }
        preempt_enable();
        if (r < 0 && more_room(&tried)) goto replace_again;
        return r;
    case CALL_FINISH: if (may(p, path, WRITE) || made(p, path)) view_finish(p->view, path); return 0;
    case CALL_CREATE:
        preempt_disable();
        if (!may(p, path, LOOK)) r = -1;
        else if (view_stat(p->view, path) != FS_NONE) r = 0;
        else if (may(p, path, ADD) && (r = view_create(p->view, path)) == 1) wrote(p, path, true);
        preempt_enable();
        return r;
    case CALL_TAKE:
        need(p, b, c, true);
        if (!may(p, path, READ | REMOVE)) return FS_NONE;
        user_open();
        r = view_take(p->view, path, (char *)b, c);
        user_shut();
        return r;
    case CALL_MKDIR:
        preempt_disable();
        if (view_stat(p->view, path) != FS_NONE) ok = false;
        else if (limits_makes_owned(p->limits, path)) ok = limits_room(0) && view_may(p->view, path, ADD) && entitled(p, path, ADD) && view_mkdir_owned(p->view, path, task_pid());
        else if (p->admin && !p->view && is_window(path)) ok = fs_mkdir_owned(path, task_pid());     /* so that no other program can click there */
        else ok = may(p, path, ADD) && view_mkdir(p->view, path);
        preempt_enable();
        return ok;
    case CALL_REMOVE: return may(p, path, REMOVE) && view_remove(p->view, path);
    case CALL_REMOVE_EMPTY: return may(p, path, REMOVE) && view_remove_empty(p->view, path);
    case CALL_RENAME:
        if (!take_path(p, b, other)) return 0;
        preempt_disable();
        ok = may(p, path, REMOVE) && may(p, other, view_stat(p->view, other) == FS_NONE ? ADD : WRITE | REMOVE) && view_rename(p->view, path, other);
        preempt_enable();
        return ok;
    }
    broken("number");
}

/* ---- the network ---- */
static int net_call(struct program *p, uint32_t call, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e) {
    uint32_t ip = 0, address[2];
    uint16_t port = 0;
    int r;
    if (!limits_network(p->limits)) return NET_BAD;
    switch (call) {                             /* those that aren't about a connection */
    case CALL_NET_OPEN: return net_open(a);
    case CALL_NET_WAIT: net_wait(net_owns(a) ? (int)a : -1, net_owns(a) ? b : 0, c, d - p->shift); return 0;
    case CALL_NET_LOOKUP: {
        char name[256];
        if (!take_text(p, a, name, sizeof name)) return NET_NO_NAME;
        r = net_lookup(name, &ip);
        give(p, b, &ip, sizeof ip);
        return r;
    }
    }
    if (!net_owns(a)) return call == CALL_NET_READY ? (int)b : NET_BAD;
    switch (call) {
    case CALL_NET_CONNECT: return limits_address(p->limits, b) ? net_connect(a, b, c) : NET_UNREACHABLE;
    case CALL_NET_ERROR: return net_error(a);
    case CALL_NET_BIND: return limits_address(p->limits, 0) ? net_bind(a, b, c) : NET_UNREACHABLE;
    case CALL_NET_LISTEN: return limits_address(p->limits, 0) ? net_listen(a, b) : NET_UNREACHABLE;
    case CALL_NET_ACCEPT: return net_accept(a);
    case CALL_NET_SEND: case CALL_NET_SEND_TO:
        need(p, b, c, false);
        if (call == CALL_NET_SEND_TO && !limits_address(p->limits, d)) return NET_UNREACHABLE;
        user_open();
        r = call == CALL_NET_SEND ? net_send(a, (const void *)b, c) : net_send_to(a, (const void *)b, c, d, e);
        user_shut();
        return r;
    case CALL_NET_RECEIVE:                      /* connection, data, size, keep, address */
        need(p, b, c, true);
        need(p, e, sizeof address, true);
        user_open();
        r = net_receive(a, (void *)b, c, d, &ip, &port);
        user_shut();
        address[0] = ip; address[1] = port;
        give(p, e, address, sizeof address);
        return r;
    case CALL_NET_SHUTDOWN: return net_shutdown(a);
    case CALL_NET_CLOSE: net_close(a); return 0;
    case CALL_NET_READY: return net_ready(a, b);
    case CALL_NET_ADDRESS:
        r = net_address(a, b, &ip, &port);
        address[0] = ip; address[1] = port;
        give(p, c, address, sizeof address);
        return r;
    }
    broken("number");
}

/* ---- the rest ---- */
static uint32_t about(struct program *p, uint32_t what, uint32_t to, uint32_t cap) {
    switch (what) {
    case ABOUT_PATH: return give_text(p, to, cap, p->path);
    case ABOUT_ARGS: return give_text(p, to, cap, p->args);
    case ABOUT_FOLDER: return give_text(p, to, cap, p->cwd);
    case ABOUT_IN: return p->in != NULL;
    case ABOUT_OUT: return p->out != NULL;
    case ABOUT_SPACE: return give_text(p, to, cap, p->view ? view_name(p->view) : "");
    case ABOUT_LIMITED: return p->limits != NULL;
    case ABOUT_PID: return task_pid();
    case ABOUT_ADMIN: return p->admin;
    case ABOUT_MEMORY: return limits_memory(p->limits);
    case ABOUT_GRAPHICS: return screen_owner != 0;
    }
    broken("number");
}

/* ---- only for programs without limits ---- */
/* For all rights. The user is asked first, which can take long: nothing may be left behind if the program is stopped then. */
static int launch_asking(const char *path, uint32_t from, size_t size, const char *folder, const char *space, int how) {
    char args[ASKING_ARGS];
    if (size >= sizeof args) return START_LONG;
    take(task_program(), args, from, size);
    args[size] = 0;
    return program_launch(path, args, folder, space, how & (LAUNCH_HERE | LAUNCH_ADMIN));
}

/* Another program, that this one holds, or makes. Nothing is freed while it looks: it stands still, but could be stopped. */
static int moving_call(struct program *p, uint32_t what, uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    const uint8_t *fpu;
    char path[PATH_CAP];
    int r = 0;
    switch (what) {
    case MOVING_HOLD: return moving_hold(a);
    case MOVING_GO: task_thaw(a); return 0;
    case MOVING_HEAD: {
        struct moving_head h;
        if (!moving_head(a, &h)) return 0;
        give(p, b, &h, sizeof h);
        return sizeof h;
    }
    case MOVING_FILES:                          /* whose, where to, size */
        need(p, b, c, true);
        preempt_disable();
        char *names = task_frozen(a, &fpu) ? kmalloc(c + 1) : NULL;
        if (names) {
            size_t size = moving_files(a, program_of(a), names, c);
            user_open();
            if (size < c) memcpy((void *)b, names, size);
            user_shut();
            r = size;
            kfree(names);
        }
        preempt_enable();
        return r;
    case MOVING_GET: case MOVING_PUT:           /* whose, address there, here, size */
        if (d > 1u << 20) return 0;
        need(p, c, d, what == MOVING_GET);
        preempt_disable();
        if (what == MOVING_GET ? task_frozen(a, &fpu) != NULL : task_made(a)) r = user_space_copy(program_of(a)->space, b, (char *)c, d, what == MOVING_PUT);
        preempt_enable();
        return r;
    case MOVING_MAKE: {
        struct moving_make m;
        struct moving_head h;
        struct view *view;
        char space[NAME_CAP], line[PATH_CAP];
        take(p, &m, a, sizeof m);
        take(p, &h, m.head, sizeof h);
        h.path[PATH_CAP - 1] = h.folder[PATH_CAP - 1] = 0;
        size_t size = text_size(p, m.args, 65536), windows = text_size(p, m.windows, 65536);
        if (p->view || !take_text(p, m.space, space, sizeof space)) return MOVE_FORBIDDEN;
        if (size == 65536 || windows == 65536) return MOVE_WRONG;
        preempt_disable();                      /* being stopped now would leave things behind */
        r = MOVE_WRONG;
        char *text = kmalloc(size + windows + 2), *names = text + size + 1;
        if (!text) r = MOVE_MEMORY;
        else if (!view_load(space, &view)) {
            user_open();
            memcpy(text, (const void *)m.args, size);
            memcpy(names, (const void *)m.windows, windows);
            user_shut();
            text[size] = names[windows] = 0;
            bool ok = true, second = false;
            for (const char *s = names; ok && *s; second = !second) {
                size_t n = 0;
                while (*s && *s != '\n') { if (n < PATH_CAP - 1) (second ? path : line)[n++] = *s; else ok = false; s++; }
                (second ? path : line)[n] = 0;
                if (*s) s++;
                if (ok && second) ok = is_window(line) && is_window(path) && view_window(view, line, path);
            }
            if (ok && !second) r = moving_make(&h, text, view); else kfree(view);
        }
        kfree(text);
        preempt_enable();
        return r;
    }
    case MOVING_OWN: return task_made(a) && take_path(p, b, path) && is_window(path) && fs_own(path, a);
    }
    broken("number");
}

static int free_call(struct program *p, uint32_t call, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e) {
    char path[PATH_CAP], folder[PATH_CAP], name[NAME_CAP];
    if (p->limits) return call == CALL_KILL || call == CALL_SCREEN_OPEN || call == CALL_SNAPSHOT ? 0 : call == CALL_MOVING ? MOVE_FORBIDDEN : call == CALL_LEND ? 1 : -1;
    switch (call) {
    case CALL_START: {                          /* path, arguments, folder, space or 0, how */
        size_t size = text_size(p, b, 65536);
        if (size == 65536 || !take_path(p, a, path) || !take_path(p, c, folder) || (d && !take_text(p, d, name, sizeof name))) return START_NO_SPACE;
        if (e & LAUNCH_ADMIN) return launch_asking(path, b, size, folder, d ? name : NULL, e);
        preempt_disable();                      /* being stopped now would leave things behind */
        char *args = kmalloc(size + 1);
        int pid = START_MEMORY;
        if (args) {
            user_open();
            memcpy(args, (const void *)b, size);
            user_shut();
            args[size] = 0;
            pid = program_launch(path, args, folder, d ? name : NULL, e & (LAUNCH_HERE | LAUNCH_ORDINARY));
            kfree(args);
        }
        preempt_enable();
        return pid;
    }
    case CALL_LEND: return (int)a == task_pid() || program_lend(a);
    case CALL_KILL: return rights_over(a) && task_kill(a);
    case CALL_PASSWORD: return admin_ask(NULL, false);
    case CALL_MOVING: return moving_call(p, a, b, c, d, e);
    case CALL_SNAPSHOT: {                       /* where its name goes: 16 bytes */
        char made_as[16] = "";
        need(p, a, sizeof made_as, true);
        int r = store_snapshot(made_as);
        give(p, a, made_as, sizeof made_as);
        return r;
    }
    case CALL_SHELL: {
        struct user_shell s;
        char line[LINE_CAP], in[PATH_CAP], out[PATH_CAP], terminal[sizeof p->terminal];
        int pids[MAX_STAGES] = { 0 };
        take(p, &s, a, sizeof s);
        need(p, s.folder, PATH_CAP, true);
        need(p, s.pids, sizeof pids, true);
        if (!take_text(p, s.line, line, sizeof line) || !take_path(p, s.folder, folder) || !take_path(p, s.out, out)
            || (s.in && !take_path(p, s.in, in)) || !take_text(p, s.terminal, terminal, sizeof terminal)) return START_NO_SPACE;
        for (const char *t = line; *t; t++) if ((uint8_t)*t < ' ') return START_NO_SPACE;
        if (!may_write(p, out, 0) || (s.in && !may(p, in, READ))) return START_FORBIDDEN;
        int number = program_shell(line, folder, s.in ? in : NULL, s.feeds, out, terminal, pids);
        if (number < 0) return number;
        give(p, s.folder, folder, strlen(folder) + 1);
        give(p, s.pids, pids, sizeof pids);
        return number;
    }
    case CALL_FEED: {                           /* number, data or 0, size */
        if (!b) return program_feed(a, NULL, 0);
        need(p, b, c, false);
        user_open();
        int r = program_feed(a, (const char *)b, c);
        user_shut();
        return r;
    }
    case CALL_SET_LAYOUT:
        if ((int)a >= 0 && keyboard_name(a)) keyboard_select(a);
        return 0;
    case CALL_REAL: {                           /* path, where to, size: its length; -1: it is hidden */
        if (!take_path(p, a, path)) return -1;
        const char *real = view_real(p->view, path, folder);
        return real ? (int)give_text(p, b, c, real) : -1;
    }
    }
    broken("number");
}

/* The buffer for the screen is lent to its owner, which draws there itself; see user_space_screen. */
static int screen_call(struct program *p, uint32_t call, uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    if (call == CALL_SCREEN_OPEN) {
        bool mine = screen_owner == task_pid();
        if (p->limits || (screen_owner && !mine)) return 0;
        if (mine) user_space_screen(p->space, NULL, 0);         /* the old one is given back */
        bool ok = screen_open(a, b);
        if ((ok || mine) && user_space_screen(p->space, draw_buffer, gfx_w * gfx_h * 4)) return ok;
        if (screen_owner == task_pid()) { user_space_screen(p->space, NULL, 0); screen_close(); }
        return 0;
    }
    if (screen_owner != task_pid() || !draw_buffer) return 0;
    switch (call) {
    case CALL_SCREEN_CLOSE:
        user_space_screen(p->space, NULL, 0);
        screen_close();
        return 0;
    case CALL_SCREEN_SHOW: {
        int x = a, y = b, w = c, h = d;
        if (x >= 0 && y >= 0 && w > 0 && h > 0 && x < gfx_w && y < gfx_h && w <= gfx_w - x && h <= gfx_h - y) screen_show(x, y, w, h);
        return 0;
    }
    case CALL_SCREEN_POINTER: screen_pointer(a); return 0;
    case CALL_POWEROFF: machine_off(); return 0;
    case CALL_SCREEN_EVENT: {
        struct screen_event e;
        need(p, a, sizeof e, true);
        if (!screen_event(&e)) return 0;
        give(p, a, &e, sizeof e);
        return 1;
    }
    case CALL_SCREEN_WAIT: return screen_wait(a, b < 1000000 ? b : 1000000);
    case CALL_CONSOLE_DRAW: {
        struct user_console at;
        take(p, &at, a, sizeof at);
        if (at.x <= -gfx_w || at.x >= gfx_w || at.y <= -gfx_h || at.y >= gfx_h) return 0;
        draw_clip(at.clip[0], at.clip[1], at.clip[2], at.clip[3]);
        console_draw(at.x, at.y, at.top, at.from, at.to);
        return 0;
    }
    case CALL_CONSOLE_PLACE: {
        struct user_place at;
        memset(&at, 0, sizeof at);
        at.place = console_place();
        at.positioned = console_positioned;
        give(p, a, &at, sizeof at);
        return 0;
    }
    case CALL_CONSOLE_SIZE: return console_resize(a, b);
    case CALL_CONSOLE_TEXT: {                   /* from, to, where to, size */
        need(p, c, d, true);
        user_open();
        int size = console_text(a, b, (char *)c, d);
        user_shut();
        return size;
    }
    case CALL_SHELL_FOLDER: return give_text(p, a, b, shell_folder());
    case CALL_PASTE: {                          /* keys, how many */
        if (b > 1u << 20) return 0;
        need(p, a, b * 4, false);
        preempt_disable();
        uint32_t *keys = kmalloc(b * 4 + 4);
        if (keys) {
            user_open();
            memcpy(keys, (const void *)a, b * 4);
            user_shut();
            input_paste(keys, b);               /* which frees them */
        }
        preempt_enable();
        return keys != NULL;
    }
    case CALL_TYPE: if ((int)a > 0 && a < 0x1000000) input_type(a); return 0;
    case CALL_ADMIN_NEXT: {
        struct admin_question q;
        memset(&q, 0, sizeof q);
        need(p, a, sizeof q, true);
        if (!desktop_runs() || !admin_next(&q)) return 0;
        give(p, a, &q, sizeof q);
        return 1;
    }
    case CALL_ADMIN_ANSWER: {                   /* number, password or 0, new one or 0 */
        char password[ADMIN_CAP], new[ADMIN_CAP];
        if (!desktop_runs()) return ADMIN_GONE;
        if (b && !take_text(p, b, password, sizeof password)) return ADMIN_WRONG;
        if (c && !take_text(p, c, new, sizeof new)) return ADMIN_SHORT;
        int r = admin_answer(a, b ? password : NULL, c ? new : NULL);
        memset(password, 0, sizeof password);
        memset(new, 0, sizeof new);
        return r;
    }
    }
    broken("number");
}

static uint32_t answer(struct frame *f, struct program *p) {
    uint32_t a = f->ebx, b = f->ecx, c = f->edx, d = f->esi, e = f->edi, r;
    if (f->eax >= CALL_MAY && f->eax <= CALL_RESIZE) return file_call(p, f->eax, a, b, c, d);
    if (f->eax >= CALL_NET_OPEN && f->eax <= CALL_NET_LOOKUP) return net_call(p, f->eax, a, b, c, d, e);
    if (f->eax >= CALL_START && f->eax < CALL_SCREEN_OPEN) return free_call(p, f->eax, a, b, c, d, e);
    if (f->eax >= CALL_SCREEN_OPEN && f->eax < CALLS) return screen_call(p, f->eax, a, b, c, d);
    switch (f->eax) {
    case CALL_EXIT: task_exit(a);
    case CALL_ABOUT: return about(p, a, b, c);
    case CALL_MEMORY: return user_space_grow(p->space, a);
    case CALL_MEMORY_STATS: {
        struct mem_stats m = memory_stats();
        give(p, a, &m, sizeof m);
        return 0;
    }
    case CALL_TIME: {
        uint64_t t = uptime_us() + (int64_t)(int32_t)p->shift * (1000000 / TIMER_HZ);
        f->edx = t >> 32;
        return t;
    }
    case CALL_CLOCK: return clock_epoch();
    case CALL_SLEEP: task_rest(a); return 0;
    case CALL_INTERRUPTED: return task_interrupted();
    case CALL_TASK: {                           /* slot, where to; with limits, there is only the program itself */
        struct task t;
        if (a >= MAX_TASKS || !task_info(a, &t) || (p->limits && t.pid != task_pid())) return 0;
        struct user_task about = { .pid = t.pid, .state = t.state, .cpu_ticks = t.cpu_ticks };
        strlcpy(about.name, t.name, sizeof about.name);
        give(p, b, &about, sizeof about);
        return 1;
    }
    case CALL_ALIVE: return task_awaited(a);
    case CALL_WAIT: return (int)a == task_pid() || task_wait(a);
    case CALL_STATUS: return task_exit_status(a);
    case CALL_RANDOM:
        need(p, a, b, true);
        user_open();
        random_bytes((void *)a, b);
        user_shut();
        return 0;
    case CALL_RANDOM_READY: return random_ready();
    case CALL_SYNC: return store_sync();
    case CALL_PRINT:
        need(p, a, b, false);
        user_open();
        if (p->err) stream_write(p->err, (const char *)a, b);
        else console_write((const char *)a, b);
        user_shut();
        return 0;
    case CALL_MOVE: console_move(a, b); return 0;
    case CALL_STYLE: console_style(a, b); return 0;
    case CALL_CLEAR: console_clear(); return 0;
    case CALL_SIZE: return console_columns() << 16 | console_rows();
    case CALL_LEAVE: console_leave(); return 0;
    case CALL_COLUMN: return console_column();
    case CALL_WRAP: console_wrap(); return 0;
    case CALL_RAW: if (has_keyboard()) keys_raw(a); return 0;
    case CALL_PASTING: return has_keyboard() && input_pasting();
    case CALL_RELEASE:                          /* from now on it is in the background, and has nothing to do with a pipe */
        preempt_disable();
        program_ended(p);
        task_release();
        preempt_enable();
        return 0;
    case CALL_FAR_SERVE: {                      /* the name of a folder in /far, whether it can be changed, for whom */
        char name[NAME_CAP], path[PATH_CAP];
        if (!take_text(p, a, name, sizeof name)) return 0;
        ksnprintf(path, sizeof path, "/far/%s", name);
        return limits_serves(p->limits, path) && far_serve(name, b, c);
    }
    case CALL_FAR_WANTED: return far_wanted();
    case CALL_FAR_NEXT: {                       /* where to; 0: only whether there is one */
        struct far_question q;
        if (!a) return far_next(NULL, false);
        need(p, a, sizeof q, true);
        if (!far_next(&q, true)) return 0;
        give(p, a, &q, sizeof q);
        return 1;
    }
    case CALL_FAR_DATA:                         /* the question's number, where to, size */
        need(p, b, c, true);
        return far_data(a, (char *)b, c);
    case CALL_FAR_REPLY: {                      /* the question's number, a struct far_answer, data or 0 */
        struct far_answer reply;
        take(p, &reply, b, sizeof reply);
        size_t size = c && !reply.error && reply.result > 0 ? reply.result : 0;
        if (size > FAR_LONGEST_LIST) return 0;
        need(p, c, size, false);
        preempt_disable();                      /* being stopped now would leave the data behind */
        char *data = size ? kmalloc(size) : NULL;
        if (size && !data) reply = (struct far_answer){ .error = 12 };
        if (data) {
            user_open();
            memcpy(data, (const void *)c, size);
            user_shut();
        }
        bool ok = far_reply(a, reply, data);
        preempt_enable();
        return ok;
    }
    case CALL_FAR_ERROR: {                      /* path: why it couldn't be used, or 0; -1: it isn't in a folder of far.c */
        char path[PATH_CAP], buf[PATH_CAP];
        const char *real = take_path(p, a, path) ? view_real(p->view, path, buf) : NULL;
        return real && far_is(real) ? far_last_error() : -1;
    }
    case CALL_HAS_KEYBOARD: return has_keyboard();
    case CALL_KEY_READY: return has_keyboard() && key_ready();
    case CALL_KEY:
        if (!has_keyboard()) { task_sleep(10); return 0; }
        raw_keys = true;
        return read_key();
    case CALL_LINE: {
        char line[LINE_CAP];
        need(p, a, sizeof line, true);
        if (!has_keyboard()) return LINE_EOF;
        r = read_line(line, sizeof line);
        if ((int)r >= 0) give(p, a, line, r);
        return r;
    }
    case CALL_LAYOUT: {                         /* the name of layout a; -1: the one in use */
        const char *name = keyboard_name(a);
        return name ? give_text(p, b, c, name) : ~0u;
    }
    case CALL_IN:
        need(p, a, b, true);
        if (!p->in) return 0;
        user_open();
        r = stream_read(p->in, (char *)a, b);
        user_shut();
        return r;
    case CALL_IN_READY: return p->in && stream_ready(p->in);
    case CALL_OUT:
        need(p, a, b, false);
        if (!p->out) return STREAM_CLOSED;
        user_open();
        r = stream_write(p->out, (const char *)a, b);
        user_shut();
        return r;
    case CALL_SPACE: {
        uint32_t total, left = fs_space(&total);
        give(p, a, &total, sizeof total);
        return left;
    }
    case CALL_MAY_NET: return limits_network(p->limits);
    case CALL_MAY_ADDRESS: return limits_address(p->limits, a);
    }
    broken("number");
}

void user_call(struct frame *f) {
    asm volatile("sti");                        /* from here on it is like any kernel task */
    f->eax = answer(f, task_program());
    asm volatile("cli");
}
