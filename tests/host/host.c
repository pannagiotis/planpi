/* Stands in for the Plan Π kernel, to run its Python as an ordinary process:
 *     python <file in the host's file system> [arguments]
 * Files opened by the program are in memory; /lib is loaded from root/lib. */
#include <dirent.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include "../program.h"

void planpi_strlcpy(char *d, const char *s, size_t cap) {
    size_t n = strlen(s);
    if (n >= cap) n = cap - 1;
    memmove(d, s, n);
    d[n] = 0;
}

volatile bool console_positioned;
void console_leave(void) { }
void keys_raw(bool on) { (void)on; }
void console_clear(void) { }
void console_move(int x, int y) { (void)x; (void)y; }
void console_style(int fg, int bg) { (void)fg; (void)bg; }
void console_write(const char *s, size_t n) { fwrite(s, 1, n, stdout); }
void kprintf(const char *fmt, ...) { va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap); }
void panic(const char *fmt, ...) { va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap); abort(); }
void *kmalloc(size_t n) { return malloc(n); }
void kfree(void *p) { free(p); }
struct mem_stats memory_stats(void) { return (struct mem_stats){ 16384, 8192, 0, 0 }; }
bool task_interrupted(void) { return false; }
static uint32_t *stack;
uint32_t task_stack_base(void) { return 0; }
void task_exit(int status) { fflush(stdout); _exit(status & 127); }
int task_exit_status(int pid) { (void)pid; return 0; }
int task_pid(void) { return 1; }
bool task_alive(int pid) { return pid == 1; }
bool task_wait(int pid) { (void)pid; return true; }
int program_launch(const char *path, const char *args, const char *folder, const char *space, int how) { (void)path; (void)args; (void)folder; (void)how; return space ? START_MISTAKE - 3 : START_MEMORY; }
bool program_lend(int pid) { (void)pid; return true; }
int program_shell(const char *line, char folder[PATH_CAP], const char *in, bool feeds, const char *out, const char *terminal, int pids[MAX_STAGES]) { (void)line; (void)feeds; (void)terminal; (void)folder; (void)in; (void)out; (void)pids; return START_MEMORY; }
int program_feed(int number, const char *data, size_t size) { (void)data; (void)size; return number == 3 ? 1 : -1; }
bool task_kill(int pid) { (void)pid; return false; }
void preempt_disable(void) { }
void preempt_enable(void) { }
bool task_info(int slot, struct task *t) { memset(t, 0, sizeof *t); return slot == 0; }
void task_sleep(uint32_t ms) { usleep(ms * 1000); }
uint64_t uptime_us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000ull + t.tv_nsec / 1000; }
uint32_t clock_epoch(void) { return time(NULL); }
uint32_t uptime_ticks(void) { return uptime_us() / 10000; }
void gc_collect_start(void) { }
void gc_collect_end(void) { }
void gc_helper_collect_regs_and_stack(void) { }
bool store_sync(void) { return true; }

void *task_program(void) { return NULL; }
int admin_ask(char *text, bool heap) { if (heap) free(text); return START_NOBODY; }
bool graphics_on(void) { return true; }
bool admin_next(struct admin_question *q) { static uint32_t n; if (++n % 3) return false; memset(q, 0, sizeof *q); q->number = n; strcpy(q->text, "/home/x.py"); return true; }
int admin_answer(uint32_t number, const char *password, const char *new) { (void)number; return password && strlen(password) >= ADMIN_CAP ? ADMIN_WRONG : new && strlen(new) < 6 ? ADMIN_SHORT : ADMIN_GONE; }

