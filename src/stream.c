/* What a program reads and writes when that isn't the console: a pipe to the next
 * program, or a file. */
#include "kernel.h"

#define PIPE_CAP 16384
#define GROW_CAP (32u << 20)

struct stream {
    int readers, writers;
    char *data;
    size_t start, len, cap;
    bool grow;                                  /* takes more rather than let the writer wait */
    char *path;                                 /* writes go to this file */
};

/* A pipe with one reader and one writer. */
struct stream *stream_pipe(bool grow) {
    struct stream *s = kmalloc(sizeof *s);
    if (!s) return NULL;
    *s = (struct stream){ .readers = 1, .writers = 1, .cap = PIPE_CAP, .grow = grow };
    if (!(s->data = kmalloc(PIPE_CAP))) { kfree(s); return NULL; }
    return s;
}

/* A file to read from; NULL if there is none. */
struct stream *stream_from_file(const char *path) {
    struct stream *s = kmalloc(sizeof *s);
    if (!s) return NULL;
    *s = (struct stream){ .readers = 1 };
    if (!(s->data = fs_read(path, &s->len))) { kfree(s); return NULL; }
    return s;
}

struct stream *stream_to_file(const char *path, bool append) {
    struct stream *s = kmalloc(sizeof *s);
    char *copy = kmalloc(PATH_CAP);
    if (!s || !copy || !(append ? fs_write(path, "", 0, true) : fs_empty(path, 0))) { kfree(s); kfree(copy); return NULL; }
    strlcpy(copy, path, PATH_CAP);
    *s = (struct stream){ .writers = 1, .path = copy };
    return s;
}

/* One more program uses it. */
void stream_share(struct stream *s, bool writes) {
    if (!s) return;
    uint32_t f = irq_save();
    if (writes) s->writers++; else s->readers++;
    irq_restore(f);
}

/* Also when a program is stopped, with interrupts off. */
void stream_close(struct stream *s, bool writes) {
    if (!s) return;
    uint32_t f = irq_save();
    if (writes) s->writers--; else s->readers--;
    if (!s->readers && !s->writers) {
        kfree(s->data);
        kfree(s->path);
        kfree(s);
    } else {
        task_wake(s);
    }
    irq_restore(f);
}

/* Waits for something to read. Returns 0 at the end, -1 if interrupted. */
int stream_read(struct stream *s, char *buf, size_t size) {
    uint32_t f = irq_save();
    bool stop = false;
    while (!s->len && s->writers && !(stop = task_interrupted())) task_wait_on(s);
    size_t n = size < s->len ? size : s->len;
    if (n > 4096) n = 4096;                     /* bounded time with interrupts off */
    memcpy(buf, s->data + s->start, n);
    s->start += n;
    s->len -= n;
    if (!s->len) s->start = 0;
    if (n && s->len <= PIPE_CAP / 2) task_wake(s);  /* not for every byte */
    irq_restore(f);
    return stop && !n ? -1 : (int)n;
}

bool stream_ready(struct stream *s) { return s->len || !s->writers; }

static bool make_room(struct stream *s, size_t n) {
    if (s->start && s->start + s->len + n > s->cap) {
        memmove(s->data, s->data + s->start, s->len);
        s->start = 0;
    }
    if (s->len + n <= s->cap) return true;
    if (!s->grow || s->cap >= GROW_CAP) return false;
    char *more = kmalloc(s->cap * 2);
    if (!more) return false;
    memcpy(more, s->data, s->len);
    kfree(s->data);
    s->data = more;
    s->cap *= 2;
    return true;
}

/* The window that showed it may have been closed: then nobody misses it. */
static bool still_there(const char *path) {
    char folder[PATH_CAP];
    return path_join(path, "..", folder) && fs_stat(folder) == FS_DIR;
}

const char *stream_path(const struct stream *s) { return s ? s->path : NULL; }

enum stream_result stream_write(struct stream *s, const char *data, size_t size) {
    if (s->path) return fs_write(s->path, data, size, true) || (!far_is(s->path) && !still_there(s->path)) ? STREAM_OK : STREAM_FULL;
    while (size) {
        size_t n = size < 4096 ? size : 4096;
        uint32_t f = irq_save();
        enum stream_result r = STREAM_OK;
        while (s->readers && !make_room(s, n)) {
            if (s->grow) { r = STREAM_FULL; break; }
            if (task_interrupted()) { r = STREAM_INTERRUPTED; break; }
            task_wait_on(s);
        }
        if (!s->readers) r = STREAM_CLOSED;
        if (r == STREAM_OK) {
            memcpy(s->data + s->start + s->len, data, n);
            s->len += n;
            task_wake(s);
        }
        irq_restore(f);
        if (r) return r;
        data += n;
        size -= n;
    }
    return STREAM_OK;
}
