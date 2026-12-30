#include "program.h"

/* Each command gets the rest of the line, with leading spaces removed. */
struct shell;
struct command { const char *name, *help; void (*run)(struct shell *sh, char *args); };
static const struct command commands[];
static void cmd_sudo(struct shell *sh, char *args);
static void cmd_exit(struct shell *sh, char *args);
static const struct command *find_command(const char *name);
static void cmd_history(struct shell *sh, char *args);
/* The one at the console, or one that runs a single line for a program: see shell_run. */
struct stage { char *text; char in[PATH_CAP], out[PATH_CAP]; bool from, to, append; };
#define EXPANDED 16384
struct shell {
    char cwd[PATH_CAP];
    struct stream *output;                      /* what a command shows goes to the next program or a file; NULL: the console */
    bool full;
    struct stream *all;                         /* where the line's output and all errors go; NULL: the console */
    const char *terminal;                       /* the window that it is for, or "" */
    struct stage stages[MAX_STAGES];
    char expanded[EXPANDED];
};
static struct shell console_shell = { .cwd = "/home", .terminal = "" };
const char *shell_folder(void) { return console_shell.cwd; }

/* Cuts the first word off *s and returns it, without its quotes. */
static char *next_word(char **s) {
    char *p = *s, quote = 0;
    while (*p == ' ') p++;
    char *word = p, *to = p;
    for (; *p && (quote || *p != ' '); p++) {
        if (quote ? *p == quote : *p == '"' || *p == '\'') quote = quote ? 0 : *p;
        else *to++ = *p;
    }
    if (*p) p++;
    while (*p == ' ') p++;
    *to = 0;
    *s = p;
    return word;
}

/* Whether this line may do that with a file. The limits of programs don't matter here: those can't use the shell. */
static bool may(const char *path, int what) { return rights_admin() || rights_allow(path, what, NULL, true); }
/* What went wrong with something in a folder of another computer; else NULL. */
static const char *far_problem(const char *path) {
    switch (far_is(path) ? far_last_error() : 0) {
    case 0: return NULL;
    case 2: return "no such file or folder";
    case FAR_INTERRUPTED: return "stopped";
    case FAR_DENIED: return "not allowed";
    case FAR_EXISTS: return "exists already";
    case 20: return "not a folder";
    case 21: return "is a folder";
    case 27: return "too large";
    case 39: return "the folder is not empty; rm -r removes all of it, for good";
    case 121: return "its computer refused; maybe its disk is full";
    default: return "its computer can't be reached";
    }
}
static void emit(struct shell *sh, const char *s, size_t n) {
    if (!sh->output) console_write(s, n);
    else if (!sh->full && stream_write(sh->output, s, n) == STREAM_FULL) {
        const char *path = stream_path(sh->output), *far = path ? far_problem(path) : NULL;
        sh->full = true;
        if (!sh->all) kprintf("%s\n", far ? far : "no room");
    }
}
static const char *why_not(const char *path) {          /* a file can't be read */
    const char *far = far_problem(path);
    if (far) return far;
    int size = fs_stat(path);
    return size == FS_DIR ? "is a folder" : size > 0 ? "too large" : "no such file";
}
static bool may_write(const char *path) { return may(path, fs_stat(path) == FS_NONE ? ADD : WRITE); }
#define REFUSED "only the administrator may do that. Put sudo in front of the line"

__attribute__((format(printf, 2, 3))) static void say(struct shell *sh, const char *fmt, ...) {
    char buf[LINE_CAP + 16];
    va_list ap;
    va_start(ap, fmt);
    kvsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    emit(sh, buf, strlen(buf));
}

/* Something is wrong: this never goes to the next program. */
__attribute__((format(printf, 2, 3))) static void complain(struct shell *sh, const char *fmt, ...) {
    char buf[LINE_CAP + 16];
    va_list ap;
    va_start(ap, fmt);
    kvsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    if (sh->all) stream_write(sh->all, buf, strlen(buf));
    else console_write(buf, strlen(buf));
}

static void cmd_help(struct shell *sh, char *args) {
    (void)args;
    for (const struct command *c = commands; c->name; c++) say(sh, "  %-9s %s\n", c->name, c->help);
    say(sh, "Programs in /bin (each explains itself with --help):\n  ");
    char *names = fs_list("/bin");
    int column = 0;
    for (char *p = names; p && *p;) {
        char *name = p;
        while (*p != '\n') p++;
        size_t len = p - name;
        *p++ = 0;
        if (len < 4 || memcmp(name + len - 3, ".py", 3)) continue;
        name[len - 3] = 0;
        if (find_command(name)) continue;
        if ((column += len) > 72) { say(sh, "\n  "); column = len; }
        say(sh, "%s ", name);
    }
    kfree(names);
    say(sh, "\n\npython    interactive Python, or: python <file> [arguments]\n"
            "file.py   runs that program\n"
            "a | b     gives what a prints to b; a > file, a >> file and b < file use files\n"
            "*.txt     stands for all names that fit; quotes keep 'a name' together\n"
            "sudo before a line does it as the administrator, for files outside of /home.\n"
            "End the line with & to run it in the background. Ctrl-C stops a program;\n"
            "Ctrl-\\ always stops it, at once. Edit files with: edit <file>\n"
            "Up and Down recall earlier lines. Tab completes names; twice, it lists them.\n");
}

