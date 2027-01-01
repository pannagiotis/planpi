/* Keeps the files on the disk.
 *
 * Files are used in RAM; a task writes what has changed to the disk, about once a
 * second. The disk is a label followed by two halves, of which one is in use. A half
 * is a header and then batches, one after the other. The first batch holds the whole
 * tree, each later one what changed since. A batch counts only if its checksum is
 * right, so one that was being written when the power went is as if it had never been
 * started, and the files are those of the batch before it.
 *
 * When a half is full, or much larger than the files in it, the whole tree goes into
 * the other half; its header is written last, and makes it the one in use.
 *
 * Behind the halves are blocks with the contents of large files (blocks.c). For those the tree has only the places and
 * checksums of their blocks, and they are on the disk before the batch that names them.
 *
 * A file that a program is writing anew stays on the disk as it was before, until that is finished (fs_empty).
 *
 * If something on the disk is damaged, it is repaired at the start. Each record has checksums of its own, so what is
 * around a damaged one is still good; a batch that can't be read doesn't hide those after it; the other half often has
 * an earlier version. What has lost its folder, or is only there as it was before, goes to /recovered. Then the
 * whole tree is written anew.
 *
 * Until 0.47 there were no blocks, and names had at most 63 bytes; in 0.48 there were no snapshots, and records had no
 * checksums. Such a disk is read, and gets the new kind of half with the first change. */
#include "node.h"

#define SECTOR 512
#define NAME "planpi"
#define KIND " disk 3\n"                       /* the label: a name, this, and the size of a half in sectors */
#define OLD_KIND " disk 2\n"
#define OLDEST_KIND " disk 1\n"
#define FIRST 8                                 /* sector where the first half starts */
static const uint32_t half_magic[] = { 0, 0x464C4148u, 0x32464C48u, 0x33464C48u };     /* for each kind */
#define NOW 3
#ifndef HALF_LEAST
#define HALF_LEAST (16u * 2048)                 /* sectors; Plan Π's own files need some MB */
#endif
#define HALF_MOST (64u * 2048)
#define BATCH_MAGIC 0x48435442u
#define MAX_ID 65535

struct half { uint32_t magic, generation, sectors, crc; };
struct batch { uint32_t magic, generation, number, size, data_crc, crc; };
/* After it come the name and size bytes, each filled up to 4. */
struct record { uint32_t head, sum, id, parent, kind, size, mtime, length; };   /* head: checksum of the rest of it, and the name; sum: of the data */
struct middle_record { uint32_t id, parent, kind, size, mtime, length; };
struct old_record { uint32_t id, parent, kind, size, mtime; char name[64]; };
enum { FILE = 1, FOLDER, DELETED, IN_BLOCKS, SNAPSHOT };    /* the last two: the data is the size, and then place and checksum of each block */

enum store_state store_state = STORE_NONE;
static uint32_t half_sectors, generation, number, position, snapshot_end, last_id;
static int half = -1;                           /* in use; -1: none yet */
static int half_kind = NOW;                     /* 1 or 2: from an earlier version. Then, */
static bool anew;                               /* or when it was damaged, the next batch goes into the other */
bool store_repaired;
static volatile uint32_t saved;                 /* fs_save_count when last saved */
static const char request, done;                /* channels */
static volatile bool wanted;
static volatile uint32_t snapshots_wanted, snapshots_done;     /* how many were asked for */
static int snapshot_result;
static char snapshot_name[16];
static uint32_t today;                          /* the day of the last daily snapshot, or when there was no need for one */
static uint8_t buffer[64 * 1024] __attribute__((aligned(16)));

uint32_t crc32(uint32_t crc, const void *data, size_t size) {
    static uint32_t table[4][256];
    if (!table[3][255]) {
        for (uint32_t i = 0; i < 256; i++) {
            uint32_t c = i;
            for (int k = 0; k < 8; k++) c = c & 1 ? c >> 1 ^ 0xEDB88320u : c >> 1;
            table[0][i] = c;
        }
        for (uint32_t i = 0; i < 256; i++) for (int k = 1; k < 4; k++) table[k][i] = table[0][table[k - 1][i] & 255] ^ table[k - 1][i] >> 8;
    }
    crc = ~crc;
    const uint8_t *p = data;
    for (; size && (uintptr_t)p % 4; size--, p++) crc = table[0][(crc ^ *p) & 255] ^ crc >> 8;
    for (; size >= 4; size -= 4, p += 4) {      /* four bytes at once */
        crc ^= *(const uint32_t *)p;
        crc = table[3][crc & 255] ^ table[2][crc >> 8 & 255] ^ table[1][crc >> 16 & 255] ^ table[0][crc >> 24];
    }
    for (; size--; p++) crc = table[0][(crc ^ *p) & 255] ^ crc >> 8;
    return ~crc;
}

static uint32_t half_start(int h) { return FIRST + h * half_sectors; }
static uint32_t sectors_for(uint32_t bytes) { return (bytes + SECTOR - 1) / SECTOR; }
static uint32_t padded(uint32_t size) { return (size + 3) & ~3u; }

/* ---- writing ---- */
static struct { uint32_t sector, fill, size, crc, end; bool ok; } out;

