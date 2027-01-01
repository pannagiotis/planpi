/* The kernel's functions that the Python library uses, for a program in user mode: most just ask
 * the kernel, which refuses those that a program with limits may never use. */
#include "../program.h"
#include "calls.h"

static uint64_t call64(uint32_t n, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e) {
    uint32_t high;
    asm volatile("int $49" : "+a"(n), "=d"(high) : "b"(a), "c"(b), "1"(c), "S"(d), "D"(e) : "memory", "cc");
    return (uint64_t)high << 32 | n;
}
static int call32(uint32_t n, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e) { return call64(n, a, b, c, d, e); }
#define SELECT(n, a, b, c, d, e, ...) call32(n, (uint32_t)(a), (uint32_t)(b), (uint32_t)(c), (uint32_t)(d), (uint32_t)(e))
#define call(...) SELECT(__VA_ARGS__, 0, 0, 0, 0, 0, 0)

/* ---- the start ---- */
extern struct program *program;
void program_main(void *program);
void mp_sched_keyboard_interrupt(void);
extern char code_size[], data_size[], memory_size[];
void user_start(void), on_interrupt(void), on_arrival(void);

__attribute__((section(".header"), used)) static const struct user_header header = {
    USER_MAGIC, (uint32_t)user_start, (uint32_t)on_interrupt, (uint32_t)on_arrival, (uint32_t)code_size,
    (uint32_t)data_size, (uint32_t)memory_size  /* numbers that the linker knows */
};

/* The kernel lets this seem to be called anywhere in the program: nothing may change by it. */
#define CALLED_ANYWHERE(name, function) asm(".text\n.global " name "\n" name ":\n" \
    "    pushf\n    pusha\n    mov %esp, %ebp\n    sub $528, %esp\n    and $-16, %esp\n    fxsave (%esp)\n    cld\n" \
    "    call " function "\n" \
    "    fxrstor (%esp)\n    mov %ebp, %esp\n    popa\n    popf\n    ret\n")
CALLED_ANYWHERE("on_interrupt", "interrupted");
CALLED_ANYWHERE("on_arrival", "arrived");
__attribute__((used)) void interrupted(void) { if (program && program->ready) mp_sched_keyboard_interrupt(); }

static int own_pid;
void program_arrived(void);

#define SOMETHING(type) ((type *)1)             /* the kernel has the real one */
void user_start(void) {
    static struct program p;
    size_t size = call(CALL_ABOUT, ABOUT_ARGS, 0, 0) + 1;
    call(CALL_ABOUT, ABOUT_PATH, p.path, sizeof p.path);
    call(CALL_ABOUT, ABOUT_FOLDER, p.cwd, sizeof p.cwd);
    if (!(p.args = kmalloc(size))) task_exit(1);
    call(CALL_ABOUT, ABOUT_ARGS, p.args, size);
    if (call(CALL_ABOUT, ABOUT_IN)) p.in = SOMETHING(struct stream);
    if (call(CALL_ABOUT, ABOUT_OUT)) p.out = SOMETHING(struct stream);
    p.admin = call(CALL_ABOUT, ABOUT_ADMIN);
    p.heap_most = call(CALL_ABOUT, ABOUT_MEMORY) - (4u << 20);     /* the rest is for what else needs some */
    if (call(CALL_ABOUT, ABOUT_LIMITED)) p.limits = SOMETHING(struct limits);
    program_main(&p);
}

/* It was written down in the middle of something, on this machine or another, and goes on here: what it has noted
 * about the place where it was is no longer right. */
__attribute__((used)) void arrived(void) {
    own_pid = 0;
    if (!program) return;
    program->in = program->out = program->err = NULL;
    program->admin = false;
    program->limits = SOMETHING(struct limits);
    program_arrived();
}