static void cmd_clear(struct shell *sh, char *args) { (void)sh; (void)args; console_clear(); }
static void cmd_echo(struct shell *sh, char *args) {
    char *to = args, quote = 0;
    for (char *p = args; *p; p++) {
        if (quote ? *p == quote : *p == '"' || *p == '\'') quote = quote ? 0 : *p;
        else *to++ = *p;
    }
    emit(sh, args, to - args);
    emit(sh, "\n", 1);
}

static void cmd_pwd(struct shell *sh, char *args) { (void)args; say(sh, "%s\n", sh->cwd); }

static void cmd_uptime(struct shell *sh, char *args) {
    (void)args;
    uint32_t t = uptime_ticks();
    say(sh, "up %u.%02u seconds\n", t / TIMER_HZ, t % TIMER_HZ);
}

static void cmd_mem(struct shell *sh, char *args) {
    (void)args;
    struct mem_stats m = memory_stats();
    say(sh, "pages: %u free of %u (%u KiB free)\n", m.free_pages, m.total_pages, m.free_pages * 4);
    say(sh, "heap:  %u bytes used of %u\n", m.heap_used, m.heap_size);
}

static uint32_t memtest(void) {
    static uint8_t *slots[64];
    static uint32_t sizes[64];
    uint32_t seed = 12345, errors = 0;
    for (int i = 0; i < 20000 + 64; i++) {      /* the last 64 rounds only free */
        seed = seed * 1103515245 + 12345;
        int s = i < 20000 ? (int)((seed >> 16) % 64) : i - 20000;
        if (slots[s]) {
            for (uint32_t j = 0; j < sizes[s]; j++) errors += slots[s][j] != (uint8_t)(s + j);
            kfree(slots[s]);
            slots[s] = NULL;
        } else if (i < 20000) {
            sizes[s] = (seed >> 8) % 3000;
            slots[s] = kmalloc(sizes[s]);
            if (!slots[s]) { errors++; continue; }
            for (uint32_t j = 0; j < sizes[s]; j++) slots[s][j] = s + j;
        }
    }
    return errors;
}

static void cmd_memtest(struct shell *sh, char *args) {
    (void)args;
    uint32_t errors = 0;
    int32_t leaked = 1;
    for (int i = 0; i < 5 && leaked && !errors; i++) {      /* others, such as the network, may allocate meanwhile */
        uint32_t before = memory_stats().heap_used;
        errors += memtest();
        leaked = memory_stats().heap_used - before;
    }
    say(sh, "memtest: %s (%u errors, %d bytes leaked)\n", errors || leaked ? "FAILED" : "ok", errors, leaked);
}

static void cmd_ps(struct shell *sh, char *args) {
    (void)args;
    static const char *const states[] = { "unused", "ready", "running", "sleeping", "blocked", "dead" };
    struct task t;
    say(sh, "  PID  STATE     CPU(s)  MODE    NAME\n");
    for (int i = 0; i < MAX_TASKS; i++) {
        preempt_disable();                      /* else the program could be gone */
        bool there = task_info(i, &t), admin = there && t.program && ((struct program *)t.program)->admin;
        preempt_enable();
        if (there)
            say(sh, "%5d  %-8s %4u.%02u  %-6s  %s\n", t.pid, states[t.state], t.cpu_ticks / TIMER_HZ,
                    t.cpu_ticks % TIMER_HZ, !t.user ? "kernel" : admin ? "admin" : "user", t.name);
    }
}

static void cmd_kill(struct shell *sh, char *args) {
    int pid = 0;
    char *p = args;
    while (*p >= '0' && *p <= '9' && pid < 100000000) pid = pid * 10 + *p++ - '0';
    if (p == args || *p) complain(sh, "usage: kill <pid>\n");
    else if (!rights_over(pid)) complain(sh, "kill: " REFUSED "\n");
    else if (!task_kill(pid)) complain(sh, "cannot kill pid %d\n", pid);
}

/* Resolves the next word against the current folder; no word means the folder. */
static bool next_path(struct shell *sh, char **args, char out[PATH_CAP]) {
    if (path_join(sh->cwd, next_word(args), out)) return true;
    complain(sh, "bad path\n");
    return false;
}

static void list_one(struct shell *sh, const char *path, const char *name) {
    int size = fs_stat(path);
    if (size == FS_DIR) say(sh, "folder  %s/\n", name);
    else say(sh, "%6d  %s\n", size, name);
}

