/* Spaces: what the names of files mean to a program. It is started in a space, and so is whatever
 * it starts. /home/spaces/NAME says what is different there:
 *
 *     /data: /ftp/files           /data is really /ftp/files
 *     /lib: /lib read             the same folder, but nothing in it can be changed
 *     /home/documents: hidden          as if it weren't there
 *     everything else: hidden     only what the lines above name is there; or "read": it can't be
 *                                 changed; or "as usual", which it also is without this line
 *
 *     limits: yes                 its programs are limited, in user mode: they can use nothing but these
 *                                 places, change only those without "read", and have windows of their own
 *     network: internet           with limits: they can connect to public addresses; or "yes": to all
 *
 * The longest name that fits counts. What is on the right is always the real name, as it is outside
 * of all spaces. A space is read when a program starts, and doesn't change for it later. A mistake
 * in the file stops the program from starting: it could show more than was meant.
 * Limits (limits.c) are about the names that a program uses, so about those in its space. */
#include "node.h"

#define MAX_NAMES 24
enum { CHANGES, READ_ONLY, HIDDEN };
struct view {
    char name[NAME_CAP];
    int limits, network;                        /* limits: 0 not said, 1 no, 2 yes; network: -1 not said, or NET_... */
    int others;                                 /* everything else: CHANGES, READ_ONLY or HIDDEN */
    char own[PATH_CAP], source[PATH_CAP];       /* the program may always read itself: its name, and the real one */
    int count;
    struct place { int how; bool far; char name[PATH_CAP], real[PATH_CAP]; } places[MAX_NAMES];
};

static char *find(char c, const char *s) {
    while (*s && *s != c) s++;
    return *s ? (char *)s : NULL;
}

/* The rest of path if it is folder, or in it; else NULL. */
static const char *below(const char *path, const char *folder) {
    size_t n = folder[1] ? strlen(folder) : 0;
    return strlen(path) >= n && !memcmp(path, folder, n) && (!path[n] || path[n] == '/') ? path + n : NULL;
}

/* ---- reading a space ---- */
static bool ends_with(char *s, const char *end) {       /* and cuts it off */
    size_t n = strlen(s), m = strlen(end);
    if (n < m || strcmp(s + n - m, end)) return false;
    s[n - m] = 0;
    return true;
}

/* A folder of windows: here, or on another machine. */
static bool is_windows(const char *real) {
    const char *rest = below(real, "/far");
    if (!rest || !*rest) return !strcmp(real, "/windows");
    rest = find('/', rest + 1);
    return rest && !strcmp(rest, "/windows");
}

/* With limits, all that isn't listed is hidden, and nothing gives a way to the windows of others. */
static bool makes_sense(struct view *v) {
    if (v->limits != 2) return v->network < 0;
    if (v->others != HIDDEN) return false;
    if (v->network < 0) v->network = NET_NONE;
    for (int i = 0; i < v->count; i++) {
        const struct place *p = &v->places[i];
        if (p->how == HIDDEN || is_windows(p->real)) continue;
        if (below("/windows", p->real) || below(p->real, "/windows")) return false;
        if (below(p->real, "/proc")) return false;      /* there, programs can be stopped */
        if (p->far) continue;                       /* files of another computer; see far.c */
        const char *rest = below(p->real, "/far"), *deeper = rest && *rest ? find('/', rest + 1) : NULL;
        if (rest && (!deeper || below(deeper, "/windows"))) return false;
    }
    return true;
}

static bool understand(struct view *v, char *line) {
    while (ends_with(line, " ") || ends_with(line, "\r")) { }
    if (!*line || *line == '#') return true;
    char *value = line;
    while (*value && !(value[0] == ':' && value[1] == ' ')) value++;
    if (!*value) return false;
    *value++ = 0;
    while (*value == ' ') value++;
    if (!strcmp(line, "everything else")) {
        v->others = !strcmp(value, "hidden") ? HIDDEN : !strcmp(value, "read") ? READ_ONLY : CHANGES;
        return v->others || !strcmp(value, "as usual");
    }
    if (!strcmp(line, "limits")) {
        if (v->limits) return false;
        v->limits = !strcmp(value, "yes") ? 2 : !strcmp(value, "no") ? 1 : 0;
        return v->limits;
    }
    if (!strcmp(line, "network")) {
        if (v->network >= 0) return false;
        v->network = !strcmp(value, "yes") ? NET_ALL : !strcmp(value, "internet") ? NET_INTERNET : !strcmp(value, "no") ? NET_NONE : -1;
        return v->network >= 0;
    }
    if (v->count == MAX_NAMES || *line != '/') return false;
    struct place *p = &v->places[v->count];
    if (!path_join("/", line, p->name) || !p->name[1]) return false;
    for (int i = 0; i < v->count; i++) if (!strcmp(v->places[i].name, p->name)) return false;
    if (!strcmp(value, "hidden")) p->how = HIDDEN;
    else {
        p->how = ends_with(value, " read") ? READ_ONLY : CHANGES;
        while (ends_with(value, " ")) { }
        if (*value != '/' || !path_join("/", value, p->real)) return false;
        p->far = far_is(p->real);
    }
    v->count++;
    return true;
}