static void out_sectors(void) {
    uint32_t n = sectors_for(out.fill);
    memset(buffer + out.fill, 0, n * SECTOR - out.fill);
    if (out.ok && n) out.ok = n <= out.end - out.sector && disk_write(out.sector, buffer, n);
    out.sector += n;
    out.fill = 0;
}

static void out_bytes(const void *data, uint32_t size) {
    const char *from = data;
    while (size) {
        uint32_t n = sizeof buffer - out.fill;
        if (n > size) n = size;
        memcpy(buffer + out.fill, from, n);
        out.fill += n;
        out.size += n;
        from += n;
        size -= n;
        if (out.fill == sizeof buffer) out_sectors();
    }
}

/* What the disk is to have of a file: until it is written, what it held before. */
static struct body *body_of(const struct node *n) { return n->before ? n->before->body : n->body; }
static uint32_t size_of(const struct node *n) { return n->before ? n->before->size : n->size; }
static uint32_t data_size(const struct node *n) { return n->dir && !n->snapshot ? 0 : body_of(n) ? 4 + 8 * body_of(n)->count : size_of(n); }

static uint32_t head_of(const struct record *r, const char *name) {
    return crc32(crc32(generation, &r->sum, sizeof *r - 4), name, r->length);      /* the generation: what is left of an earlier one isn't taken for it */
}

static void out_node(const struct node *n, uint32_t parent, int kind) {
    struct body *body = kind == DELETED ? NULL : body_of(n);
    if (body) kind = n->snapshot ? SNAPSHOT : IN_BLOCKS;
    struct record r = { 0, 0, n->id, parent, kind, kind == DELETED ? 0 : data_size(n), n->before ? n->before->mtime : n->mtime, kind == DELETED ? 0 : strlen(n->name) };
    const char *data = body || !r.size ? NULL : n->before ? n->before->data : n->data;
    uint32_t size = size_of(n);
    if (body) {
        r.sum = crc32(0, &size, 4);
        for (uint32_t i = 0; i < body->count; i++) r.sum = crc32(r.sum, (uint32_t[]){ body->b[i].at, body->b[i].crc }, 8);
    } else r.sum = crc32(0, data, r.size);
    r.head = head_of(&r, n->name);
    out.crc = crc32(out.crc, &r.head, 4);
    out_bytes(&r, sizeof r);
    out_bytes(n->name, r.length);
    out_bytes("\0\0\0", padded(r.length) - r.length);
    if (body) {
        out_bytes(&size, 4);
        for (uint32_t i = 0; i < body->count; i++) out_bytes(&(uint32_t[]){ body->b[i].at, body->b[i].crc }, 8);
        body_saved(body);
    } else out_bytes(data, r.size);
    out_bytes("\0\0\0", padded(r.size) - r.size);
}

/* What is in a snapshot is no business of the tree. */
static const struct node *children(const struct node *n) { return n->snapshot ? NULL : n->children; }

static const struct node *windows;              /* /windows, while a batch is put together */

static bool left_out(const struct node *dir, const struct node *c) {
    return c->owner || (dir == windows && !fs_window_lasts(c));
}

/* What is left out may have been on the disk before, for instance if it was moved there. */
static uint32_t count_there(const struct node *n) {
    uint32_t count = n->id != 0;
    for (const struct node *c = children(n); c; c = c->next) count += count_there(c);
    return count;
}

static void take_off(struct node *n, bool all) {
    if (n->id && !all) out_node(n, 0, DELETED);
    n->id = 0;
    n->dirty = true;
    for (struct node *c = (struct node *)children(n); c; c = c->next) take_off(c, all);
}

static uint32_t cost(const struct node *dir, bool all) {
    uint32_t sum = 0;
    for (const struct node *c = children(dir); c; c = c->next) {
        if (left_out(dir, c)) { if (!all) sum += count_there(c) * sizeof(struct record); continue; }
        if (all || c->dirty) sum += sizeof(struct record) + padded(strlen(c->name)) + padded(data_size(c));
        sum += cost(c, all);
    }
    return sum;
}

static void out_tree(struct node *dir, bool all) {
    for (struct node *c = (struct node *)children(dir); c; c = c->next) {
        if (left_out(dir, c)) { take_off(c, all); continue; }
        if (all || !c->id) c->id = ++last_id;
        if (all || c->dirty) out_node(c, dir->id, c->dir ? FOLDER : FILE);
        c->dirty = false;
        out_tree(c, all);
    }
}

static uint32_t count_new(const struct node *dir) {
    uint32_t n = 0;
    for (const struct node *c = children(dir); c; c = c->next) if (!left_out(dir, c)) n += !c->id + count_new(c);
    return n;
}

static void bury(void) {
    while (fs_graves) {
        struct node *n = fs_graves;
        fs_graves = n->next;
        fs_free_node(n);
    }
}

static bool write_label(void) {
    memset(buffer, 0, SECTOR);
    ksnprintf((char *)buffer, SECTOR, NAME KIND "%u", half_sectors);
    return disk_write(0, buffer, 1) && disk_flush(false);
}