static void cmd_ls(struct shell *sh, char *args) {
    char path[PATH_CAP], full[PATH_CAP];
    bool several = false, first = true;
    while (*args == '-') next_word(&args);      /* ls -la is a habit from elsewhere */
    for (char *p = args; *p; p++) if (*p == ' ' && p[1]) several = true;
    do {
        const char *word = args;
        char *rest = args, *given = next_word(&rest);
        word = given;
        args = rest;
        if (!path_join(sh->cwd, word, path)) { complain(sh, "bad path\n"); return; }
        int there = fs_stat(path);
        if (there == FS_NONE || !may(path, LIST)) { complain(sh, "ls: no such file or folder: %s\n", word); continue; }
        if (there >= 0) { list_one(sh, path, word); first = false; continue; }
        if (several) say(sh, first ? "%s:\n" : "\n%s:\n", word);
        first = false;
        char *names = fs_list(path);
        for (char *p = names; p && *p;) {
            char *name = p;
            while (*p != '\n') p++;
            *p++ = 0;
            if (path_join(path, name, full)) list_one(sh, full, name);
        }
        kfree(names);
    } while (*args);
}

static void cmd_cd(struct shell *sh, char *args) {
    char path[PATH_CAP];
    if (!*args) strlcpy(path, fs_stat("/home") == FS_DIR ? "/home" : "/", sizeof path);
    else if (!next_path(sh, &args, path)) return;
    if (fs_stat(path) != FS_DIR || !may(path, LIST)) complain(sh, "no such folder\n");
    else strlcpy(sh->cwd, path, sizeof sh->cwd);
}

static void cmd_cat(struct shell *sh, char *args) {
    char path[PATH_CAP];
    size_t size;
    if (!*args) { complain(sh, "usage: cat <files>\n"); return; }
    while (*args) {
        char *word = next_word(&args);
        char *data = path_join(sh->cwd, word, path) && may(path, READ) ? fs_read(path, &size) : NULL;
        if (!data) { complain(sh, "cat: %s: %s\n", word, !may(path, READ) ? "not allowed" : why_not(path)); continue; }
        emit(sh, data, size);
        kfree(data);
    }
}

static void cmd_write(struct shell *sh, char *args) {
    char path[PATH_CAP];
    if (!*args) { complain(sh, "usage: write <file> <text>\n"); return; }
    if (!next_path(sh, &args, path)) return;
    if (!may_write(path)) { complain(sh, "write: " REFUSED "\n"); return; }
    if (!fs_write(path, args, strlen(args), false) || !fs_write(path, "\n", 1, true)) complain(sh, "write failed%s%s\n", far_problem(path) ? ": " : "", far_problem(path) ? far_problem(path) : "");
}

static void cmd_mkdir(struct shell *sh, char *args) {
    char path[PATH_CAP];
    if (!*args) complain(sh, "usage: mkdir <folders>\n");
    while (*args) {
        char *word = next_word(&args);
        if (!path_join(sh->cwd, word, path) || (fs_stat(path) == FS_NONE && !may(path, ADD))) complain(sh, "mkdir: " REFUSED "\n");
        else if (!fs_mkdir(path)) complain(sh, "mkdir: cannot create %s%s%s\n", word, far_problem(path) ? ": " : "", far_problem(path) ? far_problem(path) : "");
    }
}

/* All that is in a folder of another computer, one by one, and the folder. What a link leads to stays: only the link goes. */
static bool far_remove_all(const char *top) {
    char path[PATH_CAP], child[PATH_CAP];
    strlcpy(path, top, sizeof path);
    for (;;) {
        char *names = fs_list(path);
        if (!names) return false;
        bool deeper = false, ok = true;
        for (char *s = names, *end; *s && ok && !deeper; s = end + 1) {
            for (end = s; *end != '\n'; end++) { }
            *end = 0;
            ok = path_join(path, s, child) && (fs_remove(child) || (deeper = far_last_error() == 39));
        }
        kfree(names);
        if (!ok) return false;
        if (deeper) { strlcpy(path, child, sizeof path); continue; }
        if (!fs_remove(path)) return false;
        if (!strcmp(path, top)) return true;
        path_join(path, "..", child);
        strlcpy(path, child, sizeof path);
    }
}

static void cmd_rm(struct shell *sh, char *args) {
    char path[PATH_CAP];
    bool all = false;
    if (!*args) complain(sh, "usage: rm <files or folders>\n");
    while (*args) {
        char *word = next_word(&args);
        if (!strcmp(word, "-r") || !strcmp(word, "-f") || !strcmp(word, "-rf")) { all |= word[1] == 'r'; continue; }     /* a habit from elsewhere; only needed there */
        if (!path_join(sh->cwd, word, path) || (fs_stat(path) != FS_NONE && !may(path, REMOVE))) complain(sh, "rm: %s: " REFUSED "\n", word);
        else if (!fs_remove(path) && !(all && far_is(path) && far_last_error() == 39 && far_remove_all(path)))
            complain(sh, "rm: cannot remove %s%s%s\n", word, far_problem(path) ? ": " : "", far_problem(path) ? far_problem(path) : "");
    }
}

static void cmd_crash(struct shell *sh, char *args) {
    (void)sh;
    (void)args;
    *(volatile uint32_t *)4 = 1;
}

