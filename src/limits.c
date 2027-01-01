/* What a program may do. A program /apps/x.py is limited if there is a file
 * /limits/apps/x.py; then it may do nothing but what the lines there allow:
 *
 *     read: /lib /home/browser       these files, or what is in these folders
 *     write: /home/browser           change, create and delete; the folder itself stays
 *     add: /home/downloads           new files, without changing those that are there
 *     own: /windows             folders of its own there, with full rights in them
 *     serve: /far             answer for folders of its own there: files of other computers (far.c)
 *     windows: private        other programs can't look into its windows, or type there
 *     memory: 96 25%          MB that it can have, or a part of the RAM, whichever is more. Otherwise 48, or an eighth of the RAM
 *     network: internet       connect to public addresses; "yes": to any, such as those at home
 *
 * A space can have limits as well (spaces.c): then its programs are limited even without such a file,
 * and if there is one, both must allow something.
 *
 * The kernel applies them when the program starts; it can't be asked for more later.
 * Starting and stopping programs, the screen and the keyboard layout are never allowed.
 *
 * All other programs, and the shell, can read everything and change what /limits/everyone says:
 *
 *     write: /home /windows     what is in these folders
 *     read: /home/diary         but not this
 *     hide: /home/secret        this can't even be read
 *
 * What is hidden there stays so for programs with a file of their own, unless that names it. /ftp/key always is.
 *
 * The longest path that fits counts. That file has its effect at once, also for programs that run.
 * Only the administrator (admin.c) isn't held to it. */
#include "node.h"
#include "program.h"

enum kind { READS, WRITES, ADDS, OWNS, NETWORK, HIDES, WINDOWS, SERVES, MEMORY, KINDS };
#define EVERYONE "/limits/everyone"
#define KEY "/ftp/key"                           /* the FTP server's: hidden whatever that file says, as older ones don't */
static const char usual[] = "write: /home /windows /clipboard /tmp /far /net\n";     /* if that file is missing */
#define MAX_RULES 24
struct limits {
    const struct view *view;                    /* the space, if it has limits */
    bool file;                                  /* whether there are rules; without, only the space counts */
    bool private;                               /* its windows are only for itself and the desktop */
    bool mistake;                               /* some of it can't be used */
    int network;
    int memory, part;                           /* in MB; percent of the RAM; 0: as usual */
    int count;
    struct { enum kind kind; char path[96]; } rules[MAX_RULES];
};

static struct limits *understand(const char *text) {
    static const char *const names[KINDS] = { "read:", "write:", "add:", "own:", "network:", "hide:", "windows:", "serve:", "memory:" };
    char path[PATH_CAP], word[96];
    struct limits *l = kmalloc(sizeof *l);
    if (!l) return NULL;
    memset(l, 0, sizeof *l);
    l->file = true;
    for (const char *s = text; *s;) {
        int kind = -1;
        while (*s && *s != '\n') {              /* the words of a line */
            size_t n = 0;
            while (*s == ' ') s++;
            for (; *s && *s != ' ' && *s != '\n'; s++) if (n < sizeof word) word[n++] = *s;
            if (!n) continue;
            if (n == sizeof word) { l->mistake = true; continue; }     /* too long: as if it weren't there */
            word[n] = 0;
            if (kind < 0) {
                for (int i = 0; i < KINDS; i++) if (!strcmp(word, names[i])) kind = i;
                if (kind < 0) while (*s && *s != '\n') s++;
            } else if (kind == NETWORK) {
                l->network = !strcmp(word, "yes") ? NET_ALL : !strcmp(word, "internet") ? NET_INTERNET : NET_NONE;
            } else if (kind == WINDOWS) {
                if (!strcmp(word, "private")) l->private = true;
            } else if (kind == MEMORY) {
                int mb = 0;
                bool part = word[n - 1] == '%';
                if (part) word[n - 1] = 0;
                for (const char *c = word; *c; c++) mb = *c >= '0' && *c <= '9' && mb >= 0 && mb < 1000 ? mb * 10 + *c - '0' : -1;
                if (part) { if (mb >= 1 && mb <= 100) l->part = mb; else l->mistake = true; }
                else if (mb >= 1 && mb <= (int)((USER_HEAP_END - USER_HEAP) >> 20)) l->memory = mb; else l->mistake = true;
            } else if (l->count < MAX_RULES && word[0] == '/' && path_join("/", word, path) && strlen(path) < sizeof word) {
                l->rules[l->count].kind = kind;
                strlcpy(l->rules[l->count++].path, path, sizeof word);
            } else l->mistake = true;
        }
        if (*s) s++;
    }
    return l;
}