/* 0: done; else VIEW_NONE, VIEW_MEMORY, or the number of the line with a mistake */
int view_load(const char *name, struct view **out) {
    char path[PATH_CAP], line[2 * PATH_CAP + 16];
    size_t size;
    *out = NULL;
    if (!*name || *name == '.' || strlen(name) >= NAME_CAP || find('/', name)) return VIEW_NONE;
    ksnprintf(path, sizeof path, "/home/spaces/%s", name);
    if (fs_stat(path) < 0) return VIEW_NONE;
    char *text = fs_read(path, &size);
    struct view *v = kmalloc(sizeof *v);
    if (!text || !v) { kfree(text); kfree(v); return VIEW_MEMORY; }
    memset(v, 0, sizeof *v);
    strlcpy(v->name, name, sizeof v->name);
    v->network = -1;
    int number = 0;
    for (const char *s = text; *s;) {
        size_t n = 0;
        bool fits = true;
        number++;
        for (; *s && *s != '\n'; s++) if (n < sizeof line - 1) line[n++] = *s; else fits = false;
        line[n] = 0;
        if (*s) s++;
        if (!fits || !understand(v, line)) { kfree(text); kfree(v); return number; }
    }
    if (strlen(text) != size || !makes_sense(v)) { kfree(text); kfree(v); return number + 1; }
    kfree(text);
    *out = v;
    return 0;
}

struct view *view_copy(const struct view *v) {
    struct view *copy = kmalloc(sizeof *copy);
    if (copy) memcpy(copy, v, sizeof *copy);
    return copy;
}

void view_own(struct view *v, const char *path, const char *source) {
    strlcpy(v->own, path, PATH_CAP);
    strlcpy(v->source, source, PATH_CAP);
}
const char *view_source(const struct view *v, const char *path) { return v ? v->source : path; }
const char *view_name(const struct view *v) { return v ? v->name : NULL; }

/* The window that a program has here under this name is really that one, since another has its name already. */
bool view_window(struct view *v, const char *name, const char *real) {
    if (v->count >= MAX_NAMES || strlen(name) >= PATH_CAP || strlen(real) >= PATH_CAP) return false;
    struct place *p = &v->places[v->count++];
    memset(p, 0, sizeof *p);
    p->how = CHANGES;
    strlcpy(p->name, name, sizeof p->name);
    strlcpy(p->real, real, sizeof p->real);
    return true;
}

const char *view_window_name(const struct view *v, const char *real) {
    for (int i = 0; v && i < v->count; i++) if (v->places[i].how == CHANGES && !strcmp(v->places[i].real, real)) return v->places[i].name;
    return real;
}

/* ---- names ---- */
static const struct place *place_of(const struct view *v, const char *path) {
    const struct place *best = NULL;
    for (int i = 0; i < v->count; i++) {
        const struct place *p = &v->places[i];
        if (below(path, p->name) && (!best || strlen(p->name) > strlen(best->name))) best = p;
    }
    return best;
}

static const char *in_space(const struct view *v, const char *path, char out[PATH_CAP]) {
    const struct place *p = place_of(v, path);
    /* In a snapshot, files have their real names, and what is hidden here would be there. So it must be named to be seen. */
    if (!p && v->count && below(path, SNAPSHOTS)) return NULL;
    if (!p) return v->others == HIDDEN ? NULL : path;
    if (p->how == HIDDEN || (p->far && !far_is(p->real))) return NULL;      /* or no longer: then it is something else */
    const char *rest = below(path, p->name), *folder = p->real[1] ? p->real : "";
    if (strlen(folder) + strlen(rest) >= PATH_CAP) return NULL;
    ksnprintf(out, PATH_CAP, "%s%s", folder, rest);
    if (!*out) strlcpy(out, "/", PATH_CAP);
    return out;
}

