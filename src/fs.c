/* In-memory tree of folders and files. */
#include "node.h"

#ifdef HOST                                     /* tests on another system have no other computers */
#define far_is(...) false
#define far_top(...) (void)top
#define far_stat(path, time) (*(time) = 0, FS_NONE)
#define far_fetch(...) false
#define far_names(...) NULL
#define far_read_at(...) FS_NONE
#define far_change(...) false
#define far_write(...) false
#define far_write_at(...) false
#define far_rename(...) false
#define far_last_error() 0
#define far_failed(...) (void)0
#endif

struct node fs_root = { .dir = true, .changed = 1 };
struct node *fs_graves;
bool fs_keep_graves;
size_t fs_limit;
uint32_t fs_change_count = 1, fs_save_count = 1, fs_count;
static size_t used;                             /* bytes, limited to 1/4 of RAM */

static uint32_t now(void) {
    static uint32_t boot;
    if (!boot) boot = clock_epoch() - uptime_ticks() / TIMER_HZ;
    return boot + uptime_ticks() / TIMER_HZ;
}

/* Link that points at the named child, or where it would be inserted. */
static struct node **child_link(struct node *dir, const char *name, bool *found) {
    struct node **p = &dir->children;
    int order = 1;
    while (*p && (order = strcmp((*p)->name, name)) < 0) p = &(*p)->next;
    *found = *p && order == 0;
    return p;
}

/* Finds the link for path; *parent is NULL if its folder doesn't exist. */
static struct node **lookup(const char *path, struct node **parent, char name[NAME_CAP], bool *found) {
    struct node *dir = &fs_root;
    for (;;) {
        path++;                                 /* skip '/' */
        size_t len = 0;
        while (path[len] && path[len] != '/') len++;
        memcpy(name, path, len);
        name[len] = 0;
        struct node **link = child_link(dir, name, found);
        path += len;
        if (!*path) { *parent = dir; return link; }
        if (!*found || !(*link)->dir) { *parent = NULL; *found = false; return NULL; }
        dir = *link;
    }
}

static struct node *find(const char *path) {
    if (!path[1]) return &fs_root;
    struct node *parent;
    char name[NAME_CAP];
    bool found;
    struct node **link = lookup(path, &parent, name, &found);
    return found ? *link : NULL;
}

/* ---- /proc: files whose contents are made when somebody looks ---- */
#ifdef HOST
#define proc_text(...) 0
#define proc_write(...) false
#endif
static char live_text[4096];                    /* used with preemption disabled */

/* The contents of a file and their size, which only hold until preemption is enabled again. */
static const char *contents(const struct node *n, size_t *size) {
    if (n->live < 2) { *size = n->size; return n->data; }
    *size = proc_text(n->pid, n->live - 2, live_text, sizeof live_text);
    return live_text;
}

/* Records a change on the way to path: all its folders have changed too. */
static void touch(const char *path) {
    struct node *n = &fs_root;
    n->changed = ++fs_change_count;
    while (*path) {
        path++;
        char name[NAME_CAP];
        size_t len = 0;
        while (path[len] && path[len] != '/') len++;
        memcpy(name, path, len);
        name[len] = 0;
        path += len;
        bool found;
        struct node **link = child_link(n, name, &found);
        if (!found) break;
        n = *link;
        n->changed = fs_change_count;
    }
    if (!n->owner) fs_save_count++;
    task_wake(&activity);
}

void fs_touch(const char *path) {
    preempt_disable();
    if (find(path)) touch(path);
    preempt_enable();
}

uint32_t fs_changes(const char *path) {
    char top[PATH_CAP];
    if (far_is(path)) { far_top(path, top); path = top; }    /* nobody tells what changes there */
    preempt_disable();
    struct node *n = find(path);
    uint32_t c = n ? n->changed : 0;
    preempt_enable();
    return c;
}

int fs_stat(const char *path) {
    uint32_t time;
    if (far_is(path)) return far_stat(path, &time);
    preempt_disable();
    struct node *n = find(path);
    size_t size = 0;
    if (n && !n->dir) contents(n, &size);
    int r = !n ? FS_NONE : n->dir ? FS_DIR : (int)size;
    preempt_enable();
    return r;
}

