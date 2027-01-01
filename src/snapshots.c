/* Snapshots: how all files were at some moment, as in Plan 9. /snapshots/2026/1231 is the one that is made each day,
 * /snapshots/2026/1231-1 the first one of that day that somebody asked for. They can be read, and removed as a whole.
 *
 * A snapshot takes little room. The blocks of large files are not copied: since the disk never writes over a block
 * that is in use, it is enough to name them, and blocks.c keeps what a snapshot names. Small files, which are in the
 * tree itself, are packed into blocks once; the next snapshot names those again, unless the file has changed.
 *
 * In the tree, a snapshot is one node with a body, so it gets to the disk in one step, like any large file. The body is
 * a header; then what there is, each folder followed by what is in it; then a table with places and checksums of blocks.
 * What is in it becomes nodes when somebody looks, for a while. */
#include "node.h"

#define MAGIC 0x31504E53u                       /* "SNP1" */
#define OPEN_MOST 2
#define DAILY_LEAST 7                           /* so many daily ones stay, however full the disk is */
#define DEEPEST (PATH_CAP / 2)
struct header { uint32_t magic, entries, end, table, count, time, spare[2]; };     /* end: of the entries, in bytes */
struct entry { uint32_t first, size, mtime; uint16_t skip, depth, dir, length; };   /* and the name, filled up to 4 */

bool snapshots_removed;                         /* since the last batch */

static uint32_t padded(uint32_t size) { return (size + 3) & ~3u; }

static bool read_header(struct node *root, struct header *h) {
    return root->body && root->size >= sizeof *h && body_read(root->body, 0, (char *)h, sizeof *h) && h->magic == MAGIC && h->end >= sizeof *h
        && h->end <= h->table && h->table <= root->size && h->count <= (root->size - h->table) / 8;
}

/* ---- looking into one ---- */
static struct opened { struct node *root; uint32_t table, count, used; } opened[OPEN_MOST];

static struct opened *opened_of(const struct node *root) {
    for (int i = 0; i < OPEN_MOST; i++) if (opened[i].root == root) return &opened[i];
    return NULL;
}

static void free_frozen(struct node *n) {
    while (n) {
        struct node *next = n->next;
        free_frozen(n->children);
        body_drop(n->body, false);
        fs_free_node(n);
        n = next;
    }
}

void snapshot_close(struct node *root) {
    struct opened *o = opened_of(root);
    if (!o) return;
    free_frozen(root->children);
    root->children = NULL;
    o->root = NULL;
}

static bool read_entries(struct node *root, const struct header *h) {
    static struct node **last[DEEPEST + 1];      /* where the next one of each depth goes */
    char name[NAME_CAP];
    last[0] = &root->children;
    uint32_t deepest = 0;
    for (uint32_t i = 0, at = sizeof *h; i < h->entries; i++) {
        struct entry e;
        if (h->end - at < sizeof e || !body_read(root->body, at, (char *)&e, sizeof e)) return false;
        at += sizeof e;
        if (e.depth > deepest || !e.length || e.length >= NAME_CAP || padded(e.length) > h->end - at || !body_read(root->body, at, name, e.length)) return false;
        at += padded(e.length);
        name[e.length] = 0;
        struct node *n = fs_new_node(name, e.dir);
        if (!n) return false;
        n->frozen = true;
        n->root = root;
        n->size = e.size;
        n->skip = e.skip;
        n->first = e.first;
        n->mtime = e.mtime;
        n->changed = 1;
        *last[e.depth] = n;
        last[e.depth] = &n->next;
        deepest = e.depth;
        if (e.dir && e.depth < DEEPEST) last[++deepest] = &n->children;
    }
    return true;
}

bool snapshot_open(struct node *root) {
    struct opened *o = opened_of(root), *to = &opened[0];
    if (o) { o->used = uptime_ticks(); return true; }
    struct header h;
    if (!read_header(root, &h)) return false;
    for (int i = 0; i < OPEN_MOST; i++) if (!opened[i].root || (to->root && opened[i].used < to->used)) to = &opened[i];
    if (to->root) snapshot_close(to->root);
    *to = (struct opened){ root, h.table, h.count, uptime_ticks() };
    if (read_entries(root, &h)) return true;
    snapshot_close(root);
    return false;
}

void snapshots_idle(void) {
    for (int i = 0; i < OPEN_MOST; i++) if (opened[i].root && uptime_ticks() - opened[i].used > 60 * TIMER_HZ) snapshot_close(opened[i].root);
}

