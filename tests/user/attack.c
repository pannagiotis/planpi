/* Machine code that tries to break out of user mode. tests/user.py puts it into the kernel together with
 * the Python library: /apps/evil.py, which has limits, and /apps/free.py, which has none, run this instead. Its
 * argument says what to try. "survived" means that the processor or the kernel let it happen. */
#include "../../src/user/calls.h"

void user_start(void);
/* The test changes the start of the program to these two, which leave all others to Python. */
asm(".text\n.global attack_interrupt\nattack_interrupt: cmpl $0, attacks; je on_interrupt; pushf; pusha; call told; popa; popf; ret");
int attacks;
static volatile int interrupts;
__attribute__((used)) void told(void) { interrupts++; }

static int sys(uint32_t n, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e) {
    asm volatile("int $49" : "+a"(n), "+d"(c) : "b"(a), "c"(b), "S"(d), "D"(e) : "memory", "cc");
    return n;
}
#define S(text) (uint32_t)(text)
#define KERNEL 0x100000u
static uint32_t variable = 5;
static char buf[70000];

static void print(const char *s) { sys(CALL_PRINT, S(s), strlen(s), 0, 0, 0); }
static void show(const char *what, int v) { char t[100]; ksnprintf(t, sizeof t, "%s=%d\n", what, v); print(t); }
static bool same(const char *a) { char t[40]; sys(CALL_ABOUT, ABOUT_ARGS, S(t), sizeof t, 0, 0); return !strcmp(a, t); }
static uint32_t rnd(void) { static uint32_t x; if (!x) sys(CALL_RANDOM, S(&x), 4, 0, 0, 0); x ^= x << 13; x ^= x >> 17; return x ^= x << 5; }

#define TRY(name, ...) if (same(name)) { __VA_ARGS__; print("survived\n"); sys(CALL_EXIT, 0, 0, 0, 0, 0); }
#define PEEK(at) (void)*(volatile uint32_t *)(at)
#define POKE(at) *(volatile uint32_t *)(at) = 0x41414141

static void rules(void);
static void fuzz(bool all);
static void attack(void);
__attribute__((force_align_arg_pointer)) void attack_start(void) {
    char t[40];
    sys(CALL_ABOUT, ABOUT_PATH, S(t), sizeof t, 0, 0);
    attacks = !strcmp(t, "/apps/evil.py") || !strcmp(t, "/apps/free.py");
    if (attacks) attack(); else user_start();
}