/* Writes what has changed as one batch. Nothing else runs while it is put together,
 * so it holds the files as they were at one moment. */
#ifdef HOST
void batch_formed(void);
#endif
static bool save(bool daily) {
    if (half < 0 && !write_label()) return false;
    /* What the batch will name must be there before it. Most of that is done while programs run; some may have changed more meanwhile. */
    for (int round = 0; round < 3 && (blocks_dirty() || blocks_unflushed); round++) {
        for (uint32_t left = blocks_dirty() + 16; left >= 16 && blocks_dirty(); left -= 16) {
            preempt_disable();
            blocks_clean(16);
            preempt_enable();
            task_sleep(0);
        }
        blocks_unflushed = false;
        if (!disk_flush(false)) return false;
    }
    preempt_disable();
    blocks_clean(~0u);
    if (blocks_unflushed && !blocks_failed) {
        blocks_unflushed = false;
        if (!disk_flush(true)) blocks_failed = true;
    }
    static uint32_t asked;
    asked = snapshots_wanted;
    bool snapshot = asked != snapshots_done || daily;
    if (snapshot && !blocks_failed) {
        snapshot_result = snapshot_make(asked == snapshots_done, snapshot_name);
        if (blocks_unflushed && !blocks_failed) {
            blocks_unflushed = false;
            if (!disk_flush(true)) blocks_failed = true;
        }
    }
    if (blocks_failed) { preempt_enable(); return false; }
    uint32_t count = fs_save_count, graves = 0;
#ifdef HOST
    batch_formed();
#endif
    for (windows = fs_root.children; windows && strcmp(windows->name, "windows"); windows = windows->next) { }
    for (struct node *n = fs_graves; n; n = n->next) graves++;
    uint32_t bytes = cost(&fs_root, false) + graves * sizeof(struct record);
    if (!bytes && half >= 0 && !anew) {                  /* changed and changed back */
        preempt_enable();
        saved = count;
        snapshots_done = asked;
        return true;
    }
    uint32_t id_limit = 4096 + 4 * fs_count < MAX_ID ? 4096 + 4 * fs_count : MAX_ID;
    uint32_t end = half < 0 ? 0 : half_start(half) + half_sectors;
    bool all = half < 0 || anew || 1 + sectors_for(bytes) > end - position || last_id + count_new(&fs_root) > id_limit
        || position - half_start(half) > 4096 + 3 * (snapshot_end - half_start(half));
    int into = !all ? half : half < 0 ? 0 : !half;
    if (all) {
        generation++;
        number = 0;
        last_id = 0;
        position = half_start(into) + 1;
        end = half_start(into) + half_sectors;
        bury();
    }
    memset(&out, 0, sizeof out);
    out.sector = position + 1;
    out.end = end;
    out.ok = position < end;
    out_tree(&fs_root, all);
    for (struct node *n = fs_graves; n; n = n->next) out_node(n, 0, DELETED);
    bury();
    bool fewer = snapshots_removed;
    snapshots_removed = false;
    blocks_batch();
    out_sectors();
    struct batch b = { BATCH_MAGIC, generation, ++number, out.size, out.crc, 0 };
    b.crc = crc32(0, &b, sizeof b - 4);
    memset(buffer, 0, SECTOR);
    memcpy(buffer, &b, sizeof b);
    bool ok = out.ok && disk_write(position, buffer, 1);
    preempt_enable();
    if (!ok || !disk_flush(false)) return false;

    position = out.sector;
    if (all) {
        struct half h = { half_magic[NOW], generation, half_sectors, 0 };
        h.crc = crc32(0, &h, sizeof h - 4);
        memset(buffer, 0, SECTOR);
        memcpy(buffer, &h, sizeof h);
        if (!disk_write(half_start(into), buffer, 1) || !disk_flush(false)) return false;
        half = into;
        snapshot_end = position;
        bool label = half_kind != NOW;
        anew = false;
        half_kind = NOW;
        if (label && !write_label()) return false;
    }
    preempt_disable();
    blocks_committed();
    if (fewer && !snapshots_removed) snapshots_mark();
    else snapshots_removed |= fewer;
    preempt_enable();
    saved = count;
    snapshots_done = asked;
    return true;
}

/* Whether the settings want a snapshot each day. */
static bool wants_daily(void) {
    size_t size;
    char *text = fs_read("/home/settings/general", &size);
    bool no = false;
    for (const char *s = text; s && *s; s++) {
        if (size - (s - text) >= 14 && !memcmp(s, "snapshots: off", 14)) no = true;
        while (*s && *s != '\n') s++;
        if (!*s) break;
    }
    kfree(text);
    return !no;
}

/* One round of the disk task. */
void store_step(void) {
    if (store_state != STORE_ON) return;
    uint32_t day = clock_epoch() / 86400;
    preempt_disable();
    fs_finish_old(30 * TIMER_HZ);
    snapshots_thin();
    snapshots_idle();
    preempt_enable();
    bool daily = day != today && blocks_total && wants_daily();
    if (!daily || snapshots_done == snapshots_wanted) today = day;
    if (saved == fs_save_count && snapshots_done == snapshots_wanted && !daily) return;
    if (save(daily)) return;
    store_state = STORE_FAILED;
    preempt_disable();
    fs_keep_graves = false;
    fs_finish_old(0);
    bury();
    preempt_enable();
    kprintf("\nThe disk has failed. Changes to files are no longer saved.\n");
}