struct body *snapshot_body(struct node *n) {
    const struct opened *o = opened_of(n->root);
    if (n->body || !o) return n->body;
    uint32_t count = (n->skip + n->size + BLOCK - 1) / BLOCK;
    if (n->first > o->count || count > o->count - n->first) return NULL;
    uint32_t *pairs = kmalloc(count * 8);
    struct body *body = pairs ? body_new() : NULL;
    if (body && body_read(n->root->body, o->table + n->first * 8, (char *)pairs, count * 8) && body_view(body, pairs, count)) n->body = body;
    else body_drop(body, false);
    kfree(pairs);
    return n->body;
}

/* ---- making one ---- */
static struct {
    struct body *index, *pool;                  /* pool: the small files that are new */
    uint32_t at, packed, entries;
    uint32_t *table, count, cap;                /* pairs */
    bool ok;
} out;
#define IN_POOL 0x80000000u                     /* in the table's part that comes last, as long as its place isn't known */

static void add(const void *data, uint32_t size) {
    out.ok = out.ok && body_write(out.index, out.at, data, size);
    out.at += size;
}

/* The index is written in pieces of this size: each write looks for its block. */
static uint8_t piece[4096];
static uint32_t filled;
static void flush_piece(void) { add(piece, filled); filled = 0; }
static void put(const void *data, uint32_t size) {
    if (filled + size > sizeof piece) flush_piece();
    memcpy(piece + filled, data, size);
    filled += size;
}

static void name_block(uint32_t at, uint32_t crc) {
    if (out.count == out.cap) {
        uint32_t cap = out.cap ? out.cap * 2 : 1024, *bigger = kmalloc(cap * 8);
        if (!bigger) { out.ok = false; return; }
        if (out.count) memcpy(bigger, out.table, out.count * 8);
        kfree(out.table);
        out.table = bigger;
        out.cap = cap;
    }
    out.table[2 * out.count] = at;
    out.table[2 * out.count++ + 1] = crc;
}

static void put_file(struct node *n, struct node *old, struct entry *e) {
    const struct before *b = n->before;
    struct body *body = b ? b->body : n->body;
    e->size = b ? b->size : n->size;
    e->mtime = b ? b->mtime : n->mtime;
    if (!e->size) return;
    if (body) {
        e->first = out.count;
        uint32_t count = (e->size + BLOCK - 1) / BLOCK;
        for (uint32_t i = 0; i < count && out.ok; i++) name_block(i < body->count ? body->b[i].at : 0, i < body->count ? body->b[i].crc : 0);
    } else if (fs_same(n, b, old)) {            /* the same blocks again; the file before often ends in the first */
        const struct block *p = snapshot_body(old)->b;
        uint32_t count = snapshot_body(old)->count;
        e->skip = old->skip;
        bool shared = out.count && p[0].at && out.table[2 * out.count - 2] == p[0].at;
        e->first = out.count - shared;
        for (uint32_t i = shared; i < count; i++) name_block(p[i].at, p[i].crc);
    } else {
        e->first = IN_POOL | out.packed / BLOCK;
        e->skip = out.packed % BLOCK;
        out.ok = out.ok && body_write(out.pool, out.packed, b ? b->data : n->data, e->size);
        out.packed += e->size;
    }
}

static void put_folder(struct node *dir, struct node *old, int depth) {
    for (struct node *n = dir->children, *o = old ? old->children : NULL; n && out.ok; n = n->next) {
        if (n->owner || n->snapshot || (depth == 0 && (!strcmp(n->name, "tmp") || !strcmp(n->name, "windows") || !strcmp(n->name, SNAPSHOTS + 1)))) continue;
        while (o && strcmp(o->name, n->name) < 0) o = o->next;
        struct node *was = o && !strcmp(o->name, n->name) && o->dir == n->dir ? o : NULL;
        struct entry e = { .depth = depth, .dir = n->dir, .length = strlen(n->name), .mtime = n->mtime };
        if (!n->dir) put_file(n, was, &e);
        put(&e, sizeof e);
        put(n->name, e.length);
        put("\0\0\0", padded(e.length) - e.length);
        out.entries++;
        if (n->dir && depth < DEEPEST) put_folder(n, was, depth + 1);
    }
}

static void date(uint32_t days, uint32_t *year, uint32_t *month, uint32_t *day) {     /* days since 1970 */
    uint32_t z = days + 719468, era = z / 146097, d = z % 146097, y = (d - d / 1460 + d / 36524 - d / 146096) / 365;
    uint32_t in_year = d - (365 * y + y / 4 - y / 100), m = (5 * in_year + 2) / 153;
    *day = in_year - (153 * m + 2) / 5 + 1;
    *month = m < 10 ? m + 3 : m - 9;
    *year = y + era * 400 + (*month <= 2);
}

static struct node *newest(void) {
    struct node *all = fs_child(&fs_root, SNAPSHOTS + 1), *best = NULL;
    for (struct node *y = all ? all->children : NULL; y; y = y->next)
        for (struct node *s = y->children; s; s = s->next) if (s->snapshot && (!best || (int32_t)(s->mtime - best->mtime) >= 0)) best = s;
    return best;
}

