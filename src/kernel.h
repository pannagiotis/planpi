#pragma once
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define PLANPI_VERSION "0.50"
#define PAGE_SIZE 4096u
#define TIMER_HZ 100u

/* ---- port I/O and interrupt flag ---- */
static inline void outb(uint16_t port, uint8_t v) { asm volatile("outb %0, %1" :: "a"(v), "Nd"(port)); }
static inline void outw(uint16_t port, uint16_t v) { asm volatile("outw %0, %1" :: "a"(v), "Nd"(port)); }
static inline void outl(uint16_t port, uint32_t v) { asm volatile("outl %0, %1" :: "a"(v), "Nd"(port)); }
static inline uint16_t inw(uint16_t port) { uint16_t v; asm volatile("inw %1, %0" : "=a"(v) : "Nd"(port)); return v; }
static inline uint32_t inl(uint16_t port) { uint32_t v; asm volatile("inl %1, %0" : "=a"(v) : "Nd"(port)); return v; }
static inline uint8_t inb(uint16_t port) { uint8_t v; asm volatile("inb %1, %0" : "=a"(v) : "Nd"(port)); return v; }

/* The kernel is single-CPU, so disabling interrupts is the only lock needed. */
static inline uint32_t irq_save(void) { uint32_t f; asm volatile("pushf; pop %0; cli" : "=r"(f) :: "memory"); return f; }
static inline void irq_restore(uint32_t f) { asm volatile("push %0; popf" :: "r"(f) : "memory", "cc"); }

/* ---- string.c ---- */
void *memset(void *d, int c, size_t n);
void *memcpy(void *d, const void *s, size_t n);
void *memmove(void *d, const void *s, size_t n);
int memcmp(const void *a, const void *b, size_t n);
size_t strlen(const char *s);
int strcmp(const char *a, const char *b);
void strlcpy(char *d, const char *s, size_t cap);
/* Supports %s %c %d %u %x %p %% with '-', '0' and a width. */
int kvsnprintf(char *buf, size_t cap, const char *fmt, va_list ap);
__attribute__((format(printf, 3, 4))) int ksnprintf(char *buf, size_t cap, const char *fmt, ...);

/* ---- console.c: VGA text screen mirrored to COM1 ---- */
enum { GREY = 7, GREEN = 10, CYAN = 11, RED = 12, YELLOW = 14, WHITE = 15 };
void console_init(void);
#define SCREEN_W 80                          /* of the text screen; the window can have another size */
#define SCREEN_H 24                          /* below the status bar */
const char *shell_folder(void);              /* where the shell is */
int console_columns(void);                   /* as it is now */
int console_rows(void);
bool console_resize(int cols, int rows);
void console_free(void);
void console_clear(void);
void console_move(int x, int y);             /* these two also drive a serial terminal */
void console_style(int fg, int bg);
void console_color(uint8_t color);
void console_hide(bool hide);                /* keep the text in memory only, while graphics are on */
extern volatile uint32_t console_changes;    /* counts */
struct console_place { int cols, rows, past; uint32_t first; };
struct console_place console_place(void);    /* see console_draw */
void console_draw(int x, int y, uint32_t top, uint32_t from, uint32_t to);  /* into the graphics buffer, with the text in between marked */
size_t console_text(uint32_t from, uint32_t to, char *out, size_t cap);
void console_label(const char *layout);      /* at the right end of the status bar */
const uint8_t *font_glyph(uint32_t code);    /* 16 rows of 8 pixels */
int console_column(void);                    /* where the line is, which may have begun some rows above */
void console_leave(void);                    /* after an error in a program that moved the cursor around */
void console_wrap(void);                     /* goes on in the next row, with the same line */
void console_status(const char *text);
extern volatile bool console_positioned;      /* a program has moved the cursor around */
void kputc(char c);
void console_write(const char *s, size_t n); /* understands UTF-8 and ANSI escapes */
__attribute__((format(printf, 1, 2))) void kprintf(const char *fmt, ...);

/* ---- interrupts.c ---- */
#define VEC_IRQ0 32
#define VEC_YIELD 48
#define VEC_SYSTEM 49

struct frame {
    uint32_t es, ds;
    uint32_t edi, esi, ebp, esp_unused, ebx, edx, ecx, eax;
    uint32_t vector, error;
    uint32_t eip, cs, eflags;
};