static void cmd_sync(struct shell *sh, char *args) {
    (void)args;
    if (!store_sync()) complain(sh, "not saved: %s\n", store_state == STORE_NONE ? "there is no disk" :
                               store_state == STORE_ON ? "interrupted" : "the disk can't be used");
}

static void cmd_reboot(struct shell *sh, char *args) {
    (void)sh;
    (void)args;
    store_sync();
    asm volatile("cli");
    while (inb(0x64) & 2) { }
    outb(0x64, 0xFE);                           /* keyboard controller resets the CPU */
    for (;;) asm volatile("hlt");
}

void machine_off(void) {
    store_sync();
    outw(0x604, 0x2000);                        /* QEMU's ACPI power-off port */
}

static void cmd_poweroff(struct shell *sh, char *args) {
    (void)args;
    machine_off();
    complain(sh, "power-off not supported here\n");
}

static const struct command commands[] = {
    { "help", "list commands", cmd_help },
    { "clear", "clear the screen", cmd_clear },
    { "echo", "print text", cmd_echo },
    { "uptime", "time since boot", cmd_uptime },
    { "mem", "memory usage", cmd_mem },
    { "memtest", "stress the heap allocator", cmd_memtest },
    { "ps", "list tasks", cmd_ps },
    { "kill", "stop a program: kill <pid>", cmd_kill },
    { "ls", "list folders: ls [folders or files]", cmd_ls },
    { "pwd", "show the current folder", cmd_pwd },
    { "cd", "change folder: cd <folder>", cmd_cd },
    { "mkdir", "create folders", cmd_mkdir },
    { "cat", "show files: cat <files>", cmd_cat },
    { "write", "create a file: write <file> <text>", cmd_write },
    { "rm", "delete files, and folders with their contents", cmd_rm },
    { "sudo", "do a line as the administrator: sudo <line>; alone: all lines, until exit", cmd_sudo },
    { "exit", "end that", cmd_exit },
    { "history", "list the lines typed before", cmd_history },
    { "crash", "write through a null pointer", cmd_crash },
    { "sync", "save all files to the disk now", cmd_sync },
    { "reboot", "restart the machine", cmd_reboot },
    { "poweroff", "exit the emulator", cmd_poweroff },
    { 0 },
};

/* ---- running a line: pipes, files, wildcards ---- */
/* Matches * (anything), ? (one character) and the rest literally. */
static bool fits(const char *pattern, const char *name) {
    const char *star = NULL, *back = NULL;
    while (*name) {
        if (*pattern == '*') { star = ++pattern; back = name; continue; }
        if (*pattern == '?' || *pattern == *name) {
            const char *end = name + 4;
            if (*pattern == '?') utf8_next(&name, end); else name++;
            pattern++;
            continue;
        }
        if (!star) return false;
        pattern = star;
        name = ++back;
    }
    while (*pattern == '*') pattern++;
    return !*pattern;
}

/* Replaces words like *.txt with the names that fit, or leaves them if there are none. */
static bool expand(struct shell *sh, char *text) {
    size_t n = 0;
    for (char *p = text; *p;) {
        char *word = p, quote = 0;
        bool wild = false, quoted = false;
        if (*p == ' ') { if (n + 1 < EXPANDED) sh->expanded[n++] = *p++; else return false; continue; }
        for (; *p && (quote || *p != ' '); p++) {
            if (quote ? *p == quote : *p == '"' || *p == '\'') { quote = quote ? 0 : *p; quoted = true; }
            else if (*p == '*' || *p == '?') wild = true;
        }
        size_t len = p - word, before = n;
        if (wild && !quoted && len < PATH_CAP) {
            char given[PATH_CAP], path[PATH_CAP], *pattern = given;
            memcpy(given, word, len);
            given[len] = 0;
            for (char *c = given; *c; c++) if (*c == '/') pattern = c + 1;
            size_t prefix = pattern - given;
            char kept = *pattern;
            *pattern = 0;
            char *names = path_join(sh->cwd, given, path) && may(path, LIST) ? fs_list(path) : NULL;
            *pattern = kept;
            for (char *name = names, *end; name && *name; name = end + 1) {
                bool odd = false;
                for (end = name; *end != '\n'; end++)
                    if (*end == ' ' || *end == '\'' || *end == '"' || *end == '&') odd = true;
                *end = 0;
                if (!fits(pattern, name) || (*name == '.' && *pattern != '.')) continue;
                if (n + prefix + (end - name) * 5 + 4 > EXPANDED) { kfree(names); return false; }
                if (n > before) sh->expanded[n++] = ' ';
                if (odd) sh->expanded[n++] = '"';
                memcpy(sh->expanded + n, given, prefix);
                n += prefix;
                for (const char *c = name; *c; c++) {
                    if (*c == '"') { memcpy(sh->expanded + n, "\"'\"'\"", 5); n += 5; }
                    else sh->expanded[n++] = *c;
                }
                if (odd) sh->expanded[n++] = '"';
            }
            kfree(names);
        }
        if (n > before) continue;
        if (n + len >= EXPANDED) return false;
        memcpy(sh->expanded + n, word, len);
        n += len;
    }
    sh->expanded[n] = 0;
    return true;
}