/* The real name of path; NULL: there is nothing with this name. */
const char *view_real(const struct view *v, const char *path, char out[PATH_CAP]) {
    if (!v) return path;
    return v->own[0] && !strcmp(path, v->own) ? v->source : in_space(v, path, out);
}

static bool there(const struct place *p) {       /* without asking another computer: this mustn't wait */
    return p->far || far_is(p->real) ? far_is(p->real) : fs_stat(p->real) != FS_NONE;
}

/* Is it a folder on the way to one of the places? Then it is there, even if nothing else makes it so. */
static bool on_the_way(const struct view *v, const char *path) {
    for (int i = 0; v && i < v->count; i++) {
        const struct place *p = &v->places[i];
        const char *rest = p->how == HIDDEN ? NULL : below(p->name, path);
        if (rest && *rest && there(p)) return true;
    }
    return false;
}

/* Whether the space allows it. Reading always: what is hidden just isn't there. */
bool view_may(const struct view *v, const char *path, int what) {
    char real[PATH_CAP];
    if (!v || !(what & (WRITE | ADD | REMOVE))) return true;
    const struct place *p = place_of(v, path);
    const char *there = in_space(v, path, real);
    if (!there || (p ? p->how : v->others) == READ_ONLY) return false;
    if (!strcmp(path, v->own) && strcmp(there, v->source)) return false;    /* it reads itself there, not this file */
    if (what & ADD) {                           /* a folder that is only on the way holds nothing else */
        char folder[PATH_CAP];
        path_join(path, "..", folder);
        const char *in = view_real(v, folder, real);
        if ((!in || fs_stat(in) != FS_DIR) && on_the_way(v, folder)) return false;
    }
    if (what & REMOVE) for (int i = 0; i < v->count; i++) if (below(v->places[i].name, path)) return false;
    return true;
}

/* ---- a space with limits ---- */
int view_limits(const struct view *v) { return v && v->limits == 2 ? v->network : -1; }

/* Whether this is a new window, directly in a folder of windows. */
bool view_makes_owned(const struct view *v, const char *path) {
    const struct place *p = place_of(v, path);
    if (!p || p->how != CHANGES || !is_windows(p->real)) return false;
    const char *rest = below(path, p->name);
    return rest && rest[0] && rest[1] && !find('/', rest + 1);
}

/* What is hidden just isn't there, so only changes are refused. own: path belongs to the program. */
bool view_allows(const struct view *v, bool own, const char *path, int what) {
    const struct place *p = place_of(v, path);
    int changes = what & (WRITE | ADD | REMOVE);
    if (own) return true;
    if (!p || p->how == HIDDEN) return !changes;
    if (!is_windows(p->real)) return !changes || p->how == CHANGES;
    return !strcmp(path, p->name) || view_makes_owned(v, path) ? !(what & ~LOOK) : false;
}

/* ---- the functions of fs.c, with the names of a space ---- */
#define REAL(otherwise) \
    char buf[PATH_CAP]; \
    const char *real = view_real(v, path, buf); \
    if (!real) return otherwise

int view_stat(const struct view *v, const char *path) {
    char buf[PATH_CAP];
    const char *real = view_real(v, path, buf);
    int size = real ? fs_stat(real) : FS_NONE;
    return size != FS_DIR && on_the_way(v, path) ? FS_DIR : size;
}

/* What to watch for changes: for a folder that is only on the way, everything. */
static const char *watched(const struct view *v, const char *path, char buf[PATH_CAP]) {
    const char *real = view_real(v, path, buf);
    if (!v || (real && fs_stat(real) != FS_NONE)) return real;
    return on_the_way(v, path) ? "/" : NULL;
}
uint32_t view_changes(const struct view *v, const char *path) {
    char buf[PATH_CAP];
    const char *real = watched(v, path, buf);
    return real ? fs_changes(real) : 0;
}
void view_wait(const struct view *v, const char *path, uint32_t seen, bool forever, uint32_t until) {
    char buf[PATH_CAP];
    const char *real = watched(v, path, buf);
    fs_wait(real ? real : path, real ? seen : fs_changes(path), forever, until);
}