/* A whole file from another computer. */
static char *read_far(const char *path, size_t *size) {
    uint32_t time;
    int length = far_stat(path, &time), n = 1;
    char *out = length < 0 || (size_t)length > fs_space(&(size_t){ 0 }) ? NULL : kmalloc(length + 1);
    size_t at = 0;
    while (out && n > 0 && at < (size_t)length) if ((n = far_read_at(path, at, out + at, length - at)) > 0) at += n;
    if (n < 0) { kfree(out); return NULL; }
    if (out) { out[at] = 0; *size = at; }
    return out;
}

char *fs_read(const char *path, size_t *size) {
    if (far_is(path)) return read_far(path, size);
    char *copy = NULL;
    preempt_disable();
    struct node *n = find(path);
    size_t length = 0;
    const char *data = n && !n->dir ? contents(n, &length) : NULL;
    if (n && !n->dir && (copy = kmalloc(length + 1))) {
        if (length) memcpy(copy, data, length);
        copy[length] = 0;
        *size = length;
    }
    preempt_enable();
    return copy;
}

char *fs_list(const char *path) {
    if (far_is(path)) return far_fetch(path) ? far_names(path) : NULL;
    char *out = NULL;
    preempt_disable();
    struct node *dir = find(path);
    if (dir && dir->dir) {
        size_t len = 1;
        for (struct node *c = dir->children; c; c = c->next) len += strlen(c->name) + 1;
        if ((out = kmalloc(len))) {
            char *p = out;
            for (struct node *c = dir->children; c; c = c->next) {
                size_t n = strlen(c->name);
                memcpy(p, c->name, n);
                p += n;
                *p++ = '\n';
            }
            *p = 0;
        }
    }
    preempt_enable();
    return out;
}

static size_t quota(void) {
    size_t ram = memory_stats().total_pages * (PAGE_SIZE / 4);
    return fs_limit && fs_limit < ram ? fs_limit : ram;
}

static bool room_for(size_t bytes) {
    size_t quota_now = quota();
    return bytes <= quota_now && used <= quota_now - bytes;
}

static bool making_live;                        /* only the kernel makes something in /proc */

/* Returns the node at path, creating it if needed; NULL on any conflict. */
static struct node *create(const char *path, bool dir) {
    if (!path[1]) return NULL;
    struct node *parent;
    char name[NAME_CAP];
    bool found;
    struct node **link = lookup(path, &parent, name, &found);
    if (!parent || (!making_live && (parent->live || (found && (*link)->live)))) return NULL;
    if (found) return !dir && !(*link)->dir ? *link : NULL;
    struct node *n = room_for(sizeof *n) && fs_count < FS_MAX ? kmalloc(sizeof *n) : NULL;
    if (!n) return NULL;
    *n = (struct node){ .next = *link, .dir = dir, .mtime = now(), .dirty = true, .owner = parent->owner };
    strlcpy(n->name, name, sizeof n->name);
    *link = n;
    fs_count++;
    used += sizeof *n;
    return n;
}

/* The contents of a file. Those that the kernel brought stay where they are, in the kernel,
 * until they change: then cap is 0 and data must not be freed. */
static void drop_data(struct node *n) {
    if (n->cap) kfree(n->data);
}

/* Makes room for size bytes; the contents stay. */
static bool reserve(struct node *n, size_t size) {
    if (size <= n->cap) return true;
    if (size < n->size) size = n->size;         /* one from the kernel: all of it is copied */
    size_t cap = size < 64 ? 64 : size + size / 2;
    if (!room_for(cap - n->cap)) cap = size;
    if (!room_for(cap - n->cap)) return false;
    char *data = kmalloc(cap);
    if (!data) return false;
    if (n->size) memcpy(data, n->data, n->size);
    drop_data(n);
    used += cap - n->cap;
    n->data = data;
    n->cap = cap;
    return true;
}

static bool put(struct node *n, size_t offset, const char *data, size_t size) {
    if (size > 0x40000000 || offset > 0x40000000 || !reserve(n, offset + size)) return false;
    if (offset > n->size) memset(n->data + n->size, 0, offset - n->size);
    if (size) memcpy(n->data + offset, data, size);
    if (offset + size > n->size) n->size = offset + size;
    n->mtime = now();
    n->dirty = true;
    return true;
}

