/* Folders in /far whose files are on another computer. A program (/bin/far.py) serves each of them: it gets a
 * question whenever another program looks at something there, and that one sleeps until the answer comes.
 * They can only be read, unless the program said that they can be changed. Such a program needs a line "serve: /far" in its limits, and is believed nothing but the
 * contents of its folder: names are checked, sizes too, and nobody waits longer than LONGEST.
 *
 * Whoever asks can be killed at any time, so what belongs to a question is in the table here, not on its stack.
 *
 * A change is asked for once and never repeated. If no answer comes, nobody here knows whether it was made. */
#include "program.h"

#define ROOT "/far/"
#define MAX_SERVED 8
#define MAX_QUESTIONS 32
#define LONGEST (30 * TIMER_HZ)
#define LIST_LASTS (3 * TIMER_HZ)               /* so long, what a list said about its files is believed */
#define ENTRY 8                                 /* before each name in a list: its size, or FS_DIR, and its time */

static struct served {
    int pid;                                    /* 0: none */
    const struct program *by;
    bool writable;
    int only;                                   /* the one program that may use it, or 0: all */
    char name[NAME_CAP];
    char folder[PATH_CAP];                      /* the one that was listed last */
    char *list;
    size_t length;
    uint32_t until;
} served[MAX_SERVED];

enum state { NOTHING, ASKED, TAKEN, ANSWERED };
static struct question {
    enum state state;
    int id, pid, where;                         /* pid: who asks; where: in served */
    struct far_question q;
    struct far_answer a;
    char *data;                                 /* to be written, and later what was read */
} questions[MAX_QUESTIONS];
static int last_id;
#define ANSWERS ((const void *)&shell_stopped)  /* what those who ask wait on: input.c wakes them, too */

static bool begins(const char *s, const char *with, size_t n) { return strlen(s) >= n && !memcmp(s, with, n); }

/* The folder that path is in or is, or -1. Also if its program has ended, until the folder has gone. */
static int serving(const char *path) {
    if (!begins(path, ROOT, sizeof ROOT - 1)) return -1;
    path += sizeof ROOT - 1;
    for (int i = 0; i < MAX_SERVED; i++) {
        size_t n = strlen(served[i].name);
        if (served[i].pid && begins(path, served[i].name, n) && (!path[n] || path[n] == '/')) return i;
    }
    return -1;
}

/* Whether this program may use what is in there at all. */
static bool open_to_us(int where) { return !served[where].only || served[where].only == task_pid(); }

bool far_is(const char *path) {
    preempt_disable();
    bool is = serving(path) >= 0;
    preempt_enable();
    return is;
}

/* "/far/NAME", from a path in there */
void far_top(const char *path, char out[PATH_CAP]) {
    size_t n = sizeof ROOT - 1;
    while (path[n] && path[n] != '/') n++;
    memcpy(out, path, n);
    out[n] = 0;
}

/* ---- for those who ask ---- */
static void drop(struct question *q) {          /* with preemption off */
    kfree(q->data);
    q->data = NULL;
    q->state = NOTHING;
}

/* With preemption off. Questions of programs that were killed meanwhile are thrown away. */
static struct question *free_question(void) {
    struct question *free = NULL;
    for (int i = 0; i < MAX_QUESTIONS; i++) {
        struct question *q = &questions[i];
        if (q->state != NOTHING && !task_alive(q->pid)) drop(q);
        if (q->state == NOTHING) free = q;
    }
    return free;
}

/* Returns the question, answered, for drop(); or NULL, and *error says why. to: another path in the same folder, or NULL.
 * data: size bytes, which may be the program's. */