static bool load_file(const char *program, struct limits **out) {
    char path[PATH_CAP];
    *out = NULL;
    if (!*program) return true;                 /* interactive Python */
    if (strlen(program) + 8 >= PATH_CAP) return false;
    ksnprintf(path, sizeof path, "/limits%s", program);
    if (fs_stat(path) == FS_NONE) return true;
    size_t size;
    char *text = fs_read(path, &size);
    struct limits *l = text ? understand(text) : NULL;
    if (!l) { kfree(text); return false; }
    kfree(text);
    *out = l;
    return true;
}

bool limits_load(const char *program, const struct view *v, struct limits **out) {
    if (!load_file(program, out)) return false;
    int network = view_limits(v);
    if (network < 0) return true;
    struct limits *l = *out;
    if (!l) {
        l = *out = kmalloc(sizeof *l);
        if (!l) return false;
        memset(l, 0, sizeof *l);
        l->network = network;
    }
    l->view = v;
    if (network < l->network) l->network = network;
    return true;
}

bool limits_own(const struct limits *l) { return l && l->file; }

size_t limits_memory(const struct limits *l) {
    size_t ram = memory_stats().total_pages, most = USER_HEAP_END - USER_HEAP;       /* 2 GiB of RAM is more than half of what size_t can say */
    size_t part = ram / 100 * (l && l->part ? l->part : 12) * PAGE_SIZE, least = l && l->memory ? (size_t)l->memory << 20 : USER_USUAL;
    if (l && l->memory && !l->part) return least;
    return part > most ? most : part > least ? part : least;
}
bool limits_network(const struct limits *l) { return !l || l->network != NET_NONE; }

/* Addresses that aren't somewhere on the internet: this computer, the one it runs on, those near it. */
static bool is_private(uint32_t ip) {
    int a = ip & 255, b = ip >> 8 & 255, c = ip >> 16 & 255;
    return a == 0 || a == 10 || a == 127 || a >= 224 || (a == 100 && b >= 64 && b < 128) || (a == 169 && b == 254)
        || (a == 172 && b >= 16 && b < 32) || (a == 192 && b == 168) || (a == 192 && b == 0 && c == 0) || (a == 198 && (b == 18 || b == 19));
}

/* ip: the lowest byte is the first number. 0: to wait for others to connect. */
bool limits_address(const struct limits *l, uint32_t ip) {
    return !l || l->network == NET_ALL || (l->network == NET_INTERNET && !is_private(ip));
}

/* 0: path isn't in there; 1: it is; 2: it is the very same. */
static int within(const char *path, const char *folder) {
    size_t n = strlen(folder);
    if (n == 1) return path[1] ? 1 : 2;
    if (strlen(path) < n || memcmp(path, folder, n)) return 0;
    return !path[n] ? 2 : path[n] == '/';
}

bool limits_makes_owned(const struct limits *l, const char *path) {
    if (l && l->view && !view_makes_owned(l->view, path)) return false;
    if (l && !l->file) return true;
    for (int i = 0; l && i < l->count; i++) {
        const char *folder = l->rules[i].path;
        if (l->rules[i].kind != OWNS || within(path, folder) != 1) continue;
        const char *rest = path + strlen(folder) + (folder[1] != 0);
        while (*rest && *rest != '/') rest++;
        if (!*rest) return true;                /* directly in the folder */
    }
    return false;
}