static bool tell_live(const char *path, const char *data, size_t size, bool *ok) {
    struct node *n = find(path);
    if (!n || n->live < 2) return false;
    *ok = proc_write(n->pid, n->live - 2, data, size);
    return true;
}

bool fs_write(const char *path, const char *data, size_t size, bool append) {
    if (far_is(path)) return far_write(path, data, size, append);
    preempt_disable();
    bool told;
    if (tell_live(path, data, size, &told)) { preempt_enable(); return told; }
    struct node *n = create(path, false);
    bool ok = n && reserve(n, append ? n->size + size : size);
    if (ok) {
        if (!append) n->size = 0;
        ok = put(n, n->size, data, size);
        touch(path);
    }
    preempt_enable();
    return ok;
}

bool fs_write_at(const char *path, size_t offset, const char *data, size_t size) {
    if (far_is(path)) return far_write_at(path, offset, data, size);
    preempt_disable();
    bool told;
    if (tell_live(path, data, size, &told)) { preempt_enable(); return told; }
    struct node *n = find(path);
    bool ok = n && !n->dir && put(n, offset, data, size);
    if (ok) touch(path);
    preempt_enable();
    return ok;
}

int fs_read_at(const char *path, size_t offset, char *buf, size_t size) {
    if (far_is(path)) return far_read_at(path, offset, buf, size);
    preempt_disable();
    struct node *n = find(path);
    int r = !n ? FS_NONE : n->dir ? FS_DIR : 0;
    size_t length = 0;
    const char *data = r ? NULL : contents(n, &length);
    if (offset < length) {
        if (size > length - offset) size = length - offset;
        memcpy(buf, data + offset, size);
        r = size;
    }
    preempt_enable();
    return r;
}

uint32_t fs_mtime(const char *path) {
    uint32_t time;
    if (far_is(path)) return far_stat(path, &time), time;
    preempt_disable();
    struct node *n = find(path);
    uint32_t t = n ? n->mtime : 0;
    preempt_enable();
    return t;
}

size_t fs_space(size_t *total) {
    *total = quota();
    return used < *total ? *total - used : 0;
}

bool fs_mkdir(const char *path) {
    if (far_is(path)) return far_change(FAR_MKDIR, path, NULL, 0, NULL, 0);
    preempt_disable();
    bool ok = create(path, true) != NULL;
    if (ok) touch(path);
    preempt_enable();
    return ok;
}

bool fs_mkdir_owned(const char *path, int owner) {
    if (far_is(path)) return false;
    preempt_disable();
    struct node *n = create(path, true);
    if (n) { n->owner = owner; touch(path); }
    preempt_enable();
    return n != NULL;
}

int fs_owner(const char *path) {
    int owner = 0;
    preempt_disable();
    for (struct node *n = &fs_root; *path && n;) {
        char name[NAME_CAP];
        size_t len = 0;
        for (path++; path[len] && path[len] != '/'; len++) name[len] = path[len];
        name[len] = 0;
        path += len;
        bool found;
        struct node **link = child_link(n, name, &found);
        if (!found) break;
        n = *link;
        owner = n->owner;
    }
    preempt_enable();
    return owner;
}

/* Recursion is bounded by PATH_CAP, which limits how deep folders can nest. */
static void destroy(struct node *n) {
    while (n->children) {
        struct node *c = n->children;
        n->children = c->next;
        destroy(c);
    }
    fs_count--;
    used -= sizeof *n + n->cap;
    drop_data(n);
    if (!n->id || !fs_keep_graves) { kfree(n); return; }
    n->data = NULL;                             /* the disk still has to hear of it */
    n->size = 0;
    n->next = fs_graves;
    fs_graves = n;
}

bool fs_remove(const char *path) {
    if (far_is(path)) return far_change(FAR_REMOVE, path, NULL, 0, NULL, 0);     /* folders only if they are empty */
    if (!path[1]) return false;
    struct node *parent;
    char name[NAME_CAP];
    bool found;
    preempt_disable();
    struct node **link = lookup(path, &parent, name, &found);
    if (found && (*link)->live && !making_live) found = false;
    if (found) {
        struct node *n = *link;
        *link = n->next;
        destroy(n);
        touch(path);
    }
    preempt_enable();
    return found;
}