static struct question *ask_with(const char *path, int kind, uint32_t offset, uint32_t size, const char *to, const char *data, int *error) {
    uint32_t end = uptime_ticks() + LONGEST;
    struct question *q = NULL;
    char top[PATH_CAP];
    int id = 0;
    far_top(path, top);
    *error = FAR_LOST;
    if (!task_may_wait()) return NULL;
    for (;;) {
        preempt_disable();
        if (q && (q->id != id || q->state == NOTHING)) { preempt_enable(); return NULL; }   /* thrown away with the folder */
        int where = serving(path);
        if (where >= 0 && !open_to_us(where)) { *error = FAR_DENIED; preempt_enable(); return NULL; }
        bool can = where >= 0 && task_alive(served[where].pid) && served[where].pid != task_pid();
        char *copy = NULL;
        if (can && !q && data && size && !(copy = kmalloc(size))) { *error = 12; preempt_enable(); return NULL; }
        if (can && !q && !(q = free_question())) kfree(copy);
        else if (can && !id) {
            if (copy) {
                user_open();
                memcpy(copy, data, size);
                user_shut();
            }
            id = last_id = last_id % 0x3fffffff + 1;
            q->state = ASKED;
            q->id = id;
            q->pid = task_pid();
            q->where = where;
            q->q = (struct far_question){ .id = id, .kind = kind, .offset = offset, .size = size };
            strlcpy(q->q.path, path + strlen(top), sizeof q->q.path);
            if (to) strlcpy(q->q.to, to + strlen(top), sizeof q->q.to);
            q->data = copy;
            task_wake(&activity);
        }
        if (q && q->state == ANSWERED) {
            *error = q->a.error;
            if (q->a.error) drop(q), q = NULL;
            preempt_enable();
            return q;
        }
        bool late = (int32_t)(end - uptime_ticks()) <= 0;
        if (!can || late) {
            if (q) drop(q);
            if (can) *error = FAR_LATE;
            preempt_enable();
            return NULL;
        }
        uint32_t f = irq_save();
        preempt_enable();                       /* no answer can come between this and the wait */
        bool shell = !task_program(), stop = task_interrupted() || (shell && shell_stopped);
        if (!stop) {
            shell_waits = shell;
            task_wait_until(ANSWERS, uptime_ticks() + TIMER_HZ / 2);
            if (shell) shell_waits = false;
        }
        irq_restore(f);
        if (stop) {
            preempt_disable();
            if (q) drop(q);
            *error = FAR_INTERRUPTED;
            preempt_enable();
            return NULL;
        }
    }
}

static struct question *ask(const char *path, int kind, uint32_t offset, uint32_t size, int *error) {
    return ask_with(path, kind, offset, size, NULL, NULL, error);
}

static void done(struct question *q) {
    preempt_disable();
    drop(q);
    preempt_enable();
}

/* What happened last to the program that asks, or the shell: 0, or a FAR_... */
static int shell_error;
static void remember(int error) {
    struct program *p = task_program();
    *(p ? &p->far_error : &shell_error) = error;
}
int far_last_error(void) {
    const struct program *p = task_program();
    return p ? p->far_error : shell_error;
}

/* What the last list says about path, if that is still new. */
static bool listed(const char *path, int *size, uint32_t *time) {
    preempt_disable();
    int i = serving(path);
    const struct served *s = i < 0 ? NULL : &served[i];
    bool known = false;
    size_t n = s ? strlen(s->folder) : 0;
    if (s && s->list && open_to_us(i) && task_alive(s->pid) && (int32_t)(s->until - uptime_ticks()) > 0 && begins(path, s->folder, n) && path[n] == '/') {
        const char *name = path + n + 1;
        for (size_t at = 0; at < s->length && !known; at += ENTRY + strlen(s->list + at + ENTRY) + 1) {
            if (strcmp(s->list + at + ENTRY, name)) continue;
            memcpy(size, s->list + at, 4);
            memcpy(time, s->list + at + 4, 4);
            known = true;
        }
    }
    preempt_enable();
    return known;
}

int far_stat(const char *path, uint32_t *time) {
    int size = FS_NONE, error = 0;
    char top[PATH_CAP];
    *time = 0;
    far_top(path, top);
    if (!strcmp(path, top)) { remember(0); return FS_DIR; }    /* it is there as long as its program runs */
    if (!listed(path, &size, time)) {
        struct question *q = ask(path, FAR_STAT, 0, 0, &error);
        if (q) {
            size = q->a.result;
            *time = q->a.time;
            done(q);
        }
    }
    remember(error);
    return size;
}

/* At most size bytes, for each of which there must be room: give() gets them, once. */
int far_read(const char *path, uint32_t offset, uint32_t size, void (*give)(void *, const char *, size_t), void *to) {
    int error, r = FS_NONE;
    if (size > FAR_MOST) size = FAR_MOST;
    struct question *q = ask(path, FAR_READ, offset, size, &error);
    if (q) {
        r = q->a.result;
        if (r > 0) give(to, q->data, r);
        done(q);
    }
    remember(error);
    return r;
}

static void to_kernel(void *to, const char *from, size_t size) { memcpy(to, from, size); }
int far_read_at(const char *path, size_t offset, char *buf, size_t size) { return far_read(path, offset, size, to_kernel, buf); }