/* Takes the line apart at | and < > >>. Returns the number of stages, 0 if it is wrong. */
static int split(struct shell *sh, char *line, struct stage *stages, bool *background) {
    int count = 0;
    char quote = 0, *p = line;
    *background = false;
    for (;;) {
        if (count == MAX_STAGES) { complain(sh, "at most %d programs in a line\n", MAX_STAGES); return 0; }
        struct stage *s = &stages[count++];
        memset(s, 0, sizeof *s);
        while (*p == ' ') p++;
        s->text = p;
        for (; *p && (quote || *p != '|'); p++) {
            if (quote ? *p == quote : *p == '"' || *p == '\'') { quote = quote ? 0 : *p; continue; }
            if (quote || (*p != '<' && *p != '>')) continue;
            bool to = *p == '>', append = to && p[1] == '>';
            char *start = p, *rest = p + 1 + append;
            while (*rest == ' ') rest++;
            char *end = rest, q = 0;
            for (; *end && (q || (*end != ' ' && *end != '|' && *end != '<' && *end != '>')); end++)
                if (q ? *end == q : *end == '"' || *end == '\'') q = q ? 0 : *end;
            char word[PATH_CAP + 8], *w = word;
            size_t len = end - rest;
            if (len >= sizeof word) { complain(sh, "bad path\n"); return 0; }
            memcpy(word, rest, len);
            word[len] = 0;
            char *name = next_word(&w);
            if (!*name || !path_join(sh->cwd, name, to ? s->out : s->in)) { complain(sh, "%c needs a file\n", *start); return 0; }
            if (to) s->to = true, s->append = append; else s->from = true;
            memset(start, ' ', end - start);
            p = end - 1;
        }
        char *end = p, *last = p;
        while (last > s->text && last[-1] == ' ') last--;
        bool more = *p == '|';
        if (!more && last > s->text && last[-1] == '&' && !quote) {
            *background = true;
            last--;
            while (last > s->text && last[-1] == ' ') last--;
        }
        p = more ? end + 1 : end;
        *last = 0;
        if (last == s->text) {
            if (count == 1 && !more && !s->to && !s->from) return 0;
            complain(sh, "a program is missing\n");
            return 0;
        }
        if (!more) return count;
    }
}

/* Finds the program file; path stays empty for interactive Python. */
static bool find_program(struct shell *sh, const char *name, char **args, char path[PATH_CAP]) {
    char file[PATH_CAP];
    size_t len = strlen(name);
    bool found;
    if (len > 3 && !strcmp(name + len - 3, ".py")) {
        found = path_join(sh->cwd, name, path);
    } else {
        ksnprintf(file, sizeof file, "%s.py", name);
        found = path_join("/bin", file, path);
    }
    if (!strcmp(name, "python")) {              /* python [file] [arguments] */
        path[0] = 0;
        if (**args && **args != '-') {
            const char *file = next_word(args);
            if (!path_join(sh->cwd, file, path) || fs_stat(path) < 0 || !may(path, READ)) { complain(sh, "python: no such file: %s\n", file); return false; }
        }
        return true;
    }
    if (found && fs_stat(path) >= 0 && may(path, READ)) return true;
    complain(sh, "unknown command '%s' (try 'help')\n", name);
    return false;
}

static const struct command *find_command(const char *name) {
    const struct command *c = commands;
    while (c->name && strcmp(c->name, name)) c++;
    return c->name ? c : NULL;
}

/* Only at the console: they are about it, or stop everything. */
static bool for_console(const struct command *c) {
    return c->run == cmd_clear || c->run == cmd_memtest || c->run == cmd_crash || c->run == cmd_reboot || c->run == cmd_poweroff;
}

/* Starts the programs of a line, and does its commands. in: what the first one reads; NULL: the
 * console. Returns the number of programs; pids has a place for each part of the line. */