void store_task(void *arg) {
    (void)arg;
    for (;;) {
        store_step();
        uint32_t f = irq_save();
        wanted = false;
        task_wake(&done);
        irq_restore(f);
        f = irq_save();
        if (!wanted) task_wait_until(&request, uptime_ticks() + TIMER_HZ);
        irq_restore(f);
    }
}

bool store_saved(void) { return store_state == STORE_ON && saved == fs_save_count && !fs_unfinished; }

/* Waits until all changes made so far are on the disk; false if that isn't possible. */
bool store_sync(void) {
    fs_finish_all(-1);
    uint32_t f = irq_save(), until = fs_save_count;
    bool stop = false;
    while (store_state == STORE_ON && (int32_t)(saved - until) < 0 && !stop) {
        wanted = true;
        task_wake(&request);
        task_wait_on(&done);
        stop = task_interrupted();
    }
    irq_restore(f);
    return store_state == STORE_ON && !stop;
}

int store_snapshot(char name[16]) {
    if (store_state != STORE_ON || !blocks_total) return SNAPSHOT_NONE;
    uint32_t f = irq_save(), mine = ++snapshots_wanted;
    bool stop = false;
    while (store_state == STORE_ON && (int32_t)(snapshots_done - mine) < 0 && !stop) {
        wanted = true;
        task_wake(&request);
        task_wait_on(&done);
        stop = task_interrupted();
    }
    irq_restore(f);
    strlcpy(name, snapshot_name, 16);
    return store_state != STORE_ON || stop ? SNAPSHOT_FAILED : snapshot_result < 0 ? SNAPSHOT_FULL : SNAPSHOT_MADE;
}

/* ---- reading, at start ---- */
struct entry { struct record r; char *name; uint32_t at; struct node *node; };  /* at: ~0 = in the tree */
static struct entry *entries;
static uint32_t entry_cap;

static struct entry *entry(uint32_t id) {
    if (!id || id > MAX_ID) return NULL;
    if (id >= entry_cap) {
        uint32_t cap = id * 2 < 256 ? 256 : id * 2 > MAX_ID ? MAX_ID + 1 : id * 2;
        struct entry *bigger = kmalloc(cap * sizeof *bigger);
        if (!bigger) return NULL;
        memset(bigger, 0, cap * sizeof *bigger);
        if (entries) memcpy(bigger, entries, entry_cap * sizeof *bigger);
        kfree(entries);
        entries = bigger;
        entry_cap = cap;
    }
    return &entries[id];
}

/* Copies part of a batch's data; the buffer keeps the last piece read. */
static uint32_t in_first, in_count;
static bool in_bytes(uint32_t sector, uint32_t offset, void *to, uint32_t size) {
    char *p = to;
    while (size) {
        uint32_t s = sector + offset / SECTOR, skip = offset % SECTOR;
        if (s < in_first || s >= in_first + in_count) {
            in_first = s;
            in_count = sizeof buffer / SECTOR;
            if (in_count > disk_sectors - s) in_count = disk_sectors - s;
            if (!disk_read(s, buffer, in_count)) { in_count = 0; return false; }
        }
        uint32_t from = (s - in_first) * SECTOR + skip, n = in_count * SECTOR - from;
        if (n > size) n = size;
        memcpy(p, buffer + from, n);
        p += n;
        offset += n;
        size -= n;
    }
    return true;
}

enum result { GOOD, END, BAD, BROKEN };         /* END: no valid batch here. BAD: there is one, but damaged. BROKEN: it makes no sense, or there is no memory */

/* What the repair has to tell; it goes into a file. */
static char report[4096];
static uint32_t reported, problems;
static void note(const char *what, const char *name) {
    problems++;
    if (reported < sizeof report - 400) reported += ksnprintf(report + reported, sizeof report - reported, "%s%s\n", what, name);
}

/* A record's header and name: false if they aren't right. at: where it begins; moved to its data. */
static bool in_record(uint32_t start, uint32_t *at, uint32_t size, struct record *r, char name[NAME_CAP]) {
    if (size - *at < sizeof *r || !in_bytes(start, *at, r, sizeof *r)) return false;
    uint32_t left = size - *at - sizeof *r;
    if (r->kind < FILE || r->kind > SNAPSHOT || !r->id || r->id > MAX_ID || r->length >= NAME_CAP || padded(r->length) > left
        || r->size > left - padded(r->length) || !in_bytes(start, *at + sizeof *r, name, r->length) || r->head != head_of(r, name)) return false;
    name[r->length] = 0;
    *at += sizeof *r + padded(r->length);
    return true;
}

static uint32_t in_sum(uint32_t start, uint32_t at, uint32_t size, uint32_t crc, bool *ok) {
    static char piece[4096];
    while (size) {
        uint32_t n = size < sizeof piece ? size : sizeof piece;
        if (!in_bytes(start, at, piece, n)) { *ok = false; return 0; }
        crc = crc32(crc, piece, n);
        at += n;
        size -= n;
    }
    return crc;
}