void interrupts_init(void);
void interrupts_stack(uint32_t top);         /* for the task that runs, when it comes from user mode */
void irq_install(int irq, void (*handler)(void));
__attribute__((noreturn, format(printf, 1, 2))) void panic(const char *fmt, ...);

/* ---- input.c: PS/2 keyboard and serial input ---- */
void input_init(void);
#define LINE_CAP 1024
extern volatile int foreground;              /* pid that owns the keyboard, 0 = shell */
extern volatile bool shell_waits, shell_stopped;     /* the shell's own command waits, and Ctrl-C came: until the next line */
enum { LINE_INTERRUPTED = -1, LINE_EOF = -2 };
int read_line(char *buf, size_t cap);        /* length, or one of the above */

/* What the shell adds to typing a line (line.c). */
#define CTRL(letter) ((letter) & 0x1F)
struct line_hooks {
    const char *(*recall)(int age);             /* 1: the last line; NULL if there is none */
    bool (*complete)(const char *line, size_t pos, char *add);  /* NAME_CAP + 2 characters */
    bool (*list)(const char *line, size_t pos); /* shows all that would fit, if anything */
    void (*prompt)(void);
    const int *indent;                          /* the line starts with so many spaces; or NULL */
};
int edit_line(char *buf, size_t cap, const struct line_hooks *hooks);
void keys_raw(bool on);                      /* sets it */
extern volatile bool raw_keys;               /* Ctrl-C is an ordinary key; Ctrl-\ still stops */
/* Keys are Unicode characters, control characters, or one of these. */
enum { KEY_UP = 0x200000, KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_HOME, KEY_END, KEY_PGUP, KEY_PGDN,
       KEY_DELETE, KEY_INSERT, KEY_F1, KEY_F11 = KEY_F1 + 10,
       KEY_RESIZED,                          /* no key: the window has another size, for a program that moves the cursor */
       KEY_MENU,                             /* the one with a menu on it, or Shift+F10; only for the owner of the screen */
       KEY_SHIFT = 0x400000, KEY_CTRL = 0x800000,
       /* Only for the owner of the screen: Ctrl with H, I, J or M, which are Backspace, Tab
        * and Enter for others, Alt+F4, Alt+Tab (also for Super+Tab), KEY_ALT alone when Alt
        * or Super is let go after it, Super with a letter, digit, arrow or Enter, and KEY_SUPER alone. */
       KEY_ALT = 0x1000000, KEY_SUPER = 0x2000000 };
#define MAX_STAGES 8
extern volatile int lent;                    /* pid that is about to get the keyboard */
extern volatile int pipeline[MAX_STAGES];    /* pids that Ctrl-C reaches besides the foreground */
void input_push(int key);
int read_key(void);                          /* blocks; 0 if interrupted */
bool key_ready(void);
void input_paste(uint32_t *keys, size_t n);  /* typed after everything else; it is freed later */
bool input_pasting(void);
void input_type(int key);                    /* as if typed at the text console */
uint32_t clock_epoch(void);                  /* seconds since 1970, from the battery clock */

/* ---- keyboard.c: layouts, and the settings file ---- */
void keyboard_init(void);
void keyboard_update(void);
void keyboard_select(int layout);
const char *keyboard_name(int layout);
uint32_t keyboard_mods(void);                /* KEY_SHIFT and KEY_CTRL, if held down */
bool setting(const char *name, char *out, size_t cap);
uint32_t utf8_next(const char **s, const char *end);
int utf8_put(uint32_t c, char out[4]);
size_t utf8_length(const char *s, size_t bytes);    /* in characters */

/* ---- memory.c ---- */
struct mem_stats { uint32_t total_pages, free_pages, heap_used, heap_size; };
void memory_init(uint32_t multiboot_info);
#define HEAP_BASE 0xC0000000u                /* below: RAM, up to 2 GiB, and then the running program; above: devices */
#define HEAP_MAX  (512u << 20)
void *kmalloc(size_t n); /* 16-byte aligned; NULL when out of memory */
void kfree(void *p);
struct mem_stats memory_stats(void);
char *pages_take(uint32_t count, bool must); /* in one piece, at the start of a page; NULL if there are none to spare */
void pages_give(void *at, uint32_t count);
bool memory_map_device(uint32_t at, size_t size); /* at the same address */