/* A network that answers something, sometimes. */
bool random_ready(void) { return true; }
uint32_t random_u32(void) { static uint32_t x = 12345; x ^= x << 13; x ^= x >> 17; return x ^= x << 5; }
void random_bytes(void *to, size_t size) { for (size_t i = 0; i < size; i++) ((uint8_t *)to)[i] = random_u32(); }
static bool sometimes(int n) { return random_u32() % n == 0; }
static int maybe(int good) { static const int bad[] = { NET_AGAIN, NET_BAD, NET_INVALID, NET_RESET, NET_NOT_CONNECTED, NET_TIMEOUT }; return sometimes(6) ? bad[random_u32() % 6] : good; }
int net_open(int kind) { (void)kind; return sometimes(20) ? NET_TOO_MANY : (int)(random_u32() % 40); }
int net_connect(int h, uint32_t ip, uint16_t port) { (void)h; (void)ip; (void)port; return maybe(0); }
int net_error(int h) { (void)h; return maybe(0); }
int net_bind(int h, uint32_t ip, uint16_t port) { return net_connect(h, ip, port); }
int net_listen(int h, int backlog) { (void)backlog; return net_error(h); }
int net_accept(int h) { (void)h; return maybe(7); }
int net_send(int h, const void *data, size_t size) { (void)h; int r = maybe(size ? 1 + random_u32() % size : 0); for (int i = 0; i < r; i++) (void)*((const volatile char *)data + i); return r; }
int net_send_to(int h, const void *data, size_t size, uint32_t ip, uint16_t port) { (void)ip; (void)port; return net_send(h, data, size); }
int net_receive(int h, void *buf, size_t size, bool keep, uint32_t *ip, uint16_t *port) {
    (void)h; (void)keep;
    int r = maybe(size ? random_u32() % (size + 1) : 0);
    if (r > 0) random_bytes(buf, r);
    *ip = random_u32(); *port = random_u32();
    return r;
}
int net_shutdown(int h) { return net_error(h); }
void net_close(int h) { (void)h; }
int net_ready(int h, int what) { (void)h; return sometimes(3) ? 0 : what; }
void net_wait(int h, int what, bool forever, uint32_t until) { (void)h; (void)what; (void)until; if (forever && sometimes(50)) task_exit(0); usleep(100); }
int net_address(int h, bool other, uint32_t *ip, uint16_t *port) { (void)h; (void)other; *ip = 0x0100007F; *port = 80; return maybe(0); }
int net_lookup(const char *name, uint32_t *ip) { (void)name; *ip = random_u32(); return sometimes(4) ? NET_NO_NAME : 0; }

/* graphics: drawn for real, into memory */
const char activity;
volatile int screen_owner = 1;
static uint32_t cells[SCREEN_W * SCREEN_H];
void console_draw(int x, int y, uint32_t top, uint32_t from, uint32_t to) { (void)top; for (int r = 0; r < SCREEN_H; r++) draw_cells(x, y + r * 16, cells + r * SCREEN_W, SCREEN_W, 5, from % 81, to % 81); }
struct console_place console_place(void) { return (struct console_place){ SCREEN_W, SCREEN_H, 0, 0 }; }
size_t console_text(uint32_t from, uint32_t to, char *out, size_t cap) { (void)from; (void)to; (void)out; (void)cap; return 0; }
const char *shell_folder(void) { return "/"; }
bool console_resize(int cols, int rows) { (void)cols; (void)rows; return false; }
int console_columns(void) { return SCREEN_W; }
int console_rows(void) { return SCREEN_H; }
void input_paste(uint32_t *keys, size_t n) { (void)n; kfree(keys); }
void input_type(int key) { (void)key; }
bool screen_open(int w, int h) {
    if (w < 640 || h < 480 || w > 2560 || h > 1600 || w % 8) return false;
    free(draw_buffer);
    draw_buffer = calloc(w * h, 4);
    gfx_w = w;
    gfx_h = h;
    draw_clip(0, 0, w, h);
    return true;
}
void screen_close(void) { }
void screen_show(int x, int y, int w, int h) { if (x < 0 || y < 0 || w < 1 || h < 1 || x + w > gfx_w || y + h > gfx_h) abort(); }
bool screen_event(struct screen_event *e) { static int n; *e = (struct screen_event){ n % 5, 1, 2, 3 }; return ++n % 3; }
void screen_pointer(int shape) { (void)shape; }
void machine_off(void) { }
bool screen_wait(uint32_t seen, uint32_t ms) { (void)seen; (void)ms; return true; }
void task_wake(const void *channel) { (void)channel; }
void task_wait_on(const void *channel) { (void)channel; task_exit(0); }     /* nothing can ever change */
void task_wait_until(const void *channel, uint32_t tick) { (void)channel; (void)tick; usleep(1000); }
int read_key(void) { int c = getchar(); return c < 0 ? 4 : c; }
bool key_ready(void) { return true; }
bool has_keyboard(void) { return true; }
const char *keyboard_name(int i) { return i < 1 ? "us" : i == 1 ? "gr" : NULL; }
void keyboard_select(int i) { (void)i; }
int edit_line(char *buf, size_t cap, const struct line_hooks *hooks) { (void)hooks; return read_line(buf, cap); }
int read_line(char *buf, size_t cap) {
    if (!fgets(buf, cap, stdin)) return LINE_EOF;
    size_t n = strlen(buf);
    if (n && buf[n - 1] == '\n') buf[--n] = 0;
    return n;
}
static void load(const char *from, const char *to) {
    struct stat st;
    if (stat(from, &st)) { perror(from); exit(1); }
    if (S_ISDIR(st.st_mode)) {
        if (*to) fs_mkdir(to);
        DIR *d = opendir(from);
        for (struct dirent *e; (e = readdir(d));) {
            char a[1024], b[1024];
            if (e->d_name[0] == '.') continue;
            snprintf(a, sizeof a, "%s/%s", from, e->d_name);
            snprintf(b, sizeof b, "%s/%s", to, e->d_name);
            load(a, b);
        }
        closedir(d);
        return;
    }
    char *data = malloc(st.st_size + 1);
    FILE *f = fopen(from, "rb");
    size_t n = fread(data, 1, st.st_size, f);
    fclose(f);
    if (!fs_write(to, data, n, false)) { fprintf(stderr, "cannot load %s\n", from); exit(1); }
    free(data);
}