/* ---- memory, tasks, time ---- */
bool heap_more(void *at, uint32_t pages) { return (void *)call(CALL_MEMORY, pages) == at; }
struct mem_stats memory_stats(void) { struct mem_stats m; call(CALL_MEMORY_STATS, &m); return m; }
void preempt_disable(void) { }                  /* there is nothing else in this memory */
void preempt_enable(void) { }
void task_exit(int status) { for (;;) call(CALL_EXIT, status); }
uint32_t task_stack_base(void) { return USER_STACK - USER_STACK_SIZE; }
uint32_t task_stack_size(void) { return USER_STACK_SIZE; }
bool task_interrupted(void) { return call(CALL_INTERRUPTED); }
void task_sleep(uint32_t ms) { call(CALL_SLEEP, ms); }
bool task_alive(int pid) { return call(CALL_ALIVE, pid); }
bool task_wait(int pid) { return call(CALL_WAIT, pid); }
int task_exit_status(int pid) { return call(CALL_STATUS, pid); }
bool task_kill(int pid) { return call(CALL_KILL, pid); }
bool task_info(int slot, struct task *t) {
    struct user_task about;
    if (!call(CALL_TASK, slot, &about)) return false;
    *t = (struct task){ .pid = about.pid, .state = about.state, .cpu_ticks = about.cpu_ticks };
    strlcpy(t->name, about.name, sizeof t->name);
    return true;
}
int task_pid(void) {
    return own_pid ? own_pid : (own_pid = call(CALL_ABOUT, ABOUT_PID, 0, 0));
}

/* ---- starting others ---- */
int program_launch(const char *path, const char *args, const char *folder, const char *space, int how) { return call(CALL_START, path, args, folder, space, how); }
bool program_lend(int pid) { return call(CALL_LEND, pid); }
int program_shell(const char *line, char folder[PATH_CAP], const char *in, bool feeds, const char *out, const char *terminal, int pids[MAX_STAGES]) {
    struct user_shell s = { (uint32_t)line, (uint32_t)folder, (uint32_t)in, feeds, (uint32_t)out, (uint32_t)terminal, (uint32_t)pids };
    return call(CALL_SHELL, &s);
}
int program_feed(int number, const char *data, size_t size) { return call(CALL_FEED, number, data, size); }

/* ---- time and chance ---- */
uint64_t uptime_us(void) { return call64(CALL_TIME, 0, 0, 0, 0, 0); }
uint32_t uptime_ticks(void) {                   /* without a division of 64 bits */
    uint64_t t = uptime_us() >> 4;              /* a tick is 625 * 16 microseconds */
    uint32_t high = t >> 32, low = t, r = high % 625;
    asm("divl %2" : "+a"(low), "+d"(r) : "r"(625u));
    return low;
}
uint32_t clock_epoch(void) { return call(CALL_CLOCK); }
void random_bytes(void *to, size_t size) { call(CALL_RANDOM, to, size); }
uint32_t random_u32(void) { uint32_t v; random_bytes(&v, sizeof v); return v; }
bool random_ready(void) { return call(CALL_RANDOM_READY); }
bool store_sync(void) { return call(CALL_SYNC); }
int moving(int what, uint32_t a, uint32_t b, uint32_t c, uint32_t d) { return call(CALL_MOVING, what, a, b, c, d); }
int store_snapshot(char name[16]) { return call(CALL_SNAPSHOT, name); }