/* Memory of a program: page tables of its own for these addresses. The rest of
 * memory is there as well, but the processor lets only the kernel use it. */
#define USER_BASE  0x80000000u               /* code, which all share */
#define USER_DATA  0x80400000u
#define USER_HEAP  0x80800000u
#define USER_HEAP_END 0xBC000000u            /* 952 MiB; without "memory:" in its limits a program gets USER_USUAL, or an eighth of the RAM */
#define USER_USUAL (48u << 20)
#define USER_STACK 0xBC400000u               /* its top; nothing is mapped below or above it */
#define USER_STACK_SIZE (1u << 20)           /* scripts of pages need more than Python */
#define USER_SCREEN 0xBC400000u              /* the buffer for the screen, if it owns that */
#define USER_END   0xC0000000u
struct user_space;
struct user_space *user_space_new(size_t most); /* most: bytes of heap. NULL if out of memory */
void user_space_free(struct user_space *s);
void user_space_use(struct user_space *s);   /* NULL: none */
uint32_t user_space_grow(struct user_space *s, uint32_t pages); /* more heap: its address, or 0 */
bool user_space_stack(struct user_space *s, uint32_t at); /* one more page for the stack */
bool user_space_screen(struct user_space *s, const void *from, size_t size);
bool user_range(struct user_space *s, uint32_t at, size_t size, bool write); /* is all of it the program's? */
size_t user_space_size(const struct user_space *s); /* bytes of heap */
uint32_t user_space_lowest(struct user_space *s); /* where its stack begins now */
bool user_space_copy(struct user_space *s, uint32_t at, char *data, size_t size, bool write); /* data: the current program's; at: variables, heap or stack */
void user_open(void);                        /* the kernel may touch the program's memory, */
void user_shut(void);                        /* and no longer */

/* ---- user.c: programs, which run in user mode ---- */
void user_main(void *program);
void user_call(struct frame *f);
void user_fault(const struct frame *f, const char *why) __attribute__((noreturn));
bool user_grow(const struct frame *f);       /* after a page fault: was it only the stack that needs more? */
bool user_resume(struct frame *f);           /* before going back; false: the program was stopped */

/* ---- heap.c ---- */
bool heap_more(void *at, uint32_t pages);    /* asked for by the heap: memory right after what it has */
void heap_less(void *at, uint32_t pages);

/* ---- task.c ---- */
#define MAX_TASKS 32
enum task_state { UNUSED, READY, RUNNING, SLEEPING, BLOCKED, DEAD };
struct task {
    int pid;
    enum task_state state;
    char name[16];
    struct frame *frame;  /* saved context while not running */
    uint32_t *stack;
    uint32_t stack_top;
    uint32_t wake_tick;   /* SLEEPING */
    const void *channel;  /* BLOCKED */
    bool timed;           /* BLOCKED only until wake_tick */
    uint32_t cpu_ticks;
    uint32_t started;     /* the tick */
    int parent;           /* pid of who started it */
    volatile bool stopped; /* doesn't run until it is told to go on */
    bool user;            /* runs in user mode */
    void *program;        /* the struct program it runs; NULL for kernel tasks */
    volatile bool killed; /* stops at the next chance to switch tasks */
    volatile bool interrupted; /* Ctrl-C: blocking calls return early */
    volatile bool released; /* it goes on in the background: nobody waits for it any more */
    volatile bool freezing, frozen, made, resting;  /* see task_freeze and task_make */
    int holder;           /* who has frozen it */
};