bool fs_live(const char *path, int pid, int file) {
    preempt_disable();
    making_live = true;
    struct node *n = create(path, file < 0);
    making_live = false;
    if (n) {
        n->owner = -1;                          /* nobody's, and not for the disk */
        n->live = file + 2;
        n->pid = pid;
        if (file < 0) touch(path);
    }
    preempt_enable();
    return n != NULL;
}

void fs_live_remove(const char *path) {
    preempt_disable();
    making_live = true;
    fs_remove(path);
    making_live = false;
    preempt_enable();
}

static bool says_pid(const struct node *n, int pid) {      /* "pid: 12" among its properties */
    char line[16];
    size_t len = ksnprintf(line, sizeof line, "pid: %d\n", pid);
    for (size_t i = 0; i + len <= n->size;) {
        if (!memcmp(n->data + i, line, len)) return true;
        if (n->data[i] == '\n') return false;   /* the text begins */
        while (i < n->size && n->data[i] != '\n') i++;
        i++;
    }
    return false;
}

/* Whether what is in /windows belongs on the disk. Windows of programs don't: they end with their programs,
 * and what somebody types there may be a password. Nor do those without contents: a program may be making one. */
bool fs_window_lasts(const struct node *w) {
    if (!w->dir) return true;
    bool found = false;
    struct node *n = (struct node *)w, **c = child_link(n, "contents", &found);
    if (!found || (*c)->dir) return false;
    const char *text = (*c)->data;
    size_t size = (*c)->size;
    for (size_t i = 0; i < size && text[i] != '\n';) {
        if (size - i >= 5 && !memcmp(text + i, "pid: ", 5)) return false;
        while (i < size && text[i] != '\n') i++;
        i++;
    }
    return true;
}

void fs_windows(int pid, char *out, size_t cap) {
    size_t used_up = 0;
    *out = 0;
    preempt_disable();
    struct node *all = find("/windows");
    for (struct node *w = all ? all->children : NULL; w; w = w->next) {
        bool found = false;
        struct node **c = w->dir ? child_link(w, "contents", &found) : NULL;
        if (!w->dir || (w->owner ? w->owner != pid : !found || (*c)->dir || !says_pid(*c, pid))) continue;
        if (used_up + strlen(w->name) + 12 > cap) break;
        used_up += ksnprintf(out + used_up, cap - used_up, "/windows/%s\n", w->name);
    }
    preempt_enable();
}

int fs_create(const char *path) {
    if (far_is(path)) return far_change(FAR_CREATE, path, NULL, 0, NULL, 0) ? 1 : far_last_error() == FAR_EXISTS ? 0 : -1;
    preempt_disable();
    int r = fs_stat(path) != FS_NONE ? 0 : fs_write(path, "", 0, false) ? 1 : -1;
    preempt_enable();
    return r;
}

bool fs_remove_empty(const char *path) {
    if (far_is(path)) return fs_remove(path);
    preempt_disable();
    struct node *n = find(path);
    bool ok = n && n->dir && !n->children && fs_remove(path);
    preempt_enable();
    return ok;
}

int fs_take(const char *path, char *buf, size_t cap) {
    if (far_is(path)) return FS_NONE;
    preempt_disable();
    struct node *n = find(path);
    int size = n && n->live ? FS_NONE : fs_stat(path);
    if (size >= 0 && (size_t)size <= cap) {
        fs_read_at(path, 0, buf, size);
        fs_remove(path);
    }
    preempt_enable();
    return size;
}

void fs_wait(const char *path, uint32_t seen, bool forever, uint32_t until) {
    uint32_t f = irq_save();
    if (fs_changes(path) == seen && (forever || (int32_t)(until - uptime_ticks()) > 0) && !task_interrupted()) {
        if (forever) task_wait_on(&activity);
        else task_wait_until(&activity, until);
    }
    irq_restore(f);
}

/* Writes the file only if it still holds old; without old, always. */
int fs_replace(const char *path, const char *old, size_t old_size, const char *data, size_t size) {
    if (far_is(path)) {
        if (!old) return far_write(path, data, size, false) ? 1 : -1;
        far_failed(95);                         /* another computer can't compare and write in one step */
        return -1;
    }
    preempt_disable();
    struct node *n = find(path);
    bool same = !old || (n && !n->dir && n->size == old_size && !(old_size && memcmp(n->data, old, old_size)));
    int result = !same ? 0 : fs_write(path, data, size, false) ? 1 : -1;
    preempt_enable();
    return result;
}