static bool listed(const char *names, const char *name, size_t n) {
    for (const char *s = names; *s; s++) {
        const char *start = s;
        while (*s != '\n') s++;
        if ((size_t)(s - start) == n && !memcmp(start, name, n)) return true;
    }
    return false;
}

char *view_list(const struct view *v, const char *path) {
    char buf[PATH_CAP];
    const char *real = view_real(v, path, buf);
    return view_names(v, path, real ? fs_list(real) : NULL);
}

/* found: the names that are really there, or NULL; it is freed. */
char *view_names(const struct view *v, const char *path, char *found) {
    char buf[PATH_CAP], child[PATH_CAP];
    const char *real = view_real(v, path, buf);
    bool far = real && far_is(real);
    if (!v || (!found && !on_the_way(v, path))) return found;
    size_t most = (found ? strlen(found) : 0) + MAX_NAMES * (NAME_CAP + 1) + 1, used = 0;
    char *names = kmalloc(most);
    if (!names) { kfree(found); return NULL; }
    for (char *s = found; s && *s;) {           /* without what is hidden, or replaced by nothing */
        char *end = find('\n', s);
        *end = 0;
        if (path_join(path, s, child) && (far ? view_real(v, child, buf) != NULL || on_the_way(v, child) : view_stat(v, child) != FS_NONE)) {
            memcpy(names + used, s, end - s);
            used += end - s;
            names[used++] = '\n';
        }
        s = end + 1;
    }
    names[used] = 0;
    kfree(found);
    for (int i = 0; i < v->count; i++) {        /* and the places, each where it belongs in the order */
        const struct place *p = &v->places[i];
        const char *rest = p->how == HIDDEN ? NULL : below(p->name, path);
        if (!rest || !*rest || !there(p)) continue;
        size_t n = 0;
        for (rest++; rest[n] && rest[n] != '/'; n++) child[n] = rest[n];
        child[n] = 0;
        if (listed(names, child, n)) continue;
        char *at = names;
        while (*at) {
            char *end = find('\n', at);
            *end = 0;
            int order = strcmp(at, child);
            *end = '\n';
            if (order > 0) break;
            at = end + 1;
        }
        memmove(at + n + 1, at, used + 1 - (at - names));
        memcpy(at, child, n);
        at[n] = '\n';
        used += n + 1;
    }
    return names;
}

uint32_t view_mtime(const struct view *v, const char *path) { REAL(0); return fs_mtime(real); }
int view_owner(const struct view *v, const char *path) { REAL(0); return fs_owner(real); }
int view_read_at(const struct view *v, const char *path, size_t offset, char *to, size_t size) { REAL(FS_NONE); return fs_read_at(real, offset, to, size); }
bool view_write(const struct view *v, const char *path, const char *data, size_t size, bool append) { REAL(false); return size || append ? fs_write(real, data, size, append) : fs_empty(real, task_pid()); }
void view_finish(const struct view *v, const char *path) { REAL(); fs_finish(real); }
bool view_write_at(const struct view *v, const char *path, size_t offset, const char *data, size_t size) { REAL(false); return fs_write_at(real, offset, data, size); }
bool view_resize(const struct view *v, const char *path, size_t size) { REAL(false); return fs_resize(real, size); }
int view_replace(const struct view *v, const char *path, const char *old, size_t old_size, const char *data, size_t size) { REAL(-1); return fs_replace(real, old, old_size, data, size); }
int view_create(const struct view *v, const char *path) { REAL(-1); return fs_create(real); }
int view_take(const struct view *v, const char *path, char *to, size_t cap) { REAL(FS_NONE); return fs_take(real, to, cap); }
bool view_mkdir(const struct view *v, const char *path) { REAL(false); return fs_mkdir(real); }
bool view_mkdir_owned(const struct view *v, const char *path, int owner) { REAL(false); return fs_mkdir_owned(real, owner); }
bool view_remove(const struct view *v, const char *path) { REAL(false); return fs_remove(real); }
bool view_remove_empty(const struct view *v, const char *path) { REAL(false); return fs_remove_empty(real); }
bool view_rename(const struct view *v, const char *path, const char *to) {
    char other[PATH_CAP];
    REAL(false);
    const char *real_to = view_real(v, to, other);
    return real_to && fs_rename(real, real_to);
}