static bool take_record(uint32_t start, uint32_t at, const struct record *r, const char *name) {
    struct entry *e = entry(r->id);
    char *copy = r->kind == DELETED ? NULL : kmalloc(strlen(name) + 1);
    if (!e || (!copy && r->kind != DELETED)) { kfree(copy); return false; }
    if (copy) strlcpy(copy, name, strlen(name) + 1);
    kfree(e->name);
    /* Where the data is, in units of 4 bytes: enough for 16 GiB. */
    *e = (struct entry){ *r, copy, start * (SECTOR / 4) + at / 4, NULL };
    if (r->id > last_id) last_id = r->id;
    return true;
}

/* Takes what is still good out of size bytes. */
static bool salvage(uint32_t start, uint32_t size) {
    bool gap = false;
    for (uint32_t at = 0; at < size;) {
        struct record r;
        char name[NAME_CAP];
        bool ok = true;
        if (!in_record(start, &at, size, &r, name)) {
            if (!gap) problems++;
            gap = true;
            at += 4;
            continue;
        }
        gap = false;
        if (in_sum(start, at, r.size, 0, &ok) != r.sum || !ok) note("This version of it couldn't be read: ", name);
        else if (!take_record(start, at, &r, name)) return false;
        at += padded(r.size);
    }
    return true;
}

static bool batch_at(uint32_t sector, uint32_t end, struct batch *b) {
    return sector + 1 < end && in_bytes(sector, 0, b, sizeof *b) && b->magic == BATCH_MAGIC && b->crc == crc32(0, b, sizeof *b - 4)
        && b->size <= (end - sector - 1) * SECTOR;
}

/* The next batch after a place where there should have been one; 0: there is none, so that was the end. */
static uint32_t later_batch(uint32_t from, uint32_t end) {
    struct batch b;
    for (uint32_t s = from; s + 1 < end; s++) if (batch_at(s, end, &b) && b.generation == generation && b.number > number) return s;
    return 0;
}

/* Reads the batch at position into the entries. */
static enum result read_batch(uint32_t end) {
    struct batch b;
    if (!batch_at(position, end, &b) || b.generation != generation || b.number != number + 1) return END;
    uint32_t start = position + 1, crc = 0, at = 0;
    bool ok = true;
    struct record r;
    char name[NAME_CAP];
    if (half_kind == NOW) {
        while (ok && at < b.size && in_record(start, &at, b.size, &r, name) && in_sum(start, at, r.size, 0, &ok) == r.sum) {
            crc = crc32(crc, &r.head, 4);
            at += padded(r.size);
        }
        if (at != b.size) ok = false;
    } else crc = in_sum(start, 0, b.size, 0, &ok);
    if (!ok || crc != b.data_crc) return BAD;
    for (at = 0; at < b.size; at += padded(r.size)) {
        if (half_kind == NOW) { if (!in_record(start, &at, b.size, &r, name)) return BROKEN; }
        else if (half_kind == 2) {
            struct middle_record m;
            if (b.size - at < sizeof m || !in_bytes(start, at, &m, sizeof m)) return BROKEN;
            at += sizeof m;
            if (m.length >= NAME_CAP || padded(m.length) > b.size - at || !in_bytes(start, at, name, m.length)) return BROKEN;
            name[m.length] = 0;
            at += padded(m.length);
            r = (struct record){ 0, 0, m.id, m.parent, m.kind, m.size, m.mtime, m.length };
        } else {
            struct old_record old;
            if (b.size - at < sizeof old || !in_bytes(start, at, &old, sizeof old)) return BROKEN;
            at += sizeof old;
            old.name[sizeof old.name - 1] = 0;
            strlcpy(name, old.name, sizeof name);
            r = (struct record){ 0, 0, old.id, old.parent, old.kind, old.size, old.mtime, 0 };
        }
        if (r.size > b.size - at || r.kind < FILE || r.kind > SNAPSHOT || (half_kind == 1 && r.kind > DELETED) || !take_record(start, at, &r, name)) return BROKEN;
    }
    position = start + sectors_for(b.size);
    number = b.number;
    return GOOD;
}

/* Reads all batches of a half. repair: also what is around and after damaged ones. *damaged: there are such; *base: what is
 * lost was in the first one, so the other half may have it. */
static enum result read_half(int i, uint32_t of, bool repair, bool *damaged, bool *base) {
    generation = of;
    number = last_id = 0;
    position = half_start(i) + 1;
    in_count = 0;
    uint32_t end = half_start(i) + half_sectors;
    for (;;) {
        enum result r = read_batch(end);
        if (r == BROKEN) return BROKEN;
        if (number == 1) snapshot_end = position;
        if (r == GOOD) continue;
        /* The end is where the last batch was, or one that the power failure cut off. If there is another behind it, it is damaged. */
        uint32_t later = later_batch(position + 1, end);
        if (!later && number) return GOOD;
        if (half_kind != NOW && !later) return END;
        *damaged = true;
        if (!number) *base = true;
        if (!repair) return BAD;
        struct batch b;
        uint32_t stop = later ? later : r == BAD && batch_at(position, end, &b) ? position + 1 + sectors_for(b.size) : end;
        if (half_kind == NOW && !salvage(position + 1, (stop - position - 1) * SECTOR)) return BROKEN;
        if (!number) snapshot_end = stop;
        position = stop;
        if (!later) return last_id ? GOOD : END;
        in_count = 0;
        if (!batch_at(later, end, &b)) return BROKEN;
        number = b.number - 1;
    }
}