/* ---- the console ---- */
volatile bool console_positioned;               /* as console_place() has found it */
void console_write(const char *s, size_t n) { call(CALL_PRINT, s, n); }
void console_move(int x, int y) { call(CALL_MOVE, x, y); }
void console_style(int fg, int bg) { call(CALL_STYLE, fg, bg); }
void console_clear(void) { call(CALL_CLEAR); }
void console_leave(void) { call(CALL_LEAVE); }
void console_wrap(void) { call(CALL_WRAP); }
int console_column(void) { return call(CALL_COLUMN); }
void kputc(char c) { console_write(&c, 1); }
int console_columns(void) { return call(CALL_SIZE) >> 16; }
int console_rows(void) { return call(CALL_SIZE) & 0xFFFF; }
void kprintf(const char *fmt, ...) {
    char text[512];
    va_list ap;
    va_start(ap, fmt);
    kvsnprintf(text, sizeof text, fmt, ap);
    va_end(ap);
    console_write(text, strlen(text));
}
void keys_raw(bool on) { call(CALL_RAW, on); }
bool input_pasting(void) { return call(CALL_PASTING); }
bool has_keyboard(void) { return call(CALL_HAS_KEYBOARD); }
bool key_ready(void) { return call(CALL_KEY_READY); }
int read_key(void) { return call(CALL_KEY); }
int read_line(char *buf, size_t cap) { return cap < LINE_CAP ? LINE_EOF : call(CALL_LINE, buf); }
const char *keyboard_name(int layout) {
    static char name[NAME_CAP];
    return call(CALL_LAYOUT, layout, name, sizeof name) < 0 ? NULL : name;
}
void keyboard_select(int layout) { call(CALL_SET_LAYOUT, layout); }
int stream_read(struct stream *s, char *buf, size_t size) { (void)s; return call(CALL_IN, buf, size); }
bool stream_ready(struct stream *s) { (void)s; return call(CALL_IN_READY); }
enum stream_result stream_write(struct stream *s, const char *data, size_t size) { (void)s; return call(CALL_OUT, data, size); }

/* ---- files ---- */
bool limits_allow(const struct limits *l, bool own, const char *path, int what) { (void)l; (void)own; return call(CALL_MAY, path, what); }
bool limits_makes_owned(const struct limits *l, const char *path) { (void)l; return call(CALL_OWNS, path); }
bool limits_network(const struct limits *l) { (void)l; return call(CALL_MAY_NET); }
bool limits_address(const struct limits *l, uint32_t ip) { (void)l; return call(CALL_MAY_ADDRESS, ip); }
int fs_stat(const char *path) { return call(CALL_STAT, path); }
uint32_t fs_mtime(const char *path) { return call(CALL_MTIME, path); }
uint32_t fs_changes(const char *path) { return call(CALL_CHANGES, path); }
int fs_owner(const char *path) { return call(CALL_OWNER, path); }
void fs_wait(const char *path, uint32_t seen, bool forever, uint32_t until) { call(CALL_CHANGE_WAIT, path, seen, forever, until); }
int fs_read_at(const char *path, size_t offset, char *buf, size_t size) { return call(CALL_READ, path, offset, buf, size); }
char *fs_list(const char *path) {
    for (int cap = 1024;;) {
        char *names = kmalloc(cap);
        int size = names ? call(CALL_LIST, path, names, cap) : -1;
        if (size >= 0 && size <= cap) return names;
        kfree(names);
        if (size < 0) return NULL;
        cap = size + 256;
    }
}
bool fs_resize(const char *path, size_t size) { return call(CALL_RESIZE, path, size); }
bool fs_write(const char *path, const char *data, size_t size, bool append) { return call(CALL_WRITE, path, data, size, append); }
void fs_finish(const char *path) { call(CALL_FINISH, path); }
bool fs_write_at(const char *path, size_t offset, const char *data, size_t size) { return call(CALL_WRITE_AT, path, offset, data, size); }
int fs_replace(const char *path, const char *old, size_t old_size, const char *data, size_t size) {
    uint32_t with[2] = { (uint32_t)data, size };
    return call(CALL_REPLACE, path, old, old_size, with);
}
int fs_create(const char *path) { return call(CALL_CREATE, path); }
int fs_take(const char *path, char *buf, size_t cap) { return call(CALL_TAKE, path, buf, cap); }
bool fs_mkdir(const char *path) { return call(CALL_MKDIR, path); }
bool fs_mkdir_owned(const char *path, int owner) { (void)owner; return fs_mkdir(path); }
bool fs_remove(const char *path) { return call(CALL_REMOVE, path); }
bool fs_remove_empty(const char *path) { return call(CALL_REMOVE_EMPTY, path); }
bool fs_rename(const char *from, const char *to) { return call(CALL_RENAME, from, to); }
uint32_t fs_space(uint32_t *total) { return call(CALL_SPACE, total); }