static int start_line(struct shell *sh, char *line, struct stream *in, int pids[MAX_STAGES], bool *background) {
    *background = false;
    if (!memcmp(line, "write ", 6)) {           /* its text may contain anything */
        char *args = line + 6;
        while (*args == ' ') args++;
        cmd_write(sh, args);
        stream_close(in, false);
        return 0;
    }
    int count = split(sh, line, sh->stages, background), started = 0;
    struct stream *next = NULL;
    for (int i = 0; i < count; i++, in = next, next = NULL) {
        struct stage *s = &sh->stages[i];
        if (!expand(sh, s->text)) { complain(sh, "too many names\n"); break; }
        char *args = sh->expanded, *name = s->text;
        strlcpy(name, next_word(&args), strlen(s->text) + 1);
        const struct command *c = find_command(name);
        if (c && c->run == cmd_cat && (!*args || *args == '-')) c = NULL;    /* /bin/cat.py can do more */

        struct stream *out = NULL;
        bool ok = true;
        if (sh->all && c && for_console(c)) { complain(sh, "%s: only in the Terminal\n", name); ok = false; }
        if (s->from) {
            stream_close(in, false);
            if (!(in = may(s->in, READ) ? stream_from_file(s->in) : NULL)) { complain(sh, "cannot read %s\n", s->in); ok = false; }
        }
        if (i < count - 1 && !(next = stream_pipe(c != NULL))) { complain(sh, "not enough memory\n"); ok = false; }
        if (s->to) {
            stream_close(next, true);           /* the next program finds an empty input */
            bool allowed = may_write(s->out);
            if (ok && !(out = allowed ? stream_to_file(s->out, s->append) : NULL)) { complain(sh, "cannot write %s%s%s\n", s->out, allowed && !far_problem(s->out) ? "" : ": ", !allowed ? REFUSED : far_problem(s->out) ? far_problem(s->out) : ""); ok = false; }
        } else if (next) out = next;
        else stream_share(out = sh->all, true);

        char path[PATH_CAP];
        if (!ok) stream_close(out, true), stream_close(in, false);
        else if (c) {
            sh->output = out;
            sh->full = false;
            c->run(sh, args);
            sh->output = NULL;
            stream_close(out, true);
            stream_close(in, false);
        } else if (!find_program(sh, name, &args, path)) {
            stream_close(out, true);
            stream_close(in, false);
        } else {
            stream_share(sh->all, true);
            pids[i] = program_start(path, args, sh->cwd, in, out, sh->all, NULL, *background ? "" : sh->terminal,
                                    sh == &console_shell && !*background ? &pipeline[i] : NULL, rights_admin());
            if (pids[i] < 0) { complain(sh, "cannot start program\n"); pids[i] = 0; }
            else started++;
        }
    }
    stream_close(in, false);                    /* only after a break, or if the line is wrong */
    return started;
}

/* "sudo LINE": returns the rest, or NULL for another line. */
static char *after_sudo(char *line) {
    while (*line == ' ') line++;
    if (memcmp(line, "sudo", 4) || (line[4] && line[4] != ' ')) return NULL;
    for (line += 4; *line == ' '; line++) { }
    return *line == '-' ? NULL : line;          /* --help */
}

static const char *refused(int answer) {
    return answer == START_NOBODY ? "sudo: nobody can be asked for the password now\n" : "sudo: nothing was done\n";
}

/* These two come here only where they aren't alone in the line, or in a line for a program. */
static void cmd_sudo(struct shell *sh, char *args) {
    (void)args;
    say(sh, "sudo LINE: does the line as the administrator, with all its pipes and files. It must be at the start.\nsudo alone, in the Terminal: for all lines, until exit. passwd changes the password.\n");
}
static void cmd_exit(struct shell *sh, char *args) {
    (void)args;
    if (sh != &console_shell || !shell_admin) complain(sh, "exit: there is nothing to end. poweroff ends Plan Π\n");
    else shell_admin = false;
}

static void run_plain(char *line);
static void run_line(char *line) {
    shell_stopped = false;
    char *rest = after_sudo(line);
    if (!rest || shell_admin) { if (!rest || *rest) run_plain(rest ? rest : line); return; }
    raw_keys = false;
    int answer = admin_ask(*rest ? rest : "all lines here, until exit", false);
    if (answer) { kprintf("%s", refused(answer)); return; }
    shell_admin = true;
    if (!*rest) return;
    run_plain(rest);
    shell_admin = false;
}

static void run_plain(char *line) {
    struct shell *sh = &console_shell;
    int pids[MAX_STAGES] = { 0 };
    bool background;
    raw_keys = console_positioned = false;
    int started = start_line(sh, line, NULL, pids, &background);
    if (background) {
        for (int i = 0; i < MAX_STAGES; i++) if (pids[i]) kprintf("started pid %d\n", pids[i]);
        return;
    }
    if (!started) return;
    for (int i = MAX_STAGES - 1; i >= 0; i--) {
        if (!pids[i]) continue;
        task_run_foreground(pids[i]);
        if (task_exit_status(pids[i]) == STATUS_KILLED) {
            if (console_positioned) { console_style(GREY, 0); console_clear(); console_positioned = false; }
            kprintf("%s: stopped\n", sh->stages[i].text);
        }
    }
    for (int i = 0; i < MAX_STAGES; i++) pipeline[i] = 0;
    console_style(GREY, 0);
    if (console_positioned) console_clear();
}

/* Runs a line for a program, which goes on at once. folder: where, and then where a cd has led. All
 * that is shown goes to the file "out". The first program reads the file "in", or feed; or nothing if both
 * are NULL. terminal: the window that this is for, or "". */
static bool run_for(const char *line, char folder[PATH_CAP], const char *in, struct stream *feed, const char *out, const char *terminal, int pids[MAX_STAGES]) {
    size_t length = strlen(line) + 8;           /* "write " is looked for */
    struct shell *sh = kmalloc(sizeof *sh);
    char *copy = kmalloc(length);
    struct stream *all = stream_to_file(out, false), *from = feed ? feed : in ? stream_from_file(in) : stream_pipe(false);
    bool background, ok = sh && copy && all && from;
    if (ok) {
        if (!in && !feed) stream_close(from, true);     /* there is nothing to read */
        memset(sh, 0, sizeof *sh);
        memset(copy, 0, length);
        strlcpy(copy, line, length);
        strlcpy(sh->cwd, folder, sizeof sh->cwd);
        sh->all = all;
        sh->terminal = terminal;
        start_line(sh, copy, from, pids, &background);
        strlcpy(folder, sh->cwd, PATH_CAP);
    } else if (from) {
        if (!in && !feed) stream_close(from, true);
        stream_close(from, false);
    }
    stream_close(all, true);
    kfree(copy);
    kfree(sh);
    return ok;
}