/* lost: with repair, counts blocks that couldn't be read. NULL: there must be none. */
static bool load_data(const struct entry *e, struct node *n, uint32_t *lost) {
    uint32_t sector = e->at / (SECTOR / 4), skip = e->at % (SECTOR / 4) * 4, size = e->r.size;
    bool blocks = e->r.kind == IN_BLOCKS || e->r.kind == SNAPSHOT;
    if (!size) return !blocks;
    char *data = kmalloc(size);
    if (!data || !in_bytes(sector, skip, data, size)) { kfree(data); return false; }
    if (!blocks) {
        n->data = data;
        n->size = n->cap = size;
        return true;
    }
    uint32_t bytes = *(uint32_t *)data;
    bool ok = size % 8 == 4 && bytes <= FS_LONGEST && size / 8 <= (bytes + BLOCK - 1) / BLOCK && (n->body = body_new())
        && body_load(n->body, (uint32_t *)data + 1, size / 8, lost);
    n->size = bytes;
    kfree(data);
    return ok;
}

static bool is_folder(const struct entry *e) { return e->r.kind == FOLDER; }

#define RECOVERED "/recovered"
static struct node *recovered(void) {
    fs_mkdir(RECOVERED);
    return fs_child(&fs_root, RECOVERED + 1);
}

/* Something that has no folder any more, or whose name is taken there. */
static bool put_aside(struct node *n, uint32_t id) {
    char name[NAME_CAP];
    struct node *to = recovered();
    ksnprintf(name, sizeof name, "%u %.200s", id, *n->name ? n->name : "no name");
    for (char *c = name; *c; c++) if (*c == '/') *c = '_';
    char *copy = kmalloc(strlen(name) + 1);
    if (!to || !copy) { kfree(copy); return false; }
    strlcpy(copy, name, strlen(name) + 1);
    kfree(n->name);
    n->name = copy;
    n->dirty = true;
    note("Its folder is lost. It is here, as: ", name);
    return fs_attach(to, n);
}

/* Builds the tree from the entries. */
static enum result build(bool repair) {
    uint32_t files = 0, linked = 0;
    for (uint32_t i = 1; i < entry_cap; i++) {
        struct entry *e = &entries[i];
        if (!e->r.kind || e->r.kind == DELETED) continue;
        struct node *n = fs_new_node(e->name, is_folder(e) || e->r.kind == SNAPSHOT);
        if (!n) return BROKEN;
        n->snapshot = n->frozen = e->r.kind == SNAPSHOT;
        n->mtime = e->r.mtime;
        n->id = i;
        e->node = n;
        files++;
    }
    /* Parents first: each round attaches what belongs to folders that are in place. */
    for (bool more = true; more;) {
        more = false;
        for (uint32_t i = 1; i < entry_cap; i++) {
            struct entry *e = &entries[i];
            if (!e->node || e->at == ~0u) continue;
            uint32_t p = e->r.parent;
            struct node *parent = !p ? &fs_root : p < entry_cap && entries[p].at == ~0u && is_folder(&entries[p]) ? entries[p].node : NULL;
            if (!parent) continue;
            struct node *n = e->node;
            uint32_t lost = 0;
            if (!is_folder(e) && !load_data(e, n, repair ? &lost : NULL)) {
                if (!repair) return BAD;
                note("It couldn't be read: ", n->name);
                kfree(n->cap ? n->data : NULL);
                body_free(n->body);
                fs_free_node(n);
                e->node = NULL;
                files--;
                more = true;
                continue;
            }
            if (lost) note("A part of it is damaged: ", n->name);
            if (!fs_attach(parent, n) && (!repair || !put_aside(n, i))) return repair ? BROKEN : BAD;
            e->at = ~0u;
            linked++;
            more = true;
        }
        if (!more && repair && linked < files) {
            /* One whose folder is gone; if there are only some that are in each other, any. */
            struct entry *top = NULL;
            for (uint32_t i = 1; i < entry_cap; i++) {
                struct entry *e = &entries[i];
                if (!e->node || e->at == ~0u) continue;
                uint32_t p = e->r.parent;
                bool waits = p < entry_cap && entries[p].node && is_folder(&entries[p]);
                if (!top || !waits) top = e;
                if (!waits) break;
            }
            struct node *to = recovered();
            if (!top || !to) return BROKEN;
            uint32_t lost = 0;
            struct node *n = top->node;
            if (!is_folder(top) && !load_data(top, n, &lost)) { n->size = 0; }
            if (!put_aside(n, top - entries)) return BROKEN;
            top->at = ~0u;
            linked++;
            more = true;
        }
    }
    return linked == files ? GOOD : BAD;
}