/* ---- far.c ---- */
bool far_serve(const char *name, bool writable, int only) { return call(CALL_FAR_SERVE, name, writable, only); }
bool far_wanted(void) { return call(CALL_FAR_WANTED); }
int far_about(const char *path) { return call(CALL_FAR_ABOUT, path); }
bool far_next(struct far_question *out, bool take) { return call(CALL_FAR_NEXT, take ? out : NULL); }
bool far_data(int id, char *to, size_t size) { return call(CALL_FAR_DATA, id, to, size); }
bool far_resize(const char *path, size_t size) { return call(CALL_FAR_RESIZE, path, size); }
bool far_reply(int id, struct far_answer a, char *data) { return call(CALL_FAR_REPLY, id, &a, data); }     /* data stays the program's */
int far_error(const char *path) { int e = call(CALL_FAR_ERROR, path); return e > 0 ? e : 0; }
bool far_is(const char *path) { return (int)call(CALL_FAR_ERROR, path) >= 0; }
void program_release(void) { program->in = program->out = program->err = NULL; call(CALL_RELEASE); }

/* ---- the network ---- */
int net_open(int kind) { return call(CALL_NET_OPEN, kind); }
int net_connect(int h, uint32_t ip, uint16_t port) { return call(CALL_NET_CONNECT, h, ip, port); }
int net_error(int h) { return call(CALL_NET_ERROR, h); }
int net_bind(int h, uint32_t ip, uint16_t port) { return call(CALL_NET_BIND, h, ip, port); }
int net_listen(int h, int backlog) { return call(CALL_NET_LISTEN, h, backlog); }
int net_accept(int h) { return call(CALL_NET_ACCEPT, h); }
int net_send(int h, const void *data, size_t size) { return call(CALL_NET_SEND, h, data, size); }
int net_send_to(int h, const void *data, size_t size, uint32_t ip, uint16_t port) { return call(CALL_NET_SEND_TO, h, data, size, ip, port); }
int net_receive(int h, void *buf, size_t size, bool keep, uint32_t *ip, uint16_t *port) {
    uint32_t from[2] = { 0, 0 };
    int r = call(CALL_NET_RECEIVE, h, buf, size, keep, from);
    *ip = from[0];
    *port = from[1];
    return r;
}
int net_shutdown(int h) { return call(CALL_NET_SHUTDOWN, h); }
void net_close(int h) { call(CALL_NET_CLOSE, h); }
int net_ready(int h, int what) { return call(CALL_NET_READY, h, what); }
void net_wait(int h, int what, bool forever, uint32_t until) { call(CALL_NET_WAIT, h, what, forever, until); }
int net_address(int h, bool other, uint32_t *ip, uint16_t *port) {
    uint32_t at[2] = { 0, 0 };
    int r = call(CALL_NET_ADDRESS, h, other, at);
    *ip = at[0];
    *port = at[1];
    return r;
}
int net_lookup(const char *name, uint32_t *ip) {
    uint32_t found = 0;
    int r = call(CALL_NET_LOOKUP, name, &found);
    if (!r) *ip = found;
    return r;
}