bool limits_serves(const struct limits *l, const char *path) {
    for (int i = 0; l && !l->view && i < l->count; i++) if (l->rules[i].kind == SERVES && within(path, l->rules[i].path) == 1) return true;
    return false;
}

bool limits_room(size_t size) {                 /* the last quarter of the space is for the others */
    uint32_t total, left = fs_space(&total);
    return fs_count < FS_MAX - FS_MAX / 4 && left >= total / 4 && size / 1024 <= left - total / 4;
}

/* ---- the rights of programs that aren't the administrator's ---- */
bool shell_admin;

struct program *program_of(int pid) {
    struct task t;
    for (int i = 0; i < MAX_TASKS; i++) if (task_info(i, &t) && t.pid == pid) return t.program;
    return NULL;
}

bool rights_admin(void) {
    const struct program *p = task_program();
    return p ? p->admin || p->acting : shell_admin;
}

/* The desktop is trusted: nobody but the administrator can change that program file, so it does what it is meant to. */
bool desktop_runs(void) {
    preempt_disable();
    const struct program *p = screen_owner ? program_of(screen_owner) : NULL;
    bool ok = p && !p->view && !strcmp(p->path, "/bin/desktop.py");
    preempt_enable();
    return ok;
}

static bool is_desktop(void) { return task_program() && screen_owner == task_pid() && desktop_runs(); }

bool rights_over(int pid) {
    if (rights_admin()) return true;
    preempt_disable();
    const struct program *p = program_of(pid);
    bool admin = p && p->admin;
    preempt_enable();
    return !admin || is_desktop();              /* which does it when the user closes a window */
}

/* The windows of the administrator's programs, and private ones: others can't see what is typed there, or click. */
static bool window_allows(const char *path, int what) {
    int owner = within(path, "/windows") == 1 ? fs_owner(path) : 0;
    if (owner <= 0 || owner == task_pid() || !(what & ~(LOOK | LIST))) return true;
    preempt_disable();
    const struct program *p = program_of(owner);
    bool gone = !p, admin = p && (p->admin || (p->limits && p->limits->private));
    preempt_enable();
    return gone ? !(what & ~(LOOK | LIST | REMOVE)) || is_desktop() : !admin || is_desktop();
}

/* The file as it is now. With preemption off: it may be replaced. */
static const struct limits *everyone(void) {
    static struct limits *now;
    static uint32_t seen;
    uint32_t changes = fs_changes(EVERYONE);
    if (now && changes == seen) return now;
    size_t size;
    char *text = changes ? fs_read(EVERYONE, &size) : NULL;
    struct limits *l = understand(text ? text : usual);
    kfree(text);
    if (l) {
        kfree(now);
        now = l;
        seen = changes;
        if (l->mistake) kprintf(EVERYONE ": some of it can't be used: at most %d paths, each with less than 96 letters\n", MAX_RULES);
    }
    return now;
}

bool rights_allow(const char *path, int what, const struct limits *own, bool rules) {
    if (within(path, "/admin") || within(path, "/recovered")) return false;     /* nobody knows whose that was */
    if (within(path, SNAPSHOTS)) {              /* what is hidden now is hidden there, too: /snapshots/2026/1231/home/... */
        if (what & (WRITE | ADD | REMOVE)) return false;
        const char *rest = path + strlen(SNAPSHOTS);
        for (int i = 0; i < 2 && *rest; i++) for (rest++; *rest && *rest != '/'; rest++) { }
        return !*rest || rights_allow(rest, what, own, rules);
    }
    if (!window_allows(path, what)) return false;
    if (within(path, "/proc")) return true;           /* proc.c looks itself who may do what */
    preempt_disable();
    const struct limits *l = everyone();
    bool key = within(path, KEY);
    enum kind kind = key ? HIDES : READS;
    size_t best = key ? strlen(KEY) : 0;
    int in = 0;
    bool holds = false;                         /* something there that can't be changed */
    for (int i = 0; l && i < l->count; i++) {
        const char *folder = l->rules[i].path;
        size_t length = strlen(folder);
        int fits = within(path, folder);
        if (l->rules[i].kind != WRITES && within(folder, path)) holds = true;
        if (!fits || length < best || (length == best && l->rules[i].kind == WRITES)) continue;
        best = length;
        kind = l->rules[i].kind;
        in = fits;
    }
    preempt_enable();
    if (!rules) {                               /* it is held to its own file, but what is hidden must be named there */
        for (int i = 0; kind == HIDES && i < own->count; i++) if (strlen(own->rules[i].path) >= best && within(path, own->rules[i].path)) return true;
        return kind != HIDES;
    }
    if (kind == HIDES) return false;
    if (!(what & (WRITE | ADD | REMOVE))) return true;
    return kind == WRITES && !(what & REMOVE && (holds || (in == 2 && fs_stat(path) == FS_DIR)));      /* the folder itself stays */
}