/* Frees what build() made but didn't attach. */
static void drop_entries(void) {
    for (uint32_t i = 1; i < entry_cap; i++) {
        struct node *n = entries[i].node;
        kfree(entries[i].name);
        if (n && entries[i].at != ~0u) { if (n->cap) kfree(n->data); body_free(n->body); fs_free_node(n); }
    }
    kfree(entries);
    entries = NULL;
    entry_cap = 0;
}

static bool path_of(uint32_t id, char *out, size_t cap) {
    uint32_t chain[64], n = 0;
    for (; id; id = entries[id].r.parent) {
        if (n == 64 || id >= entry_cap || !entries[id].name || entries[id].r.kind == DELETED) return false;
        chain[n++] = id;
    }
    size_t used = 0;
    *out = 0;
    while (n--) {
        const char *name = entries[chain[n]].name;
        if (used + strlen(name) + 2 > cap || !*name) return false;
        used += ksnprintf(out + used, cap - used, "/%s", name);
    }
    return true;
}

/* The other half holds the files as they were when the damaged one was begun. What isn't there any more was lost, or
 * deleted since: that can't be told, so it goes to /recovered/earlier. */
static void add_earlier(int other, uint32_t of) {
    bool damaged = false, base = false;
    char path[PATH_CAP], to[PATH_CAP];
    uint32_t was[] = { generation, number, position, snapshot_end, last_id }, count = 0;
    if (read_half(other, of, true, &damaged, &base) == GOOD)
        for (uint32_t i = 1; i < entry_cap; i++) {
            struct entry *e = &entries[i];
            uint32_t lost = 0;
            if ((e->r.kind != FILE && e->r.kind != IN_BLOCKS) || !path_of(i, path, sizeof path - 32) || fs_stat(path) != FS_NONE || !memcmp(path, "/tmp/", 5)
                || !memcmp(path, "/windows/", 9) || !memcmp(path, RECOVERED "/", strlen(RECOVERED) + 1)) continue;
            ksnprintf(to, sizeof to, RECOVERED "/earlier%s", path);
            size_t last = 0;
            for (size_t k = 1; to[k]; k++) if (to[k] == '/') { char c[PATH_CAP]; strlcpy(c, to, k + 1); fs_mkdir(c); last = k; }
            struct node *dir = &fs_root, *n = fs_new_node(to + last + 1, false);
            for (size_t k = 1, from = 1; dir && k <= last; k++) if (to[k] == '/') { char c[NAME_CAP]; strlcpy(c, to + from, k - from + 1); dir = fs_child(dir, c); from = k + 1; }
            if (!n) break;
            n->mtime = e->r.mtime;
            n->dirty = true;
            if (dir && load_data(e, n, &lost) && fs_attach(dir, n)) { count++; continue; }
            if (n->cap) kfree(n->data);
            body_free(n->body);
            fs_free_node(n);
        }
    drop_entries();
    generation = was[0]; number = was[1]; position = was[2]; snapshot_end = was[3]; last_id = was[4];
    if (count) note("Files from some time before are in: ", RECOVERED "/earlier");
}

static bool blank(uint32_t sector, uint32_t count) {
    if (!disk_read(sector, buffer, count)) return false;
    for (uint32_t i = 0; i < count * SECTOR; i++) if (buffer[i]) return false;
    return true;
}

static void not_used(const char *why) {
    store_state = STORE_UNUSABLE;
    blocks_total = blocks_free = blocks_waiting = 0;    /* large files stay in RAM as well */
    console_color(YELLOW);
    kprintf("The disk is left alone: %s.\nChanges to files are NOT saved.\n", why);
    console_color(GREY);
}