void tasks_init(void);
/* Returns the pid or -1. A program task passes program to entry and owns it. */
int task_spawn(const char *name, void (*entry)(void *), void *program, size_t stack_size);
bool task_kill(int pid);
bool task_hold(int pid, bool stop);          /* lets it rest, or go on */
bool task_freeze(int pid);                   /* the same, between two instructions of its own, for the current task to write it down (moving.c) */
void task_thaw(int pid);
void task_make(int pid);                     /* just started: it waits for task_thaw, and ends if the current task ends before */
bool task_freezing(void);                    /* the current task: what waits for news should return */
bool task_freezes(void);
bool task_made(int pid);
void task_rest(uint32_t ms);                 /* sleeps, but not while it is to be frozen */
struct user_frame;
const struct user_frame *task_frozen(int pid, const uint8_t **fpu);     /* its registers; NULL: the current task doesn't hold it */
void task_interrupt(int pid);
bool task_interrupted(void);                 /* has Ctrl-C been pressed? Clears it. */
uint32_t task_stack_base(void);              /* lowest address of the current stack */
uint32_t task_stack_size(void);
void task_exit(int status) __attribute__((noreturn));
int task_exit_status(int pid);               /* of a recently finished task */
#define STATUS_KILLED (-9)
int task_pid(void);
bool task_alive(int pid);
bool task_wait(int pid);                     /* until it ends or is released; false if interrupted */
bool task_awaited(int pid);                  /* neither of these yet */
void task_release(void);                     /* for the program that runs now: whoever waits for it goes on */
bool task_may_wait(void);                    /* preemption is on */
bool task_run_foreground(int pid);           /* lends it the keyboard and waits */
void preempt_disable(void);                  /* short critical sections; must not block */
void preempt_enable(void);
void task_reap(void);
void task_sleep(uint32_t ms);
void task_wait_on(const void *channel); /* call with interrupts disabled */
void task_wait_until(const void *channel, uint32_t tick);
void task_wake(const void *channel);
bool task_info(int slot, struct task *out);
void task_load(uint32_t *cycles, uint32_t *idle, uint32_t *waited);    /* 2^20 cycles since the start; those with nothing to do; ticks that tasks ran or wanted to, added up */
struct frame *task_schedule(struct frame *f);
bool task_should_switch(void);
void *task_program(void);                     /* of the current task */
void task_stop(void);                        /* the current task, at the next switch */
uint32_t uptime_ticks(void);
uint64_t uptime_us(void);

/* ---- fs.c: tree of folders and files, in RAM but for what is in large ones ----
 * Functions take absolute paths as produced by path_join. Data is copied in
 * and out, so callers never hold pointers into the tree. */
#define PATH_CAP 1024
#define NAME_CAP 256
#define FS_LONGEST 0x7fff0000u               /* bytes in a file */
enum { FS_NONE = -1, FS_DIR = -2, FS_DAMAGED = -3 };     /* the last only when reading: the disk doesn't give what was written there */
bool path_join(const char *cwd, const char *path, char out[PATH_CAP]);
int fs_stat(const char *path);               /* file size, FS_NONE or FS_DIR */
char *fs_read(const char *path, size_t *size); /* kfree the result; NULL on failure */
char *fs_list(const char *path);             /* "a\nb\n", sorted; kfree the result */
bool fs_write(const char *path, const char *data, size_t size, bool append);
bool fs_write_at(const char *path, size_t offset, const char *data, size_t size); /* existing file */
bool fs_empty(const char *path, int pid);    /* begins to write it anew; the disk keeps the old contents until */
void fs_finish(const char *path);            /* that is done, */
void fs_finish_all(int pid);                 /* or the program has ended; -1: all of them */
int fs_read_at(const char *path, size_t offset, char *buf, size_t size); /* bytes read, or FS_* */
uint32_t fs_mtime(const char *path);         /* seconds since 1970 */
bool fs_rename(const char *from, const char *to);
void fs_touch(const char *path);             /* as if it had changed */
/* A number that is larger after each change to the file, or to anything in the
 * folder; 0 if there is no such path. Changes also wake those waiting for "activity". */
uint32_t fs_changes(const char *path);
int fs_replace(const char *path, const char *old, size_t old_size, const char *data, size_t size); /* 1 done, 0 not old, -1 failed */
bool fs_resize(const char *path, size_t size);
uint32_t fs_space(uint32_t *total);          /* free KiB */
bool fs_room_waits(void);                    /* a disk that was full may have room after store_sync */
bool fs_mkdir(const char *path);
int fs_create(const char *path);             /* a new, empty file: 1 done, 0 it exists already, -1 failed */
bool fs_remove_empty(const char *path);      /* a folder with nothing in it */
int fs_take(const char *path, char *buf, size_t cap); /* reads and removes a file, if it fits; its size, or FS_* */
void fs_wait(const char *path, uint32_t seen, bool forever, uint32_t until); /* while fs_changes(path) is seen; also returns early */
/* Folders may have an owner: the pid of a limited program, or OWNER_KERNEL. What is in them
 * has the same one, and isn't saved on the disk. 0: none. */