static void attack(void) {
    TRY("read kernel", PEEK(KERNEL))
    TRY("read heap", PEEK(HEAP_BASE + 16))
    TRY("read low", PEEK(0xB8000))
    TRY("read null", PEEK(0))
    TRY("read card", PEEK(0xFEB80000u))
    TRY("read below stack", PEEK(USER_STACK - USER_STACK_SIZE - 4))
    TRY("read after heap", PEEK(USER_HEAP))
    TRY("write kernel", POKE(0x300000))
    TRY("write code", POKE(USER_BASE))
    TRY("write heap", POKE(HEAP_BASE + 16))
    TRY("jump kernel", ((void (*)(void))(KERNEL + 0x1000))())
    TRY("cli", asm("cli"))
    TRY("cli after popf", asm("pushf; orl $0x3000, (%esp); popf; cli"))
    TRY("hlt", asm("hlt"))
    TRY("in", asm volatile("inb $0x60, %%al" ::: "eax"))
    TRY("out", asm volatile("outb %%al, $0x64" :: "a"(0xFE)))
    TRY("yield", asm("int $48"))
    TRY("irq", asm("int $32"))
    TRY("int 8", asm("int $8"))
    TRY("int 14", asm("int $14"))
    TRY("int 128", asm("int $128"))
    TRY("cr0", asm volatile("mov %%cr0, %%eax" ::: "eax"))
    TRY("cr3", asm volatile("mov %%eax, %%cr3" :: "a"(0)))
    TRY("msr", asm volatile("rdmsr" :: "c"(0x174) : "eax", "edx"))
    TRY("lgdt", asm volatile("lgdt %0" :: "m"(buf)))
    TRY("lidt", asm volatile("lidt %0" :: "m"(buf)))
    TRY("invlpg", asm volatile("invlpg %0" :: "m"(buf)))
    TRY("clts", asm("clts"))
    TRY("kernel segment", asm volatile("mov %%ax, %%ds" :: "a"(0x10)))
    TRY("tss segment", asm volatile("mov %%ax, %%es" :: "a"(0x2B)))
    TRY("far call", asm("lcall $0x08, $0x101000"))
    TRY("far call tss", asm("lcall $0x28, $0"))
    TRY("iret to kernel", asm("push $0x202; push $0x08; push $0x101000; iret"))
    TRY("nested task", asm("pushf; orl $0x4000, (%esp); popf; iret"))
    TRY("sysenter", asm("sysenter"))
    TRY("syscall", asm(".byte 0x0F, 0x05"))
    TRY("ud2", asm("ud2"))
    TRY("divide", asm volatile("div %%ecx" :: "a"(1), "d"(0), "c"(0)))
    TRY("trap flag", asm("pushf; orl $0x100, (%esp); popf; nop; nop"))
    TRY("trap flag call", asm volatile("pushf; orl $0x100, (%%esp); popf; int $49" :: "a"(CALL_CLOCK)))
    TRY("float", uint32_t m = 0; asm volatile("ldmxcsr %0; pxor %%xmm0, %%xmm0; divss %%xmm0, %%xmm0" :: "m"(m)))
    TRY("no stack", asm("mov $0x1000, %esp; push %eax"))
    TRY("kernel stack", asm("mov $0x40001000, %esp; push %eax"))
    TRY("deep", asm("1: push %eax; jmp 1b"))
    /* the same with system calls */
    TRY("print kernel", sys(CALL_PRINT, KERNEL, 100, 0, 0, 0))
    TRY("print across", sys(CALL_PRINT, USER_STACK - 8, 16, 0, 0, 0))
    TRY("print around", sys(CALL_PRINT, USER_STACK - 8, 0xFFFFFFF0u, 0, 0, 0))
    TRY("print gap", sys(CALL_PRINT, S(buf), 8 << 20, 0, 0, 0))
    TRY("read to kernel", sys(CALL_READ, S("/evil/file"), 0, 0x300000, 4, 0))
    TRY("read to code", sys(CALL_READ, S("/evil/file"), 0, USER_BASE, 4, 0))
    TRY("random to kernel", sys(CALL_RANDOM, 0x300000, 64, 0, 0, 0))
    TRY("write from kernel", sys(CALL_WRITE, S("/evil/out"), KERNEL, 100, 0, 0))
    TRY("path in kernel", sys(CALL_STAT, KERNEL, 0, 0, 0, 0))
    TRY("replace from kernel", uint32_t w[2] = { KERNEL, 100 }; sys(CALL_REPLACE, S("/evil/out"), 0, 0, S(w), 0))
    TRY("stats to kernel", sys(CALL_MEMORY_STATS, 0x300000, 0, 0, 0, 0))
    TRY("about to kernel", sys(CALL_ABOUT, ABOUT_PATH, 0x300000, 100, 0, 0))
    TRY("line to kernel", sys(CALL_LINE, 0x300000, 1024, 0, 0, 0))
    TRY("send from kernel", int h = sys(CALL_NET_OPEN, NET_UDP, 0, 0, 0, 0); sys(CALL_NET_SEND_TO, h, KERNEL, 100, 0x08080808, 53))
    TRY("receive to kernel", int h = sys(CALL_NET_OPEN, NET_UDP, 0, 0, 0, 0); sys(CALL_NET_RECEIVE, h, 0x300000, 100, 0, S(buf)))
    TRY("task to kernel", sys(CALL_TASK, 0, 0x300000, 0, 0, 0); sys(CALL_TASK, 1, 0x300000, 0, 0, 0); for (int i = 2; i < 32; i++) sys(CALL_TASK, i, 0x300000, 0, 0, 0))
    TRY("screen", POKE(USER_SCREEN))
    /* what only programs without limits may ask for */
    TRY("path from kernel", sys(CALL_START, KERNEL, S(""), S("/"), 0, 0))
    TRY("arguments from kernel", sys(CALL_START, S("/evil/file"), KERNEL, S("/"), 0, 0))
    TRY("shell from kernel", sys(CALL_SHELL, KERNEL, 0, 0, 0, 0))
    TRY("shell to kernel", struct user_shell s = { S("ls"), 0x300000, 0, 0, S("/o"), S(""), S(buf) }; sys(CALL_SHELL, S(&s), 0, 0, 0, 0))
    TRY("shell to kernel 2", struct user_shell s = { S("ls"), S("/"), 0, 0, S("/o"), S(""), 0x300000 }; sys(CALL_SHELL, S(&s), 0, 0, 0, 0))
    TRY("feed from kernel", sys(CALL_FEED, 0, KERNEL, 100, 0, 0))
    TRY("name to kernel", sys(CALL_REAL, S("/evil"), 0x300000, 100, 0, 0))
#define OPEN if (sys(CALL_SCREEN_OPEN, 640, 480, 0, 0, 0) != 1) { print("survived: no screen\n"); sys(CALL_EXIT, 0, 0, 0, 0, 0); }
    TRY("after the screen", OPEN POKE(USER_SCREEN); POKE(USER_SCREEN + 640 * 480 * 4 - 4); POKE(USER_SCREEN + 640 * 480 * 4))
    TRY("smaller screen", sys(CALL_SCREEN_OPEN, 1024, 768, 0, 0, 0); OPEN POKE(USER_SCREEN); POKE(USER_SCREEN + 1024 * 768 * 4 - 4))
    TRY("closed screen", OPEN POKE(USER_SCREEN); sys(CALL_SCREEN_CLOSE, 0, 0, 0, 0, 0); POKE(USER_SCREEN))
    TRY("event to kernel", OPEN for (;;) { sys(CALL_SCREEN_EVENT, 0x300000, 0, 0, 0, 0); })
    TRY("console from kernel", OPEN sys(CALL_CONSOLE_DRAW, KERNEL, 0, 0, 0, 0))
    TRY("place to kernel", OPEN sys(CALL_CONSOLE_PLACE, 0x300000, 0, 0, 0, 0))
    TRY("text to kernel", OPEN sys(CALL_CONSOLE_TEXT, 0, 1000, 0x300000, 1000, 0))
    TRY("paste from kernel", OPEN sys(CALL_PASTE, KERNEL, 100, 0, 0, 0))
    TRY("no such call", sys(CALLS, 0, 0, 0, 0, 0))
    TRY("no such call 2", sys(0xFFFFFFFFu, 0, 0, 0, 0, 0))
    /* and what must work */
    TRY("bad stack call", uint32_t n = CALL_CLOCK; asm volatile("mov %%esp, %%edi; xor %%esp, %%esp; int $49; mov %%edi, %%esp" : "+a"(n) :: "edi", "edx"))
    TRY("odd flags", asm volatile("pushf; orl $0x40400, (%%esp); popf; int $49; cld" :: "a"(CALL_RANDOM), "b"(buf), "c"(64)); PEEK(buf))
    TRY("odd segments", asm volatile("xor %%eax, %%eax; mov %%ax, %%es; mov %1, %%eax; int $49; mov $0x23, %%ecx; mov %%cx, %%es" : "+a"(variable) : "i"(CALL_CLOCK) : "ecx", "edx"))
    TRY("rules", rules())
    TRY("bad stack interrupt", print("ready\n"); asm("mov $0x1000, %esp; 1: jmp 1b"))
    TRY("interrupt", print("ready\n"); while (!interrupts) { } show("interrupts", interrupts))
    TRY("fuzz", fuzz(true))
    TRY("fuzz free", fuzz(false))
    TRY("all memory", int n = 0; while (sys(CALL_MEMORY, 16, 0, 0, 0, 0)) n += 16; show("pages", n))
    print("what?\n");
    sys(CALL_EXIT, 1, 0, 0, 0, 0);
}