/* Where the size is in a label, or NULL. Disks of earlier versions have another name in front: any word will do. */
static const char *after_label(const char *label, const char *kind) {
    const char *p = label;
    while ((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z')) p++;
    return p > label && p - label < 16 && !memcmp(p, kind, strlen(kind)) ? p + strlen(kind) : NULL;
}

static uint32_t number_after(const char *s) {
    uint32_t n = 0;
    for (; *s >= '0' && *s <= '9'; s++) n = n * 10 + *s - '0';
    return n;
}

static bool read_half_header(int i, struct half *h) {
    in_count = 0;
    if (!in_bytes(half_start(i), 0, h, sizeof *h) || h->crc != crc32(0, h, sizeof *h - 4) || h->sectors != half_sectors) return false;
    for (int k = 1; k <= NOW; k++) if (h->magic == half_magic[k]) return true;
    return false;
}

static uint32_t usual_half(void) {
    uint32_t n = disk_sectors / 8;
    if (n < HALF_LEAST) n = HALF_LEAST;
    if (n > HALF_MOST) n = HALF_MOST;
    return n > (disk_sectors - FIRST) / 2 ? (disk_sectors - FIRST) / 2 : n;
}

/* The disk may have a damaged label: the first half says how large it is, too. */
static bool find_halves(void) {
    struct half h;
    in_count = 0;
    if (in_bytes(FIRST, 0, &h, sizeof h) && h.crc == crc32(0, &h, sizeof h - 4)) half_sectors = h.sectors;
    else half_sectors = usual_half();
    if (half_sectors < 1024 || half_sectors > HALF_MOST || half_sectors > (disk_sectors - FIRST) / 2) return false;
    return read_half_header(0, &h) || read_half_header(1, &h);
}

static void start_blocks(void) {
    uint32_t behind = FIRST + 2 * half_sectors;
    blocks_init(behind, disk_sectors - behind);
}

/* Returns whether the files came from the disk. */
bool store_load(void) {
    disk_init();
    if (!disk_sectors) return false;
    static char label[SECTOR + 1];
    if (!disk_read(0, label, 1)) memset(label, 1, SECTOR);
    bool fresh = false, relabel = false;
    const char *size = after_label(label, KIND);
    if (!size) size = after_label(label, OLD_KIND);
    if (!size) size = after_label(label, OLDEST_KIND);
    half_sectors = size ? number_after(size) : 0;
    if (half_sectors < 1024 || half_sectors > HALF_MOST || half_sectors > (disk_sectors - FIRST) / 2) {
        if (find_halves()) relabel = true;
        else if (size) { not_used("its label or its size is wrong"); return false; }
        else if (disk_sectors < 8192) { not_used("it is smaller than 4 MiB"); return false; }
        else if (!blank(0, 128)) { not_used("it holds something else than Plan Π files"); return false; }
        else { fresh = true; half_sectors = usual_half(); }
    }
    if (relabel) note("The first sector of the disk was damaged.", "");
    start_blocks();
    struct half h[2];
    bool valid[2];
    for (int i = 0; i < 2; i++) {
        valid[i] = !fresh && read_half_header(i, &h[i]);
        struct batch b;
        if (fresh || valid[i] || !batch_at(half_start(i) + 1, half_start(i) + half_sectors, &b) || b.number != 1) continue;
        /* It has no header, but a whole tree: the header is damaged, or was about to be written. */
        generation = b.generation;
        number = 0;
        position = half_start(i) + 1;
        half_kind = NOW;
        if (read_batch(half_start(i) + half_sectors) == GOOD) {
            h[i] = (struct half){ half_magic[NOW], b.generation, half_sectors, 0 };
            valid[i] = anew = true;
        }
        drop_entries();
    }
    /* A label and nothing else: the first save was cut short. */
    if (!fresh && !valid[0] && !valid[1] && blank(half_start(0), 1) && blank(half_start(1), 1)) fresh = true;
    bool ok = fresh, repaired = false;
    if (!valid[0] && !valid[1]) anew = false;
    for (int attempt = 0; attempt < 2 && !ok; attempt++) {
        int i = valid[0] && (!valid[1] || (int32_t)(h[0].generation - h[1].generation) > 0) ? 0 : 1;
        if (!valid[i]) break;
        valid[i] = false;
        for (half_kind = NOW; h[i].magic != half_magic[half_kind]; half_kind--) { }
        bool damaged = false, base = false;
        enum result r = read_half(i, h[i].generation, false, &damaged, &base);
        if (r == GOOD) r = build(false);
        bool repair = r == BAD;
        repaired |= repair || attempt;
        if (repair) {
            kprintf("The disk is damaged. It is being repaired ...\n");
            drop_entries();
            fs_forget();
            start_blocks();
            r = read_half(i, h[i].generation, true, &damaged, &base);
            if (r == GOOD) r = build(true);
        }
        drop_entries();
        if (r == END) { start_blocks(); note("One half of the disk couldn't be read. These are files from some time before.", ""); continue; }
        if (r != GOOD) {
            fs_forget();
            not_used("there is not enough memory for its files, or it is damaged");
            return false;
        }
        int other = !i, kind = half_kind;
        if (repair && base && valid[other] && h[other].magic == half_magic[NOW]) add_earlier(other, h[other].generation);
        half_kind = kind;
        half = i;
        ok = true;
        anew |= repair || attempt || half_kind != NOW;
    }
    if (!ok) { not_used("it is damaged"); return false; }
    if (!snapshots_mark()) note("A snapshot is damaged.", "");
    if (relabel || (!fresh && half_kind == NOW && memcmp(label, NAME KIND, strlen(NAME KIND)))) write_label();     /* from now on, this name; if not, the next time */
    /* The tree must always fit into a half. */
    fs_limit = (half_sectors - half_sectors / 16 - 64) * SECTOR;
    fs_keep_graves = true;
    store_state = STORE_ON;
    today = fresh ? clock_epoch() / 86400 : 0;
    saved = fresh || repaired ? fs_save_count - 1 : fs_save_count;
    if (repaired && !problems) kprintf("The disk was damaged, and is repaired. Nothing was lost.\n");
    if (problems) {
        store_repaired = true;
        fs_mkdir(RECOVERED);
        fs_write(RECOVERED "/report", report, reported, false);
        kprintf("The disk was damaged, and is repaired. What was lost, or found again, is in " RECOVERED "\n(only for the administrator): sudo cat " RECOVERED "/report\n");
    }
    return !fresh;
}

#ifdef HOST
void ask_snapshot(void) { snapshots_wanted++; }
#endif