/* Asks for the list, which then stays here for a while; *error is 0 if that worked. */
bool far_fetch(const char *path) {
    int error;
    struct question *q = ask(path, FAR_LIST, 0, 0, &error);
    preempt_disable();
    int i = serving(path);
    if (q && i >= 0 && i == q->where && q->a.result >= 0) {
        struct served *s = &served[i];
        kfree(s->list);
        s->list = q->data;
        s->length = q->a.result;
        s->until = uptime_ticks() + LIST_LASTS;
        strlcpy(s->folder, path, sizeof s->folder);
        q->data = NULL;
    } else if (!error) error = FAR_LOST;
    if (q) drop(q);
    preempt_enable();
    remember(error);
    return !error;
}

/* The names in a list that was fetched just now, as fs_list gives them. */
char *far_names(const char *path) {
    char *out = NULL;
    preempt_disable();
    int i = serving(path);
    const struct served *s = i < 0 ? NULL : &served[i];
    if (s && open_to_us(i) && !strcmp(s->folder, path) && (out = kmalloc(s->length + 1))) {
        char *to = out;
        for (size_t at = 0; at < s->length;) {
            size_t n = strlen(s->list + at + ENTRY);
            memcpy(to, s->list + at + ENTRY, n);
            to[n] = '\n';
            to += n + 1;
            at += ENTRY + n + 1;
        }
        *to = 0;
    }
    preempt_enable();
    return out;
}

int far_about(const char *path) {
    int error, r = -1;
    struct question *q = ask(path, FAR_ABOUT, 0, 0, &error);
    if (q) {
        r = q->a.result;
        done(q);
    }
    remember(error);
    return r;
}

/* ---- changes ---- */
void far_failed(int error) { remember(error); }

bool far_writable(const char *path) {
    preempt_disable();
    int i = serving(path);
    bool can = i >= 0 && served[i].writable && open_to_us(i) && path[sizeof ROOT - 1 + strlen(served[i].name)];     /* not the folder itself */
    preempt_enable();
    return can;
}

bool far_change(int kind, const char *path, const char *to, uint32_t offset, const char *data, uint32_t size) {
    int error = FAR_DENIED;
    if (far_writable(path) && (!to || far_writable(to))) {
        struct question *q = ask_with(path, kind, offset, size, to, data, &error);
        if (q) { done(q); error = 0; }
        char top[PATH_CAP];
        far_top(path, top);
        preempt_disable();                      /* what the last list said isn't true any more */
        int i = serving(path);
        if (i >= 0) { kfree(served[i].list); served[i].list = NULL; }
        preempt_enable();
        fs_touch(top);
    }
    remember(error);
    return !error;
}

bool far_write(const char *path, const char *data, size_t size, bool append) {
    bool made = false;
    for (size_t at = 0;;) {
        size_t n = size - at < FAR_MOST_WRITTEN ? size - at : FAR_MOST_WRITTEN;
        if (far_change(FAR_WRITE, path, NULL, append ? FAR_APPEND : at ? at : FAR_ANEW, data + at, n)) {
            at += n;
            if (at >= size) return true;
        } else if (at || made || far_last_error() != 2 || !far_change(FAR_CREATE, path, NULL, 0, NULL, 0)) return false;
        else made = true;
    }
}

bool far_write_at(const char *path, size_t offset, const char *data, size_t size) {
    if (offset > 0x40000000 || size > 0x40000000) { remember(27); return false; }
    for (size_t at = 0; at < size;) {
        size_t n = size - at < FAR_MOST_WRITTEN ? size - at : FAR_MOST_WRITTEN;
        if (!far_change(FAR_WRITE, path, NULL, offset + at, data + at, n)) return false;
        at += n;
    }
    return true;
}

bool far_resize(const char *path, size_t size) { return far_change(FAR_RESIZE, path, NULL, size, NULL, 0); }

bool far_rename(const char *from, const char *to) {
    char a[PATH_CAP], b[PATH_CAP];
    far_top(from, a);
    far_top(to, b);
    if (far_is(from) && far_is(to) && !strcmp(a, b)) return far_change(FAR_RENAME, from, to, 0, NULL, 0);
    remember(FAR_ELSEWHERE);
    return false;
}

/* ---- for the program that serves ---- */
static bool good_name(const char *s, size_t n) {
    if (!n || n >= NAME_CAP || (s[0] == '.' && (n == 1 || (n == 2 && s[1] == '.')))) return false;
    for (size_t i = 0; i < n; i++) if ((unsigned char)s[i] < 32 || s[i] == 127 || s[i] == '/') return false;
    return true;
}