/* Of /proc, a limited program can only see its own folder, and change nothing; and /proc/stats, if its file names just that. */
static bool proc_allows(const struct limits *l, const char *path, int what) {
    char own[24];
    if (what & ~(LOOK | LIST | READ)) return false;
    ksnprintf(own, sizeof own, "/proc/%d", task_pid());
    for (int i = 0; i < l->count; i++) if (l->rules[i].kind == READS && !strcmp(l->rules[i].path, "/proc/stats") && !strcmp(path, "/proc/stats")) return true;
    return within(path, own);
}

void limits_text(const struct limits *l, char *out, size_t cap) {
    static const char *const names[] = { [READS] = "read", [WRITES] = "write", [ADDS] = "add", [OWNS] = "own", [HIDES] = "hide", [SERVES] = "serve" }, *const networks[] = { [NET_NONE] = "no", [NET_INTERNET] = "internet", [NET_ALL] = "yes" };
    size_t n = 0;
    *out = 0;
    if (!l) return;
    for (int i = 0; i < l->count && n + 110 < cap; i++) n += ksnprintf(out + n, cap - n, "%s: %s\n", names[l->rules[i].kind], l->rules[i].path);
    if (l->view) n += ksnprintf(out + n, cap - n, "space: %s\n", view_name(l->view));
    if (l->private && n < cap) n += ksnprintf(out + n, cap - n, "windows: private\n");
    if (l->memory && n < cap) n += ksnprintf(out + n, cap - n, l->part ? "memory: %d %d%%\n" : "memory: %d\n", l->memory, l->part);
    if (n < cap) ksnprintf(out + n, cap - n, "network: %s\n", networks[l->network]);
}

bool limits_allow(const struct limits *l, bool own, const char *path, int what) {
    if (!l) return true;
    if (within(path, "/proc")) return !l->view && proc_allows(l, path, what);
    if (l->view && !view_allows(l->view, own, path, what)) return false;
    int allowed = own || !l->file ? ~0 : 0;
    char top[PATH_CAP] = "";
    if (far_is(path)) far_top(path, top);       /* files of another computer: a rule for all of /far doesn't mean them */
    for (int i = 0; i < l->count; i++) {
        int in = within(path, l->rules[i].path);
        if (l->rules[i].kind == SERVES && (in == 2 || (in && !strcmp(path, top)))) allowed |= LOOK;     /* which there are */
        if (!in || strlen(l->rules[i].path) < strlen(top)) continue;
        switch (l->rules[i].kind) {
        case READS: allowed |= LOOK | LIST | READ; break;
        case WRITES: allowed |= LOOK | WRITE | ADD | (in == 1 ? REMOVE : 0); break;
        case ADDS: allowed |= LOOK | (in == 1 ? ADD : 0); break;
        case NETWORK: case HIDES: case WINDOWS: case SERVES: case MEMORY: case KINDS: break;
        case OWNS: if (in == 2 || limits_makes_owned(l, path)) allowed |= LOOK; break;
        }
    }
    if (what & ~allowed) return false;
    return !(what & (WRITE | ADD)) || limits_room(0);
}