static void *run(void *program) { extern void program_main(void *); program_main(program); return NULL; }

int main(int argc, char **argv) {
    const char *root = getenv("PLANPI_ROOT");
    load(root ? root : "root", "");
    char args[LINE_CAP] = "";
    for (int i = 2; i < argc; i++) { strcat(args, argv[i]); strcat(args, " "); }
    load(argv[1], "/main.py");
    /* PLANPI_IN=file, PLANPI_OUT=1: through streams, as in a pipeline */
    const char *in = getenv("PLANPI_IN");
    if (in) load(in, "/in");
    static struct program p = { .path = "/main.py", .cwd = "/" };
    p.args = args;
    p.in = in ? stream_from_file("/in") : NULL;
    p.out = getenv("PLANPI_OUT") ? stream_to_file("/out", false) : NULL;
    pthread_attr_t a;
    pthread_t t;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 64 << 20);
    pthread_create(&t, &a, run, &p);
    pthread_join(t, NULL);
}

const char *__asan_default_options(void) {
    /* MicroPython measures the stack, so its variables have to be there. Nothing frees objects.
     * Memory starts as zeros, as with MicroPython's own allocator. */
    return "detect_leaks=0:allocator_may_return_null=1:detect_stack_use_after_return=0:max_allocation_size_mb=16"
        ":max_malloc_fill_size=268435456:malloc_fill_byte=0";
}
uint32_t task_stack_size(void) { return 0; }

/* far.c: there are no folders of other computers, but whoever serves one gets odd questions */
bool far_is(const char *path) { (void)path; return false; }
void far_top(const char *path, char out[PATH_CAP]) { (void)path; out[0] = 0; }
int far_error(const char *path) { (void)path; return sometimes(500) ? FAR_LOST : 0; }
bool far_serve(const char *name, bool writable, int only) { return strlen(name) + writable + only && !sometimes(4); }
bool far_wanted(void) { return !sometimes(3); }
int far_about(const char *path) { return (int)strlen(path) - 3; }
bool far_resize(const char *path, size_t size) { return strlen(path) + size && !sometimes(2); }
bool far_data(int id, char *to, size_t size) { memset(to, id, size); return !sometimes(4); }
bool far_next(struct far_question *q, bool take) {
    static int id;
    if (sometimes(3)) return false;
    if (take) {
        *q = (struct far_question){ .id = ++id, .kind = random_u32() % 12, .offset = (uint32_t)random_u32() * 2, .size = (uint32_t)random_u32() * 2 };
        if (sometimes(2)) memset(q->path, 'a', PATH_CAP - 1);
        if (sometimes(2)) memset(q->to, 'b', PATH_CAP - 1);
        if (sometimes(2)) q->size %= 300000;
    }
    return true;
}
bool far_reply(int id, struct far_answer a, char *data) {
    unsigned sum = 0;                           /* the checker looks whether all of it is there */
    for (int i = 0; data && !a.error && i < a.result; i++) sum += data[i];
    return id + sum != 0;
}
void program_release(void) { }