bool far_serve(const char *name, bool writable, int only) {
    char path[PATH_CAP];
    if (!good_name(name, strlen(name)) || name[0] == '.' || !strcmp(name, "log")) return false;
    ksnprintf(path, sizeof path, ROOT "%s", name);
    if (fs_stat("/far") != FS_DIR) fs_mkdir("/far");
    preempt_disable();
    struct served *s = NULL;
    for (int i = 0; i < MAX_SERVED; i++) if (!served[i].pid) s = &served[i];
    bool ok = s && fs_stat(path) == FS_NONE && fs_mkdir_owned(path, task_pid());
    if (ok) {
        memset(s, 0, sizeof *s);
        strlcpy(s->name, name, sizeof s->name);
        s->by = task_program();
        s->writable = writable;
        s->only = only;
        s->pid = task_pid();
    }
    preempt_enable();
    return ok;
}

bool far_wanted(void) {
    bool wanted = true;
    preempt_disable();
    for (int i = 0; i < MAX_SERVED; i++) if (served[i].pid == task_pid() && served[i].only && !task_alive(served[i].only)) wanted = false;
    preempt_enable();
    return wanted;
}

/* The next question for this program. False: there is none. take: the next call gives another one. */
bool far_next(struct far_question *out, bool take) {
    bool found = false;
    preempt_disable();
    struct question *first = NULL;
    for (int i = 0; i < MAX_QUESTIONS; i++) {
        struct question *q = &questions[i];
        if (q->state == ASKED && served[q->where].pid == task_pid() && (!first || q->id < first->id)) first = q;
    }
    if (first) {
        found = true;
        if (take) { *out = first->q; first->state = TAKEN; }
    }
    preempt_enable();
    return found;
}

/* What a question that this program has taken wants to be written. False: nobody asks for that any more. */
bool far_data(int id, char *to, size_t size) {
    bool ok = false;
    preempt_disable();
    for (int i = 0; i < MAX_QUESTIONS; i++) {
        struct question *q = &questions[i];
        if (q->state != TAKEN || q->id != id || served[q->where].pid != task_pid() || q->q.kind != FAR_WRITE || q->q.size != size) continue;
        if (size) {
            user_open();
            memcpy(to, q->data, size);
            user_shut();
        }
        ok = true;
    }
    preempt_enable();
    return ok;
}

/* Whether a list is what it should be: for each file its size and time, and a name with a 0 at its end. */
static bool good_list(const char *data, size_t size) {
    for (size_t at = 0; at < size;) {
        size_t n = at + ENTRY;
        int32_t length;
        if (n >= size) return false;
        memcpy(&length, data + at, 4);
        while (n < size && data[n]) n++;
        if (n == size || !good_name(data + at + ENTRY, n - at - ENTRY) || (length < 0 && length != FS_DIR)) return false;
        at = n + 1;
    }
    return true;
}

/* data: a.result bytes, from kmalloc, which now belong to this file; NULL for FAR_STAT, changes, or with an error.
 * False: the answer makes no sense. If nobody waits for it any more, that is no mistake. */
bool far_reply(int id, struct far_answer a, char *data) {
    struct question *q = NULL;
    bool ok = true;
    preempt_disable();
    for (int i = 0; i < MAX_QUESTIONS; i++)
        if (questions[i].state == TAKEN && questions[i].id == id && served[questions[i].where].pid == task_pid()) q = &questions[i];
    if (q) {
        if (!a.error) {
            if (q->q.kind == FAR_STAT) ok = !data && (a.result >= 0 || a.result == FS_NONE || a.result == FS_DIR);
            else if (q->q.kind == FAR_READ) ok = a.result >= 0 && (uint32_t)a.result <= q->q.size;
            else if (q->q.kind == FAR_LIST) ok = a.result >= 0 && good_list(data, a.result);
            else ok = !data && (q->q.kind != FAR_ABOUT || a.result >= 0);
        }
        if (!ok) a = (struct far_answer){ .error = FAR_LOST };
        q->a = a;
        kfree(q->data);
        q->data = data;
        q->state = ANSWERED;
        data = NULL;
        task_wake(ANSWERS);
    }
    preempt_enable();
    kfree(data);
    return ok;
}

/* When the program has ended: its folder goes. */
void far_ended(const struct program *p) {
    char path[PATH_CAP];
    for (int i = 0; i < MAX_SERVED; i++) {
        struct served *s = &served[i];
        if (!s->pid || s->by != p) continue;
        ksnprintf(path, sizeof path, ROOT "%s", s->name);
        preempt_disable();
        for (int k = 0; k < MAX_QUESTIONS; k++) if (questions[k].state != NOTHING && questions[k].where == i) drop(&questions[k]);
        kfree(s->list);
        s->list = NULL;
        s->pid = 0;
        fs_remove(path);
        task_wake(ANSWERS);
        preempt_enable();
    }
}