bool shell_run(const char *line, char folder[PATH_CAP], const char *in, struct stream *feed, const char *out, const char *terminal, int pids[MAX_STAGES]) {
    char copy[LINE_CAP + 8] = "", *rest;
    struct program *p = task_program();
    strlcpy(copy, line, LINE_CAP);
    if (p->admin || !(rest = after_sudo(copy)) || !*rest) return run_for(p->admin && (rest = after_sudo(copy)) && *rest ? rest : line, folder, in, feed, out, terminal, pids);
    int answer = admin_ask(rest, false);
    if (answer) {
        struct stream *all = stream_to_file(out, false);
        const char *text = refused(answer);
        if (all) stream_write(all, text, strlen(text));
        stream_close(all, true);
        stream_close(feed, false);
        return true;
    }
    p->acting = true;                           /* only this one line: the program itself doesn't run meanwhile */
    bool ok = run_for(rest, folder, in, feed, out, terminal, pids);
    p->acting = false;
    return ok;
}

/* ---- Tab ---- */
struct matches {
    const char *start;                          /* what the names must begin with */
    size_t len;
    char common[NAME_CAP + 2];                  /* what all that do begin with */
    int count, width, column;
    bool print, only_folder;
};

static void match(struct matches *m, const char *name, size_t len, bool folder) {
    if (len < m->len || len >= NAME_CAP || memcmp(name, m->start, m->len)) return;
    for (size_t i = 0; i < len; i++) if (name[i] == ' ' || name[i] == '\'' || name[i] == '"') return;  /* would need quotes */
    if (m->print) {
        if (m->column + m->width > console_columns()) { kputc('\n'); m->column = 0; }
        console_write(name, len);
        for (int i = utf8_length(name, len); i < m->width; i++, folder = false) kputc(folder ? '/' : ' ');
        m->column += m->width;
        return;
    }
    if (!m->count++) {
        memcpy(m->common, name, len);
        m->common[len] = 0;
    } else {
        size_t same = 0;
        while (same < len && m->common[same] == name[same]) same++;
        while (same && (m->common[same] & 0xC0) == 0x80) same--;    /* not half a character */
        m->common[same] = 0;
    }
    m->only_folder = folder;
    int cells = utf8_length(name, len) + 3;
    if (cells > m->width) m->width = cells;
}

static bool is_program(const char *name, size_t len) { return len > 3 && !memcmp(name + len - 3, ".py", 3); }

static bool is_command(const char *name, size_t len) {
    for (const struct command *c = commands; c->name; c++)
        if (strlen(c->name) == len && !memcmp(c->name, name, len)) return true;
    return false;
}

enum { ALL, FOLDERS, PROGRAMS, BIN };           /* BIN: programs, without their .py */

static void match_files(struct matches *m, const char *folder, int kind) {
    char full[PATH_CAP];
    char *names = may(folder, LIST) ? fs_list(folder) : NULL;
    for (char *p = names; p && *p;) {
        char *name = p;
        while (*p != '\n') p++;
        size_t len = p - name;
        *p++ = 0;
        bool is_folder = path_join(folder, name, full) && fs_stat(full) == FS_DIR;
        if (kind == BIN) {
            if (!is_folder && is_program(name, len) && !is_command(name, len - 3)) match(m, name, len - 3, false);
        } else if (is_folder || kind == ALL || (kind == PROGRAMS && is_program(name, len))) {
            match(m, name, len, is_folder);
        }
    }
    kfree(names);
}

/* Finds what the word before pos may become: a command, a program or a file. */
static void find_matches(struct matches *m, const char *line, size_t pos) {
    char folder[PATH_CAP], path[PATH_CAP];
    size_t first = 0, word = pos, name;
    for (size_t i = 0; i < pos; i++) if (line[i] == '|') first = i + 1;     /* the program that is being typed */
    while (line[first] == ' ') first++;
    while (word && line[word - 1] != ' ') word--;
    for (name = pos; name > word && line[name - 1] != '/'; name--) { }
    m->start = line + name;
    m->len = pos - name;
    if (name - word >= sizeof folder) return;
    memcpy(folder, line + word, name - word);
    folder[name - word] = 0;
    if (!path_join(console_shell.cwd, folder, path)) return;

    int kind = ALL;
    if (word <= first) {
        kind = PROGRAMS;
        if (name == word) {
            for (const struct command *c = commands; c->name; c++) match(m, c->name, strlen(c->name), false);
            match(m, "python", 6, false);
            match_files(m, "/bin", BIN);
        }
    } else if (!memcmp(line + first, "cd ", 3)) {
        kind = FOLDERS;
    } else if (!memcmp(line + first, "python ", 7)) {
        size_t second = first + 7;
        while (line[second] == ' ') second++;
        if (word <= second) kind = PROGRAMS;    /* after the program, any file */
    }
    match_files(m, path, kind);
}