/* Deepest path below n, to keep the PATH_CAP promise when folders move. */
static size_t depth_below(const struct node *n) {
    size_t longest = 0;
    for (const struct node *c = n->children; c; c = c->next) {
        size_t d = 1 + strlen(c->name) + depth_below(c);
        if (d > longest) longest = d;
    }
    return longest;
}

/* Replaces an existing file at the target, but never a folder. */
bool fs_rename(const char *from, const char *to) {
    if (far_is(from) || far_is(to)) return far_rename(from, to);
    size_t len = strlen(from);
    if (!from[1] || !to[1]) return false;
    if (!strcmp(from, to)) return fs_stat(from) != FS_NONE;
    if (strlen(to) > len && !memcmp(from, to, len) && to[len] == '/') return false; /* a folder into itself */
    struct node *parent;
    char name[NAME_CAP];
    bool found, ok = false;
    preempt_disable();
    struct node *n = find(from);
    lookup(to, &parent, name, &found);
    if (n && parent && !n->live && !parent->live && n->owner == parent->owner && strlen(to) + depth_below(n) < PATH_CAP) {
        struct node **link = child_link(parent, name, &found);
        struct node *old = found ? *link : NULL;
        if (!old || (!old->dir && !n->dir)) {
            if (old) { *link = old->next; destroy(old); }
            char old_name[NAME_CAP];
            struct node *old_parent;
            link = lookup(from, &old_parent, old_name, &found);
            *link = n->next;
            strlcpy(n->name, name, sizeof n->name);
            link = child_link(parent, name, &found);
            n->next = *link;
            *link = n;
            n->dirty = true;
            touch(from);
            touch(to);
            ok = true;
        }
    }
    preempt_enable();
    return ok;
}

/* ---- for store.c ---- */
bool fs_attach(struct node *parent, struct node *n) {
    bool found = true;
    struct node **link = parent->dir && n->name[0] ? child_link(parent, n->name, &found) : NULL;
    if (found || !room_for(sizeof *n + n->cap) || fs_count >= FS_MAX) return false;
    n->changed = 1;
    fs_count++;
    used += sizeof *n + n->cap;
    n->next = *link;
    *link = n;
    return true;
}

void fs_forget(void) {
    fs_keep_graves = false;
    while (fs_root.children) {
        struct node *n = fs_root.children;
        fs_root.children = n->next;
        destroy(n);
    }
}

#ifndef HOST
/* ---- at start ----
 * The kernel brings the files of the source tree's root/ folder; see the Makefile. On a
 * disk that has files already, those changed or deleted in Plan Π stay as they are. Only
 * those that are still as an earlier kernel brought them are brought up to date. For
 * that, INSTALLED lists what was brought, as "checksum path" lines. */
struct bundled { const char *path, *start, *end; };
extern const struct bundled bundle[];
#define INSTALLED "/.system"

static uint32_t file_sum(const char *path) {
    struct node *n = find(path);
    return n && !n->dir ? crc32(0, n->data, n->size) : 0;
}

/* The checksum that the list has for path; false if it isn't there. */
static bool listed(const char *list, const char *path, uint32_t *sum) {
    size_t len = strlen(path);
    for (const char *line = list; *line;) {
        const char *end = line;
        while (*end && *end != '\n') end++;
        if ((size_t)(end - line) == len + 9 && !memcmp(line + 9, path, len)) {
            *sum = 0;
            for (int i = 0; i < 8; i++) *sum = *sum << 4 | (line[i] <= '9' ? line[i] - '0' : line[i] - 'a' + 10);
            return true;
        }
        line = *end ? end + 1 : end;
    }
    return false;
}

/* Uses the file as it is in the kernel, without a copy in free memory. */
static void share(const struct bundled *b) {
    struct node *n = find(b->path);
    if (!n || n->dir) return;
    drop_data(n);
    used -= n->cap;
    n->data = (char *)b->start;
    n->size = b->end - b->start;
    n->cap = 0;
}

static void install(const struct bundled *b) {
    char dir[PATH_CAP];
    for (size_t i = 1; b->path[i]; i++) {
        if (b->path[i] != '/') continue;
        strlcpy(dir, b->path, i + 1);
        fs_mkdir(dir);                          /* may exist already */
    }
    preempt_disable();                          /* the disk must not see the empty file */
    bool ok = fs_write(b->path, "", 0, false);
    if (ok) share(b);
    preempt_enable();
    if (!ok) kprintf("no room for %s\n", b->path);
}