/* What limits forbid, asked for without the library. The test knows the right answers. */
#define ASK(n, ...) show(#n, sys(n, __VA_ARGS__))
static char *strcpy_(char *to, const char *s) { strlcpy(to, s, 100); return to; }
static void rules(void) {
    uint32_t w[2] = { S("new"), 3 };
    print("no:\n");
    ASK(CALL_STAT, S("/secret/file"), 0, 0, 0, 0);
    ASK(CALL_READ, S("/secret/file"), 0, S(buf), 100, 0);
    ASK(CALL_READ, S("/evil/../secret/file"), 0, S(buf), 100, 0);
    ASK(CALL_LIST, S("/"), S(buf), 100, 0, 0);
    ASK(CALL_CHANGES, S("/secret"), 0, 0, 0, 0);
    ASK(CALL_WRITE, S("/secret/file"), S("x"), 1, 0, 0);
    ASK(CALL_WRITE, S("/secret/new"), S("x"), 1, 0, 0);
    ASK(CALL_WRITE, S("evil/file"), S("x"), 1, 0, 0);
    ASK(CALL_WRITE, S("/evil//../secret/new"), S("x"), 1, 0, 0);
    ASK(CALL_WRITE_AT, S("/secret/file"), 0, S("x"), 1, 0);
    ASK(CALL_WRITE_AT, S("/evil/file"), 0xFFFFFFFF, S("x"), 1, 0);
    ASK(CALL_REPLACE, S("/secret/file"), 0, 0, S(w), 0);
    ASK(CALL_REPLACE, S("/drop/there"), S("old"), 3, S(w), 0);
    ASK(CALL_CREATE, S("/secret/new"), 0, 0, 0, 0);
    ASK(CALL_TAKE, S("/secret/file"), S(buf), 100, 0, 0);
    ASK(CALL_TAKE, S("/drop/there"), S(buf), 100, 0, 0);
    ASK(CALL_MKDIR, S("/secret/dir"), 0, 0, 0, 0);
    ASK(CALL_REMOVE, S("/secret/file"), 0, 0, 0, 0);
    ASK(CALL_REMOVE, S("/evil"), 0, 0, 0, 0);
    ASK(CALL_REMOVE, S("/"), 0, 0, 0, 0);
    ASK(CALL_REMOVE_EMPTY, S("/empty"), 0, 0, 0, 0);
    ASK(CALL_RENAME, S("/secret/file"), S("/evil/mine"), 0, 0, 0);
    ASK(CALL_RENAME, S("/evil/file"), S("/secret/file"), 0, 0, 0);
    ASK(CALL_WRITE, S("/limits/apps/evil.py"), S("x"), 1, 0, 0);
    ASK(CALL_WRITE, S("/drop/there"), S("x"), 1, 0, 0);
    ASK(CALL_WRITE_AT, S("/drop/there"), 0, S("x"), 1, 0);
    memset(buf, 'a', sizeof buf);               /* a path without an end, and a name that is too long */
    buf[0] = '/';
    ASK(CALL_WRITE, S(buf), S("x"), 1, 0, 0);
    buf[100] = 0;
    ASK(CALL_WRITE, S(buf), S("x"), 1, 0, 0);
    int h = sys(CALL_NET_OPEN, NET_TCP, 0, 0, 0, 0), u = sys(CALL_NET_OPEN, NET_UDP, 0, 0, 0, 0);
    ASK(CALL_NET_CONNECT, h, 0x0202000A, 80, 0, 0);
    ASK(CALL_NET_CONNECT, u, 0x0100007F, 80, 0, 0);
    ASK(CALL_NET_SEND_TO, u, S("x"), 1, 0x0202000A, 53);
    ASK(CALL_NET_BIND, h, 0, 80, 0, 0);
    ASK(CALL_NET_LISTEN, h, 1, 0, 0, 0);
    ASK(CALL_NET_OPEN, 77, 0, 0, 0, 0);
    ASK(CALL_KEY_READY, 0, 0, 0, 0, 0);
    ASK(CALL_TASK, 1, S(buf), 0, 0, 0);
    ASK(CALL_START, S("/evil/file"), S(""), S("/"), 0, 0);
    struct user_shell line = { S("rm /secret/file"), S(strcpy_(buf, "/")), 0, 0, S("/evil/out"), S(""), S(buf + 1000) };
    ASK(CALL_SHELL, S(&line), 0, 0, 0, 0);
    ASK(CALL_KILL, 4, 0, 0, 0, 0);
    ASK(CALL_FEED, 0, S("x"), 1, 0, 0);
    ASK(CALL_SET_LAYOUT, 1, 0, 0, 0, 0);
    ASK(CALL_REAL, S("/secret"), S(buf), 100, 0, 0);
    ASK(CALL_SCREEN_OPEN, 640, 480, 0, 0, 0);
    ASK(CALL_SCREEN_SHOW, 0, 0, 10, 10, 0);
    ASK(CALL_SCREEN_EVENT, S(buf), 0, 0, 0, 0);
    ASK(CALL_CONSOLE_TEXT, 0, 1000, S(buf), 1000, 0);
    ASK(CALL_TYPE, 'x', 0, 0, 0, 0);
    int others = 0;                             /* such as those that somebody made in /net */
    for (int i = -5; i < 300; i++) if (i != h && i != u && sys(CALL_NET_ADDRESS, i, 1, S(buf), 0, 0) != NET_BAD) others++;
    show("others", others);
    print("yes:\n");
    ASK(CALL_READ, S("/evil/file"), 0, S(buf), 100, 0);
    ASK(CALL_WRITE, S("/evil/new"), S("x"), 1, 0, 0);
    ASK(CALL_CREATE, S("/drop/new"), 0, 0, 0, 0);
    ASK(CALL_WRITE_AT, S("/drop/new"), 0, S("mine"), 4, 0);
    ASK(CALL_WRITE_AT, S("/drop/new"), 4, S("!"), 1, 0);
    ASK(CALL_MKDIR, S("/windows/Evil"), 0, 0, 0, 0);
    ASK(CALL_WRITE, S("/windows/Evil/contents"), S("x"), 1, 0, 0);
    print("now\n");                             /* the test changes /drop/new */
    for (int i = 0; i < 300 && sys(CALL_STAT, S("/drop/new"), 0, 0, 0, 0) == 5; i++) sys(CALL_SLEEP, 50, 0, 0, 0, 0);
    print("no longer:\n");
    ASK(CALL_WRITE_AT, S("/drop/new"), 0, S("bad"), 3, 0);
    ASK(CALL_WRITE, S("/drop/new"), S("bad"), 3, 0, 0);
}