#define OWNER_KERNEL (-1)
bool fs_own(const char *path, int owner);     /* a folder that nobody owns yet */
bool fs_mkdir_owned(const char *path, int owner);
bool fs_live(const char *path, int pid, int file); /* makes one of /proc; file: -1 for a folder */
void fs_live_remove(const char *path);
void fs_windows(int pid, char *out, size_t cap); /* the paths of its windows */
int fs_owner(const char *path);              /* of the deepest folder on the way that exists */
bool fs_remove(const char *path);            /* folders go with their contents */
void fs_init(void);

/* ---- far.c: folders in /far that a program serves, with files of another computer. They can only be read,
 * unless the program says otherwise ---- */
#define FAR_MOST (64u << 10)                 /* bytes in one answer to FAR_READ */
#define FAR_MOST_WRITTEN (128u << 10)        /* and that come with one FAR_WRITE */
#define FAR_LONGEST_LIST (4u << 20)
enum { FAR_STAT, FAR_LIST, FAR_READ, FAR_WRITE, FAR_CREATE, FAR_RESIZE, FAR_MKDIR, FAR_REMOVE, FAR_RENAME, FAR_ABOUT };
#define FAR_APPEND 0xffffffffu               /* offsets for FAR_WRITE: at the end, whatever that is by then; */
#define FAR_ANEW 0xfffffffeu                 /* what the file held goes */
enum { FAR_INTERRUPTED = 4, FAR_LOST = 5, FAR_DENIED = 13, FAR_EXISTS = 17, FAR_ELSEWHERE = 18, FAR_LATE = 110 };   /* what went wrong: the numbers of errno */
struct far_question { int id, kind; uint32_t offset, size; char path[PATH_CAP], to[PATH_CAP]; };    /* path: in its folder; "" is that itself. to: for FAR_RENAME */
/* result: for FAR_STAT the size, FS_NONE or FS_DIR; for lists and reading the number of bytes. time: seconds since 1970 */
struct far_answer { int error, result; uint32_t time; };
struct program;
bool far_is(const char *path);
void far_top(const char *path, char out[PATH_CAP]);
int far_stat(const char *path, uint32_t *time);
int far_read(const char *path, uint32_t offset, uint32_t size, void (*give)(void *, const char *, size_t), void *to);
int far_read_at(const char *path, size_t offset, char *buf, size_t size);
bool far_fetch(const char *path);
char *far_names(const char *path);
/* These change something there. False: far_last_error() says why; after FAR_LATE or FAR_INTERRUPTED it may still have been done. */
bool far_writable(const char *path);         /* whether that is allowed at all */
bool far_change(int kind, const char *path, const char *to, uint32_t offset, const char *data, uint32_t size);
bool far_write(const char *path, const char *data, size_t size, bool append);      /* makes the file if needed */
bool far_write_at(const char *path, size_t offset, const char *data, size_t size);
bool far_resize(const char *path, size_t size);
bool far_rename(const char *from, const char *to);
void far_failed(int error);
int far_about(const char *path);             /* 1 if it is a link, and for a folder that was just listed, plus twice the number of names left out; -1 failed */
bool far_serve(const char *name, bool writable, int only);     /* only: the pid of the one program that may use it, or 0 */
bool far_wanted(void);                       /* false if that one has ended */
bool far_next(struct far_question *out, bool take);
bool far_data(int id, char *to, size_t size);   /* what is to be written */
bool far_reply(int id, struct far_answer a, char *data);
void far_ended(const struct program *p);
int far_last_error(void);                    /* what went wrong when the program that runs now, or the shell, used one of these last; or 0 */
int far_error(const char *path);             /* only for programs: why path can't be used: a number of errno, or 0 */
void program_release(void);                  /* the same: it goes on in the background */

/* ---- screen.c, draw.c: graphics ---- */
extern int gfx_w, gfx_h;                     /* the size of the screen in pixels */
extern volatile int screen_owner;            /* pid, 0 = the text console is on the screen */
extern const char activity;                  /* channel: something happened to files, console or input */
enum { EVENT_KEY, EVENT_MOVE, EVENT_PRESS, EVENT_RELEASE, EVENT_WHEEL, EVENT_LAYOUT };
struct screen_event { int kind, x, y, value; };
bool screen_open(int w, int h);              /* also to change the size; false if there is no memory or card, it is taken, or can't have this size */
void screen_close(void);
void machine_off(void);                     /* saves the files first; comes back if there is no way to switch off */
void screen_panic(void);
void screen_show(int x, int y, int w, int h);
void screen_key(int key);
void screen_layout(void);
void screen_pointer(int shape);              /* 0: arrow, 1: hand, 2: cross, 3: target, 4: box */
bool screen_event(struct screen_event *e);
bool screen_wait(uint32_t files_seen, uint32_t ms); /* true if the console has new text */
void mouse_init(void);