/* ---- from earlier versions ---- */
/* Before 0.24, two settings were files at the top. Before 0.30 there was no /home: everything was there. */
static const struct { const char *old, *now; } moved[] = {
    { "/settings", "/home/settings/general" }, { "/plumber", "/home/settings/plumber" },
};
static const char *const to_home[] = { "settings", "downloads", "pictures", "documents", "browser", "spaces", "faces", "calendar", "shared", NULL };
/* What stays at the top; all else there was made by the user. */
static const char *const top[] = { "bin", "apps", "lib", "limits", "ftp", "machines", "far", "net", "proc", "proc.old", "windows", "clipboard", "tmp", "home", "welcome.txt", ".system", NULL };

static bool is_among(const char *const *names, const char *name, size_t n) {
    for (; *names; names++) if (strlen(*names) == n && !memcmp(*names, name, n)) return true;
    return false;
}

static void move_old_files(void) {
    for (size_t i = 0; i < sizeof moved / sizeof *moved; i++) {
        size_t size;
        char *data = fs_stat(moved[i].old) >= 0 ? fs_read(moved[i].old, &size) : NULL;
        if (!data) continue;
        fs_mkdir("/home");
        fs_mkdir("/home/settings");
        if (fs_stat(moved[i].now) >= 0 || fs_write(moved[i].now, data, size, false)) fs_remove(moved[i].old);
        kfree(data);
    }
}

/* Everything that isn't the system's goes to /home, where programs can change it. The disk gets all this in one step. */
static void move_home(void) {
    char *names = fs_list("/");
    fs_mkdir("/home");
    for (char *name = names, *end; name && *name; name = end + 1) {
        char from[PATH_CAP], to[PATH_CAP];
        for (end = name; *end != '\n'; end++) { }
        *end = 0;
        if (is_among(top, name, end - name)) continue;
        ksnprintf(from, sizeof from, "/%s", name);
        ksnprintf(to, sizeof to, "/home/%s", name);
        for (int i = 2; fs_stat(to) != FS_NONE && i < 100; i++) ksnprintf(to, sizeof to, "/home/%.50s %d", name, i);
        if (!fs_rename(from, to)) kprintf("%s could not be moved to /home.\n", from);
    }
    kfree(names);
    kprintf("Your files are in /home now. Programs can change only what is there; for the rest there is \"sudo\".\n");
}

/* A text with the names that files have since then. made_too: also what the user had made at the top; but what "/x:" says, at the start of a line in a space, is only a name there. */
static char *with_new_names(const char *text, size_t *size, bool made_too) {
    size_t slashes = 0, n = 0;
    for (size_t i = 0; i < *size; i++) slashes += text[i] == '/';
    char *out = kmalloc(*size + 5 * slashes + 64);
    if (!out) return NULL;
    for (size_t i = 0; i < *size; i++) {
        char before = i ? text[i - 1] : ' ';
        bool in_word = before == '/' || before == '.' || before == '_' || before == '-' || (before >= '0' && before <= '9') || ((before | 32) >= 'a' && (before | 32) <= 'z');
        if (text[i] == '/' && !in_word) {
            const char *name = text + i + 1;
            size_t length = 0;
            while (i + 1 + length < *size && name[length] != '/' && name[length] != ' ' && name[length] != ':' && name[length] != ',' && name[length] >= ' ') length++;
            bool known = is_among(to_home, name, length), only_name = i + 1 + length < *size && name[length] == ':';
            char path[PATH_CAP];
            if (!known && made_too && !only_name && length && length < NAME_CAP && !is_among(top, name, length)) {
                strlcpy(path, "/home/", sizeof path);
                memcpy(path + 6, name, length);
                path[6 + length] = 0;
                known = fs_stat(path) != FS_NONE;
            }
            if (known) { memcpy(out + n, "/home", 5); n += 5; }
        }
        out[n++] = text[i];
    }
    out[n] = 0;
    *size = n;
    return out;
}