/* ---- the space: the kernel applies it, so that here all names stay as they are ---- */
#define SAME(type, name, parameters, ...) type view_##name parameters { (void)v; return fs_##name(__VA_ARGS__); }
#define V const struct view *v, const char *path
SAME(int, stat, (V), path)
SAME(uint32_t, changes, (V), path)
SAME(void, wait, (V, uint32_t seen, bool forever, uint32_t until), path, seen, forever, until)
SAME(char *, list, (V), path)
SAME(uint32_t, mtime, (V), path)
SAME(int, owner, (V), path)
SAME(int, read_at, (V, size_t offset, char *to, size_t size), path, offset, to, size)
SAME(bool, write, (V, const char *data, size_t size, bool append), path, data, size, append)
SAME(bool, write_at, (V, size_t offset, const char *data, size_t size), path, offset, data, size)
SAME(int, replace, (V, const char *old, size_t old_size, const char *data, size_t size), path, old, old_size, data, size)
SAME(int, create, (V), path)
SAME(int, take, (V, char *to, size_t cap), path, to, cap)
SAME(bool, mkdir, (V), path)
SAME(bool, mkdir_owned, (V, int owner), path, owner)
SAME(bool, remove, (V), path)
SAME(bool, remove_empty, (V), path)
SAME(bool, rename, (V, const char *to), path, to)
bool view_may(V, int what) { (void)v; (void)path; (void)what; return true; }
const char *view_name(const struct view *v) {
    static char name[NAME_CAP];
    (void)v;
    call(CALL_ABOUT, ABOUT_SPACE, name, sizeof name);
    return name[0] ? name : NULL;
}
const char *view_real(const struct view *v, const char *path, char buf[PATH_CAP]) {
    (void)v;
    if (program->limits) return path;           /* it needn't know more */
    int size = call(CALL_REAL, path, buf, PATH_CAP);
    return size < 0 || size >= PATH_CAP ? NULL : buf;
}

/* ---- the screen: its owner draws into the kernel's buffer itself, with draw.c ---- */
volatile int screen_owner;
bool screen_open(int w, int h) {
    if (!call(CALL_SCREEN_OPEN, w, h)) return false;
    if (draw_buffer && gfx_w == w && gfx_h == h) return true;
    draw_buffer = (uint32_t *)USER_SCREEN;
    screen_owner = task_pid();
    gfx_w = w;
    gfx_h = h;
    draw_clip(0, 0, w, h);
    return true;
}
void screen_close(void) {
    draw_buffer = NULL;
    screen_owner = 0;
    call(CALL_SCREEN_CLOSE);
}
void screen_show(int x, int y, int w, int h) { call(CALL_SCREEN_SHOW, x, y, w, h); }
void machine_off(void) { call(CALL_POWEROFF); }
void screen_pointer(int shape) { call(CALL_SCREEN_POINTER, shape); }
bool screen_event(struct screen_event *e) { return call(CALL_SCREEN_EVENT, e); }
bool screen_wait(uint32_t files_seen, uint32_t ms) { return call(CALL_SCREEN_WAIT, files_seen, ms); }
void console_draw(int x, int y, uint32_t top, uint32_t from, uint32_t to) {
    struct user_console at = { x, y, top, from, to, { 0 } };
    draw_clipped(at.clip);
    call(CALL_CONSOLE_DRAW, &at);
}
struct console_place console_place(void) {
    struct user_place at = { 0 };
    call(CALL_CONSOLE_PLACE, &at);
    console_positioned = at.positioned;
    return at.place;
}
bool console_resize(int cols, int rows) {
    console_place();                            /* whether a program moves the cursor */
    return call(CALL_CONSOLE_SIZE, cols, rows);
}
size_t console_text(uint32_t from, uint32_t to, char *out, size_t cap) { return call(CALL_CONSOLE_TEXT, from, to, out, cap); }
const char *shell_folder(void) {
    static char path[PATH_CAP];
    call(CALL_SHELL_FOLDER, path, sizeof path);
    return path;
}
void input_type(int key) { call(CALL_TYPE, key); }
void input_paste(uint32_t *keys, size_t n) { call(CALL_PASTE, keys, n); kfree(keys); }

/* ---- the administrator ---- */
int admin_ask(char *text, bool heap) { (void)text; (void)heap; return call(CALL_PASSWORD); }
bool graphics_on(void) { return call(CALL_ABOUT, ABOUT_GRAPHICS); }
bool admin_next(struct admin_question *out) { return call(CALL_ADMIN_NEXT, out); }
int admin_answer(uint32_t number, const char *password, const char *new) { return call(CALL_ADMIN_ANSWER, number, password, new); }