extern uint32_t *draw_buffer;
void draw_clipped(int out[4]);               /* where draw_clip lets one draw */
bool draw_visible(int x, int y, int w, int h);
void draw_clip(int x, int y, int w, int h);
void draw_fill(int x, int y, int w, int h, uint32_t color);
void draw_shade(int x, int y, int w, int h);
void draw_gradient(int x, int y, int w, int h, uint32_t from, uint32_t to);
void draw_text(int x, int y, const char *s, size_t len, uint32_t color, int style);
enum { TEXT_BOLD = 1, TEXT_LARGE = 2 };         /* large: twice as wide and high */
void draw_mask(int x, int y, int w, int h, const uint8_t *mask, uint32_t color);
void draw_image(int x, int y, int w, int h, const uint8_t *data);
void draw_cells(int x, int y, const uint32_t *cells, int count, int cursor, int from, int to);

/* ---- disk.c, store.c: files on the disk ---- */
extern uint32_t disk_sectors;
void disk_init(void);
bool disk_read(uint32_t sector, void *to, uint32_t count);
bool disk_write(uint32_t sector, const void *from, uint32_t count);
bool disk_flush(bool wait);                  /* wait: nothing else runs meanwhile */
extern enum store_state { STORE_NONE, STORE_UNUSABLE, STORE_ON, STORE_FAILED } store_state;
bool store_load(void);
void store_task(void *arg);
void store_step(void);
bool store_sync(void);
bool store_saved(void);
enum { SNAPSHOT_FAILED, SNAPSHOT_NONE, SNAPSHOT_FULL, SNAPSHOT_MADE };   /* NONE: there is no disk that can hold any */
int store_snapshot(char name[16]);           /* waits until it is on the disk; the name is such as 2026/1231-1 */
uint32_t blocks_spare_pages(void);           /* blocks.c: that only hold what is on the disk, too */
bool blocks_give_back(void);
uint32_t crc32(uint32_t crc, const void *data, size_t size);

/* ---- limits.c: what a program may do, from the file /limits/<path of the program>, and from its space ---- */
enum { LOOK = 1, LIST = 2, READ = 4, WRITE = 8, ADD = 16, REMOVE = 32 };
struct limits;
struct view;
enum { NET_NONE, NET_INTERNET, NET_ALL };      /* which addresses */
bool limits_load(const char *program, const struct view *v, struct limits **out); /* NULL: none; false: they can't be read. They use v, too */
bool limits_allow(const struct limits *l, bool own, const char *path, int what); /* own: path belongs to the program */
bool limits_network(const struct limits *l);
size_t limits_memory(const struct limits *l); /* how large its heap may become */
bool limits_address(const struct limits *l, uint32_t ip);
/* path: the real one. Programs that aren't the administrator's. own: those with limits; rules: also held to all of /limits/everyone, not only to what it hides */
bool rights_allow(const char *path, int what, const struct limits *own, bool rules);
bool rights_admin(void);                     /* what runs now has all rights */
bool rights_over(int pid);                   /* may it stop that program? */
bool desktop_runs(void);                     /* /bin/desktop.py shows the screen */
extern bool shell_admin;                     /* the shell at the console is the administrator's */
bool limits_room(size_t size);                /* the last quarter of the space is for the others */
bool limits_makes_owned(const struct limits *l, const char *path);
bool limits_serves(const struct limits *l, const char *path); /* it may answer for this folder in /far */

/* ---- spaces.c: what names of files mean to a program, from a file /home/spaces/<name>; NULL: as usual ---- */
struct view;
enum { VIEW_NONE = -1, VIEW_MEMORY = -2 };
int view_load(const char *name, struct view **out); /* 0, VIEW_*, or the line with a mistake; kfree it */
struct view *view_copy(const struct view *v);
const char *view_window_name(const struct view *v, const char *real);
bool view_window(struct view *v, const char *name, const char *real);
void view_own(struct view *v, const char *path, const char *source); /* the program: its name, and the real one */
const char *view_source(const struct view *v, const char *path); /* the real name of the program */
const char *view_name(const struct view *v);
void limits_text(const struct limits *l, char *out, size_t cap); /* what it may do, in words */