/* Runs while nothing else does, when all blocks are written and the batch is about to be put together, which then has
 * the snapshot, too. */
int snapshot_make(bool daily, char name[16]) {
    uint32_t year, month, day, now = clock_epoch();
    char file[12];
    if (!blocks_total) return -1;
    date(now / 86400, &year, &month, &day);
    ksnprintf(file, sizeof file, "%02u%02u", month, day);
    for (int i = 1; !daily; i++) {
        ksnprintf(file, sizeof file, "%02u%02u-%d", month, day, i);
        if (!fs_snapshot_node(year, file, false)) break;
        if (i == 999) return -1;
    }
    ksnprintf(name, 16, "%04u/%s", year, file);
    if (fs_snapshot_node(year, file, false)) return 0;

    memset(&out, 0, sizeof out);
    filled = 0;
    out.index = body_new();
    out.pool = body_new();
    out.ok = out.index && out.pool;
    struct header h = { .magic = MAGIC, .time = now };
    put(&h, sizeof h);
    struct node *old = newest();
    if (old && !snapshot_open(old)) old = NULL;
    put_folder(&fs_root, old, 0);
    flush_piece();
    h.end = out.at;
    /* Now the places of the new blocks are known, and their checksums when they are written. */
    blocks_clean(~0u);
    uint32_t pool = out.count;
    for (uint32_t i = 0; out.ok && i < out.pool->count; i++) name_block(out.pool->b[i].at, out.pool->b[i].crc);
    h.entries = out.entries;
    h.table = out.at;
    h.count = out.count;
    if (out.count) add(out.table, out.count * 8);
    for (uint32_t at = sizeof h, i = 0; out.ok && i < out.entries; i++) {
        struct entry e;
        if (!body_read(out.index, at, (char *)&e, sizeof e)) { out.ok = false; break; }
        if (e.first & IN_POOL) {
            e.first = pool + (e.first & ~IN_POOL);
            out.ok = body_write(out.index, at, (const char *)&e, sizeof e);
        }
        at += sizeof e + padded(e.length);
    }
    out.ok = out.ok && body_write(out.index, 0, (const char *)&h, sizeof h);
    blocks_clean(~0u);
    struct node *n = out.ok && !blocks_failed ? fs_snapshot_node(year, file, true) : NULL;
    if (n) {
        for (uint32_t i = 0; i < out.count; i++) blocks_keep(out.table[2 * i]);
        blocks_kept(true);
        n->snapshot = n->frozen = true;
        n->body = out.index;
        n->size = out.at;
        n->mtime = now;
        body_drop(out.pool, true);
    } else {
        body_free(out.pool);
        body_free(out.index);
    }
    kfree(out.table);
    return n ? 1 : -1;
}

/* ---- which blocks they need ---- */
bool snapshots_mark(void) {
    static uint32_t some[1024];
    bool ok = true;
    struct node *all = fs_child(&fs_root, SNAPSHOTS + 1);
    for (struct node *y = all ? all->children : NULL; y; y = y->next)
        for (struct node *s = y->children; s; s = s->next) {
            struct header h;
            if (!s->snapshot) continue;
            if (!read_header(s, &h)) { ok = false; continue; }
            for (uint32_t i = 0; i < h.count;) {
                uint32_t n = h.count - i < 512 ? h.count - i : 512;
                if (!body_read(s->body, h.table + i * 8, (char *)some, n * 8)) { ok = false; break; }
                for (uint32_t k = 0; k < n; k++) blocks_keep(some[2 * k]);
                i += n;
            }
        }
    blocks_kept(!ok);                           /* if one can't be read, nothing that was kept is let go */
    return ok;
}

bool snapshots_thin(void) {
    if (!blocks_total || snapshots_removed || blocks_waiting || blocks_free >= blocks_total / 10 || blocks_only_kept() < blocks_total / 50) return false;
    struct node *all = fs_child(&fs_root, SNAPSHOTS + 1), *oldest = NULL, *in = NULL;
    int daily = 0;
    for (struct node *y = all ? all->children : NULL; y; y = y->next)
        for (struct node *s = y->children; s; s = s->next) if (s->snapshot && strlen(s->name) == 4) { if (!daily++) { oldest = s; in = y; } }
    if (daily <= DAILY_LEAST) return false;
    char path[64];
    ksnprintf(path, sizeof path, SNAPSHOTS "/%s/%s", in->name, oldest->name);
    kprintf("\nThe disk is nearly full: the snapshot of %s/%s was removed.\n", in->name, oldest->name);
    return fs_remove(path);
}