/* Files that name others: limits, spaces, settings. Those that nobody has changed get a new version anyway. */
static void rename_in(const char *folder, const char *installed) {
    char *names = fs_list(folder);
    for (char *name = names, *end; name && *name; name = end + 1) {
        char path[PATH_CAP];
        uint32_t sum;
        for (end = name; *end != '\n'; end++) { }
        *end = 0;
        if (!path_join(folder, name, path)) continue;
        if (fs_stat(path) == FS_DIR) { rename_in(path, installed); continue; }
        if (listed(installed, path, &sum) && file_sum(path) == sum) continue;
        size_t size, was;
        char *text = fs_read(path, &size);
        was = size;
        char *new = text ? with_new_names(text, &size, true) : NULL;
        if (new && size != was) fs_write(path, new, size, false);
        kfree(new);
        kfree(text);
    }
    kfree(names);
}

/* The list of what was installed, with the names that those files have now. */
static char *list_with_new_names(char *list, size_t *size) {
    char *out = with_new_names(list, size, false);
    if (!out) return list;
    kfree(list);
    return out;
}

static void install_all(void) {
    size_t size = 0, cap = 1;
    char *before = fs_read(INSTALLED, &size);
    uint32_t any;
    if (!before) before = kmalloc(1), before[0] = 0;
    else if (!listed(before, "/limits/everyone", &any)) {       /* from before 0.30 */
        move_old_files();
        move_home();
        size_t length = size;
        before = list_with_new_names(before, &length);
        rename_in("/limits", before);
        rename_in("/ftp/users", before);
        rename_in("/home/spaces", before);
        rename_in("/home/settings", before);
    }
    for (const struct bundled *b = bundle; b->path; b++) cap += strlen(b->path) + 10;
    char *list = kmalloc(cap), *p = list;
    if (!list) panic("not enough memory");
    for (const struct bundled *b = bundle; b->path; b++) {
        uint32_t sum = crc32(0, b->start, b->end - b->start), old;
        bool known = listed(before, b->path, &old);
        int there = fs_stat(b->path);
        if (!known ? there == FS_NONE : old != sum && there >= 0 && file_sum(b->path) == old) install(b);
        else if (there >= 0 && file_sum(b->path) != sum && (!known || old != sum))
            kprintf("%s has a new version; yours was kept.\n", b->path);
        struct node *n = find(b->path);         /* the same, but read from the disk */
        size_t length = b->end - b->start;
        if (n && !n->dir && n->cap && n->size == length && !memcmp(n->data, b->start, length)) share(b);
        p += ksnprintf(p, cap - (p - list), "%08x %s\n", sum, b->path);
    }
    *p = 0;
    /* Files that no kernel brings any more */
    for (char *line = before; *line;) {
        char *end = line;
        while (*end && *end != '\n') end++;
        char *next = *end ? end + 1 : end;
        *end = 0;
        uint32_t sum, now_sum;
        if (end - line > 10 && !listed(list, line + 9, &now_sum)) {
            char path[PATH_CAP];
            if (path_join("/", line + 9, path) && listed(line, path, &sum) && fs_stat(path) >= 0 && file_sum(path) == sum) fs_remove(path);
        }
        line = next;
    }
    if ((size_t)(p - list) != size || memcmp(before, list, size)) fs_write(INSTALLED, list, p - list, false);
    kfree(before);
    kfree(list);
}

/* Programs don't survive a restart, so their windows shouldn't either. */
static void remove_windows(void) {
    char *names = fs_list("/windows");
    if (!names) return;
    for (char *name = names, *end; *name; name = end + 1) {
        char path[PATH_CAP], contents[PATH_CAP];
        for (end = name; *end != '\n'; end++) { }
        *end = 0;
        size_t size;
        ksnprintf(path, sizeof path, "/windows/%s", name);
        ksnprintf(contents, sizeof contents, "%s/contents", path);
        char *text = fs_read(contents, &size);
        for (const char *line = text; line && *line && *line != '\n';) {
            if (size - (line - text) >= 5 && !memcmp(line, "pid: ", 5)) { fs_remove(path); break; }
            while (*line && *line != '\n') line++;
            if (*line) line++;
        }
        kfree(text);
    }
    kfree(names);
}

void fs_init(void) {
    if (store_load()) remove_windows();
    install_all();
    proc_init();
    fs_mkdir("/windows");                     /* unless it is there: programs with limits can't make it */
}
#endif