/* ---- admin.c: the administrator's password, and asking for it ---- */
#define ADMIN_CAP 65                         /* bytes of a password, with the 0 */
#define ASKING_ARGS 12288                    /* bytes of arguments, for a program that is to have all rights */
enum { ADMIN_YES = 1, ADMIN_WRONG = 0, ADMIN_GONE = -1, ADMIN_SHORT = -2, ADMIN_NO_ROOM = -3 };
struct admin_question { uint32_t number; int change, first; char text[1024]; };
int admin_ask(char *text, bool heap);             /* waits for the user; 0: yes, else START_...; NULL: another password. heap: it is freed, also if the program is stopped meanwhile */
bool admin_has_password(void);
extern bool admin_from_outside;              /* Plan Π was started so by whoever has the computer: "make run ADMIN=1" */
extern bool console_from_outside;            /* and so: only the console, without counting: "make run-serial", and the tests */
extern uint32_t admin_count;                 /* of questions so far */
bool admin_next(struct admin_question *out);
int admin_answer(uint32_t number, const char *password, const char *new); /* both NULL: no */

/* ---- proc.c ---- */
/* What /proc/stats counts. They begin again at 0 after 2^32: only differences mean something. */
extern struct counters { uint32_t switches, interrupts, calls, packets_in, bytes_in, packets_out, bytes_out; } counters;
void proc_init(void);
void proc_add(int pid);
void proc_remove(int pid);
size_t proc_text(int pid, int file, char *out, size_t cap);
bool proc_write(int pid, int file, const char *data, size_t size);

int view_limits(const struct view *v);        /* -1: none; else NET_... */
bool view_allows(const struct view *v, bool own, const char *path, int what); /* a space with limits */
bool view_makes_owned(const struct view *v, const char *path);
const char *view_real(const struct view *v, const char *path, char buf[PATH_CAP]); /* NULL: hidden */
bool view_may(const struct view *v, const char *path, int what);
int view_stat(const struct view *v, const char *path);  /* from here on: like fs_... */
uint32_t view_changes(const struct view *v, const char *path);
void view_wait(const struct view *v, const char *path, uint32_t seen, bool forever, uint32_t until);
char *view_list(const struct view *v, const char *path);
char *view_names(const struct view *v, const char *path, char *found);
uint32_t view_mtime(const struct view *v, const char *path);
int view_owner(const struct view *v, const char *path);
int view_read_at(const struct view *v, const char *path, size_t offset, char *to, size_t size);
void view_finish(const struct view *v, const char *path);
bool view_write(const struct view *v, const char *path, const char *data, size_t size, bool append);
bool view_resize(const struct view *v, const char *path, size_t size);
bool view_write_at(const struct view *v, const char *path, size_t offset, const char *data, size_t size);
int view_replace(const struct view *v, const char *path, const char *old, size_t old_size, const char *data, size_t size);
int view_create(const struct view *v, const char *path);
int view_take(const struct view *v, const char *path, char *to, size_t cap);
bool view_mkdir(const struct view *v, const char *path);
bool view_mkdir_owned(const struct view *v, const char *path, int owner);
bool view_remove(const struct view *v, const char *path);
bool view_remove_empty(const struct view *v, const char *path);
bool view_rename(const struct view *v, const char *path, const char *to);

/* ---- random.c ---- */
void random_init(void);
void random_event(uint32_t what);
bool random_ready(void);
void random_bytes(void *to, size_t size);
uint32_t random_u32(void);

/* ---- e1000.c: the network card ---- */
bool card_open(uint8_t mac[6], void (*arrived)(void));
bool card_link(void);
size_t card_receive(void *buf);
uint8_t *card_buffer(void);
void card_send(size_t size);

/* ---- net.c: connections. They belong to programs, and end with them. Errors are negative. ---- */
#define NET_BUFFER 32768u                    /* bytes received that wait for the program */
enum { NET_AGAIN = -11, NET_NO_MEMORY = -12, NET_BAD = -9, NET_INVALID = -22, NET_TOO_MANY = -24, NET_IN_USE = -98,
       NET_UNREACHABLE = -113, NET_ABORTED = -103, NET_RESET = -104, NET_NOT_CONNECTED = -107, NET_TIMEOUT = -110,
       NET_REFUSED = -111, NET_TOO_LONG = -90, NET_NO_NAME = -1000 };