static bool complete(const char *line, size_t pos, char *add) {
    struct matches m = { 0 };
    find_matches(&m, line, pos);
    if (!m.count) return false;
    strlcpy(add, m.common + m.len, NAME_CAP + 2);
    if (m.count == 1) strlcpy(add + strlen(add), m.only_folder ? "/" : " ", 2);
    return *add;
}

static bool list_matches(const char *line, size_t pos) {
    struct matches m = { 0 };
    find_matches(&m, line, pos);
    if (!m.count) return false;
    m.print = true;
    kputc('\n');
    find_matches(&m, line, pos);
    kputc('\n');
    return true;
}

/* ---- history ---- */
#define HISTORY 100
static char history[HISTORY][LINE_CAP];
static unsigned lines_typed;                    /* line number n is in history[n % HISTORY] */

static const char *recall(int age) {
    return (unsigned)age > lines_typed || age > HISTORY ? NULL : history[(lines_typed - age) % HISTORY];
}

static void remember(const char *line) {
    const char *last = recall(1);
    if (last && !strcmp(last, line)) return;
    strlcpy(history[lines_typed++ % HISTORY], line, LINE_CAP);
}

static void cmd_history(struct shell *sh, char *args) {
    (void)args;
    for (unsigned n = lines_typed > HISTORY ? lines_typed - HISTORY : 0; n < lines_typed; n++)
        say(sh, "%5u  %s\n", n + 1, history[n % HISTORY]);
}

static void prompt(void) {
    console_color(GREEN);
    kprintf("planpi:%s", console_shell.cwd);
    if (shell_admin) { console_color(RED); kprintf(" (administrator)"); console_color(GREEN); }
    kprintf("> ");
    console_color(GREY);
}

/* ---- the start: rio, the desktop or only this console, after a few seconds in which a key chooses another one ---- */
static const char *const starts[] = { "rio", "desktop", "console" };
enum { WITH_CONSOLE = 2 };

static int choose_start(void) {
    char value[16];
    int with = 0, seconds = 4;
    if (setting("start", value, sizeof value))  /* "text", as it was before 0.43, counts as not chosen */
        for (int i = 0; i <= WITH_CONSOLE; i++) if (!strcmp(value, starts[i])) with = i;
    if (setting("wait", value, sizeof value) && *value >= '0' && *value <= '9') {
        seconds = 0;
        for (const char *p = value; *p >= '0' && *p <= '9' && seconds < 60; p++) seconds = seconds * 10 + *p - '0';
        if (seconds > 60) seconds = 60;
    }
    if (!seconds) return with;
    kprintf("Starting %s. Another one: press 1 rio, 2 desktop, 3 console. Enter: at once.\n", starts[with]);
    for (int left = seconds; left; left--) {
        kprintf("%d ", left);
        for (uint32_t from = uptime_ticks(); uptime_ticks() - from < TIMER_HZ; task_sleep(50)) {
            while (key_ready()) {
                int key = read_key(), chosen = key == '\n' ? with : key == 27 || key == 3 ? WITH_CONSOLE : key >= '1' && key <= '3' ? key - '1' : -1;
                if (chosen < 0) continue;
                kprintf("%s\n\n", starts[chosen]);
                return chosen;
            }
        }
    }
    kprintf("\n\n");
    return with;
}

void shell_main(void *arg) {
    (void)arg;
    static char line[LINE_CAP];
    static const struct line_hooks hooks = { recall, complete, list_matches, prompt, NULL };
    char start[16];
    if (setting("ftp", start, sizeof start) && !strcmp(start, "on")) { strlcpy(line, "/bin/ftpd.py &", sizeof line); run_line(line); }
    if (setting("machines", start, sizeof start) && !strcmp(start, "on")) { strlcpy(line, "/bin/linkd.py &", sizeof line); run_line(line); strlcpy(line, "/bin/startd.py &", sizeof line); run_line(line); }
    int with = admin_from_outside || console_from_outside ? WITH_CONSOLE : choose_start();
    if (with != WITH_CONSOLE) { ksnprintf(line, sizeof line, "desktop %s", starts[with]); run_line(line); }
    else kprintf("Plan Π is a test system: don't trust it when it is connected to other computers,\nor with your email.\n");
    if (admin_from_outside) { shell_admin = true; kprintf("Started with \"admin\": this shell is the administrator's, without a password, until \"exit\". passwd sets a new one.\n"); }
    for (;;) {
        task_reap();                            /* what has ended isn't in /proc any more */
        prompt();
        if (edit_line(line, sizeof line, &hooks) < 0) continue;
        char *p = line;
        while (*p == ' ') p++;
        if (*p) remember(line);
        if (*p) run_line(p);
    }
}