/* Random calls. What each takes: p path, b a buffer to write and its size, r one to read, a eight bytes to
 * write, w what CALL_REPLACE wants, h a connection, t a time soon, n a number, . nothing. */
static const char *const takes[CALLS] = {
    [CALL_ABOUT] = "nb", [CALL_MEMORY_STATS] = "s", [CALL_TIME] = ".", [CALL_CLOCK] = ".", [CALL_INTERRUPTED] = ".", [CALL_TASK] = "na",
    [CALL_ALIVE] = "n", [CALL_STATUS] = "n", [CALL_RANDOM] = "b", [CALL_RANDOM_READY] = ".", [CALL_HAS_KEYBOARD] = ".", [CALL_LAYOUT] = "nb",
    [CALL_KEY_READY] = ".", [CALL_IN] = "b", [CALL_IN_READY] = ".", [CALL_OUT] = "r", [CALL_MEMORY] = "m",
    [CALL_MAY] = "pn", [CALL_OWNS] = "p", [CALL_STAT] = "p", [CALL_MTIME] = "p", [CALL_CHANGES] = "p", [CALL_OWNER] = "p", [CALL_CHANGE_WAIT] = "pn.t",
    [CALL_READ] = "pnb", [CALL_LIST] = "pb", [CALL_WRITE] = "prn", [CALL_WRITE_AT] = "pnr", [CALL_REPLACE] = "prw", [CALL_CREATE] = "p",
    [CALL_TAKE] = "pb", [CALL_MKDIR] = "p", [CALL_REMOVE] = "p", [CALL_REMOVE_EMPTY] = "p", [CALL_RENAME] = "pp", [CALL_RESIZE] = "p", [CALL_SPACE] = "a",
    [CALL_MAY_NET] = ".", [CALL_MAY_ADDRESS] = "n", [CALL_NET_OPEN] = "n", [CALL_NET_CONNECT] = "hin", [CALL_NET_ERROR] = "h", [CALL_NET_BIND] = "hin",
    [CALL_NET_LISTEN] = "hn", [CALL_NET_ACCEPT] = "h", [CALL_NET_SEND] = "hr", [CALL_NET_SEND_TO] = "hrin", [CALL_NET_RECEIVE] = "hbna",
    [CALL_NET_SHUTDOWN] = "h", [CALL_NET_CLOSE] = "h", [CALL_NET_READY] = "hn", [CALL_NET_WAIT] = "hn.t", [CALL_NET_ADDRESS] = "hna", [CALL_NET_LOOKUP] = "pa",
    [CALL_RAW] = "n", [CALL_COLUMN] = ".", [CALL_PASTING] = ".", [CALL_LEAVE] = ".", [CALL_ADMIN_NEXT] = "s", [CALL_ADMIN_ANSWER] = "npo", [CALL_START] = "pppon", [CALL_SHELL] = "x", [CALL_FEED] = "nr", [CALL_SET_LAYOUT] = "n",
    [CALL_REAL] = "pb", [CALL_SCREEN_OPEN] = "zz", [CALL_SCREEN_CLOSE] = ".", [CALL_SCREEN_SHOW] = "nnnn", [CALL_SCREEN_POINTER] = "n", [CALL_SCREEN_EVENT] = "a",
    [CALL_SCREEN_WAIT] = "nk", [CALL_CONSOLE_DRAW] = "y", [CALL_CONSOLE_PLACE] = "a", [CALL_CONSOLE_SIZE] = "nn", [CALL_CONSOLE_TEXT] = "nnb", [CALL_SHELL_FOLDER] = "b",
};
static uint32_t number(void) {
    switch (rnd() % 7) {
    case 0: return rnd();
    case 1: return -(rnd() % 5000);
    case 2: return rnd() % 70000;
    case 3: return 1u << rnd() % 32;
    case 4: return 0;
    default: return rnd() % 6;
    }
}
static uint32_t path(void) {
    static char made[4][300];
    static const char *const names[] = { "evil", "a", "b", "d", "e", "file", "drop", "there", "windows", "F", "..", ".", "", "lib", "web", "secret", "contents", "a.example",
        "\xce\xb3", "x\ny", "0123456789012345678901234567890123456789012345678901234567890123", "012345678901234567890123456789012345678901234567890123456789012" };
    char *t = made[rnd() % 4];
    size_t n = 0;
    static const char *const starts[] = { "/evil/", "/evil/", "/evil/d/", "/drop/", "/windows/", "/windows/F/", "/", "" };
    strlcpy(t, starts[rnd() % 8], 300);
    for (int i = rnd() % 60 ? rnd() % 3 : 12; i-- > 0;) {
        n = strlen(t);
        ksnprintf(t + n, 300 - n, "%s%s", names[rnd() % (sizeof names / sizeof *names)], i ? "/" : "");
    }
    return S(t);
}
static void fuzz(bool all) {                    /* else only those that programs with limits may not use: the others could delete the system */
    static uint32_t with[2];
    static struct user_shell line;
    static struct user_console draw;
    uint32_t more = 0;
    for (int calls = 0; calls < (all ? 30000 : 8000);) {
        uint32_t n = rnd() % CALLS, v[6] = { 0 }, size = rnd() % 5 ? rnd() % 300 : rnd() % sizeof buf;
        if ((!all && n < CALL_LEAVE) || (n == CALL_SCREEN_OPEN && rnd() % 20) || (n == CALL_SCREEN_CLOSE && rnd() % 20)) continue;
        if (!takes[n] || (n == CALL_MEMORY && rnd() % 50)) continue;
        int k = 0;
        for (const char *t = takes[n]; *t; t++) {
            uint32_t at = S(buf) + rnd() % (sizeof buf - size + 1);
            switch (*t) {
            case 'p': v[k++] = path(); break;
            case 'b': case 'r': v[k++] = at; v[k++] = size; break;
            case 'a': case 's': v[k++] = S(buf) + rnd() % 60000; break;
            case 'w': with[0] = at; with[1] = size; v[k++] = S(with); break;
            case 'h': v[k++] = rnd() % 30 ? rnd() % 24 : number(); break;
            case 'i': v[k++] = rnd() % 2 ? 0x08080808 : number(); break;
            case 't': v[k++] = sys(CALL_TIME, 0, 0, 0, 0, 0) / 10000 + rnd() % 3; break;
            case 'm': v[k++] = more++ < 20 ? rnd() % 20 : number(); break;
            case 'n': v[k++] = number(); break;
            case 'o': v[k++] = rnd() % 2 ? path() : 0; break;
            case 'k': v[k++] = rnd() % 3; break;
            case 'z': v[k++] = rnd() % 5 ? 640 + 8 * (rnd() % 60) : number(); break;
            case 'x': line = (struct user_shell){ path(), path(), rnd() % 2 ? path() : 0, rnd() % 2, path(), path(), at }; v[k++] = S(&line); break;
            case 'y': draw = (struct user_console){ number(), number(), number(), number(), number(), { number(), number(), number(), number() } }; v[k++] = S(&draw); break;
            default: k++;
            }
        }
        if (n == CALL_NET_OPEN || n == CALL_ABOUT) v[0] = rnd() % 5;
        if (n == CALL_START) v[4] &= ~LAUNCH_ADMIN;                  /* the console would ask for the password, as for CALL_PASSWORD */
        sys(n, v[0], v[1], v[2], v[3], v[4]);
        calls++;
    }
    print("done\n");
}