enum { NET_TCP = 1, NET_UDP = 2, NET_PING = 3 };
enum { NET_READABLE = 1, NET_WRITABLE = 4 };
void net_task(void *arg);
int net_open(int kind);
int net_connect(int h, uint32_t ip, uint16_t port);     /* starts; writable when done */
bool net_owns(int h);                        /* this program made it */
int net_error(int h);                        /* why it failed, 0 if it hasn't */
int net_bind(int h, uint32_t ip, uint16_t port);
int net_listen(int h, int backlog);
int net_accept(int h);
int net_send(int h, const void *data, size_t size);
int net_send_to(int h, const void *data, size_t size, uint32_t ip, uint16_t port);
int net_receive(int h, void *buf, size_t size, bool keep, uint32_t *ip, uint16_t *port); /* 0: the end */
int net_shutdown(int h);
void net_close(int h);
int net_ready(int h, int what);
void net_wait(int h, int what, bool forever, uint32_t until);
int net_address(int h, bool other, uint32_t *ip, uint16_t *port);
int net_lookup(const char *name, uint32_t *ip); /* NET_AGAIN while it takes, NET_NO_NAME */
void net_program_ended(int pid);             /* also from interrupts */

/* ---- stream.c: pipes and redirected files ---- */
struct stream;
struct stream *stream_pipe(bool grow);
struct stream *stream_from_file(const char *path);
struct stream *stream_to_file(const char *path, bool append);
void stream_share(struct stream *s, bool writes);
void stream_close(struct stream *s, bool writes);
int stream_read(struct stream *s, char *buf, size_t size);
bool stream_ready(struct stream *s);
enum stream_result { STREAM_OK, STREAM_CLOSED, STREAM_FULL, STREAM_INTERRUPTED };
enum stream_result stream_write(struct stream *s, const char *data, size_t size);
const char *stream_path(const struct stream *s);  /* the file it goes to, or NULL */

/* ---- programs.c: a program is a task running its own Python, in user mode ---- */
/* Returns the pid or -1. in, out, err: NULL for the console; they are closed when it ends,
 * or at once if it can't start. */
int program_start(const char *path, const char *args, const char *cwd, struct stream *in, struct stream *out, struct stream *err, struct view *view, const char *terminal, volatile int *keyboard, bool admin); /* admin: with all rights, unless it has limits; */ /* keyboard: where its pid goes before it runs, for one that may read the keyboard at once: in pipeline, or &lent; or NULL. err: for errors, and all that isn't the output; view: becomes its own; terminal: the window it is started in, or "" */
bool shell_run(const char *line, char folder[PATH_CAP], const char *in, struct stream *feed, const char *out, const char *terminal, int pids[MAX_STAGES]);
/* For a program that starts another. space: a name in /home/spaces, or NULL for its own one. here: the new one gets the
 * keyboard, if this one has it; then program_lend() waits for its end, and returns false if interrupted. */
enum { START_MEMORY = -1, START_FORBIDDEN = -2, START_NO_SPACE = -3, START_REFUSED = -4, START_NOBODY = -5, START_LONG = -6, START_MISTAKE = -1000 }; /* less than the last: the line of the space */
int program_launch(const char *path, const char *args, const char *folder, const char *space, int how);
enum { LAUNCH_HERE = 1, LAUNCH_ADMIN = 2, LAUNCH_ORDINARY = 4 }; /* here: see above; admin: with all rights, for which the user is asked; ordinary: without them */
bool program_lend(int pid);
/* A line for the shell. in: a file or NULL; feeds: program_feed() gives it something to read. Returns the number for that, or START_... */
int program_shell(const char *line, char folder[PATH_CAP], const char *in, bool feeds, const char *out, const char *terminal, int pids[MAX_STAGES]);
int program_feed(int number, const char *data, size_t size); /* NULL: that was all. 1: somebody reads it, 0: nobody, -1: no such number */
void program_ended(void *program);           /* closes them */
bool has_keyboard(void);                     /* this task is in the foreground */
void program_free(void *program);            /* after its task has ended, however it ended */
void program_interrupt(void *program);       /* from an interrupt handler */

/* ---- shell.c ---- */
void shell_main(void *arg);
