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
 * the other half; its header is written last, and makes it the one in use. */
#include "node.h"

#define SECTOR 512
#define NAME "planpi"
#define KIND " disk 1\n"                       /* the label: a name, this, and the size of a half in sectors */
#define FIRST 8                                 /* sector where the first half starts */
#define HALF_MAGIC  0x464C4148u
#define BATCH_MAGIC 0x48435442u
#define MAX_ID 65535

struct half { uint32_t magic, generation, sectors, crc; };
struct batch { uint32_t magic, generation, number, size, data_crc, crc; };
struct record { uint32_t id, parent, kind, size, mtime; char name[NAME_CAP]; };
enum { FILE = 1, FOLDER, DELETED };

enum store_state store_state = STORE_NONE;
static uint32_t half_sectors, generation, number, position, snapshot_end, last_id;
static int half = -1;                           /* in use; -1: none yet */
static volatile uint32_t saved;                 /* fs_save_count when last saved */
static const char request, done;                /* channels */
static volatile bool wanted;
static uint8_t buffer[64 * 1024] __attribute__((aligned(16)));

uint32_t crc32(uint32_t crc, const void *data, size_t size) {
    static uint32_t table[256];
    if (!table[1]) for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++) c = c & 1 ? c >> 1 ^ 0xEDB88320u : c >> 1;
        table[i] = c;
    }
    crc = ~crc;
    for (const uint8_t *p = data; size--; p++) crc = table[(crc ^ *p) & 255] ^ crc >> 8;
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
        out.crc = crc32(out.crc, from, n);
        out.fill += n;
        out.size += n;
        from += n;
        size -= n;
        if (out.fill == sizeof buffer) out_sectors();
    }
}

static void out_node(const struct node *n, uint32_t parent, int kind) {
    struct record r = { n->id, parent, kind, kind == FILE ? n->size : 0, n->mtime, "" };
    strlcpy(r.name, n->name, sizeof r.name);
    out_bytes(&r, sizeof r);
    out_bytes(n->data, r.size);
    out_bytes("\0\0\0", padded(r.size) - r.size);
}

static const struct node *windows;              /* /windows, while a batch is put together */

static bool left_out(const struct node *dir, const struct node *c) {
    return c->owner || (dir == windows && !fs_window_lasts(c));
}

/* What is left out may have been on the disk before, for instance if it was moved there. */
static uint32_t count_there(const struct node *n) {
    uint32_t count = n->id != 0;
    for (const struct node *c = n->children; c; c = c->next) count += count_there(c);
    return count;
}

static void take_off(struct node *n, bool all) {
    if (n->id && !all) out_node(n, 0, DELETED);
    n->id = 0;
    n->dirty = true;
    for (struct node *c = n->children; c; c = c->next) take_off(c, all);
}

static uint32_t cost(const struct node *dir, bool all) {
    uint32_t sum = 0;
    for (const struct node *c = dir->children; c; c = c->next) {
        if (left_out(dir, c)) { if (!all) sum += count_there(c) * sizeof(struct record); continue; }
        if (all || c->dirty) sum += sizeof(struct record) + padded(c->size);
        sum += cost(c, all);
    }
    return sum;
}

static void out_tree(struct node *dir, bool all) {
    for (struct node *c = dir->children; c; c = c->next) {
        if (left_out(dir, c)) { take_off(c, all); continue; }
        if (all || !c->id) c->id = ++last_id;
        if (all || c->dirty) out_node(c, dir->id, c->dir ? FOLDER : FILE);
        c->dirty = false;
        out_tree(c, all);
    }
}

static uint32_t count_new(const struct node *dir) {
    uint32_t n = 0;
    for (const struct node *c = dir->children; c; c = c->next) if (!left_out(dir, c)) n += !c->id + count_new(c);
    return n;
}

static void bury(void) {
    while (fs_graves) {
        struct node *n = fs_graves;
        fs_graves = n->next;
        kfree(n);
    }
}

static bool write_label(void) {
    memset(buffer, 0, SECTOR);
    ksnprintf((char *)buffer, SECTOR, NAME KIND "%u", half_sectors);
    return disk_write(0, buffer, 1) && disk_flush();
}

/* Writes what has changed as one batch. Nothing else runs while it is put together,
 * so it holds the files as they were at one moment. */
static bool save(void) {
    if (half < 0 && !write_label()) return false;
    preempt_disable();
    uint32_t count = fs_save_count, graves = 0;
    for (windows = fs_root.children; windows && strcmp(windows->name, "windows"); windows = windows->next) { }
    for (struct node *n = fs_graves; n; n = n->next) graves++;
    uint32_t bytes = cost(&fs_root, false) + graves * sizeof(struct record);
    if (!bytes && half >= 0) {                  /* changed and changed back */
        preempt_enable();
        saved = count;
        return true;
    }
    uint32_t id_limit = 4096 + 4 * fs_count < MAX_ID ? 4096 + 4 * fs_count : MAX_ID;
    uint32_t end = half < 0 ? 0 : half_start(half) + half_sectors;
    bool all = half < 0 || 1 + sectors_for(bytes) > end - position || last_id + count_new(&fs_root) > id_limit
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
    out_sectors();
    struct batch b = { BATCH_MAGIC, generation, ++number, out.size, out.crc, 0 };
    b.crc = crc32(0, &b, sizeof b - 4);
    memset(buffer, 0, SECTOR);
    memcpy(buffer, &b, sizeof b);
    bool ok = out.ok && disk_write(position, buffer, 1);
    preempt_enable();
    if (!ok || !disk_flush()) return false;

    position = out.sector;
    if (all) {
        struct half h = { HALF_MAGIC, generation, half_sectors, 0 };
        h.crc = crc32(0, &h, sizeof h - 4);
        memset(buffer, 0, SECTOR);
        memcpy(buffer, &h, sizeof h);
        if (!disk_write(half_start(into), buffer, 1) || !disk_flush()) return false;
        half = into;
        snapshot_end = position;
    }
    saved = count;
    return true;
}

/* One round of the disk task. */
void store_step(void) {
    if (store_state != STORE_ON || saved == fs_save_count) return;
    if (save()) return;
    store_state = STORE_FAILED;
    preempt_disable();
    fs_keep_graves = false;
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

bool store_saved(void) { return store_state == STORE_ON && saved == fs_save_count; }

/* Waits until all changes made so far are on the disk; false if that isn't possible. */
bool store_sync(void) {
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

/* ---- reading, at start ---- */
struct entry { struct record r; uint32_t at; struct node *node; };  /* at: ~0 = in the tree */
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

enum result { GOOD, END, BROKEN };              /* END: no valid batch here */

/* Reads the batch at position into the entries. */
static enum result read_batch(uint32_t end) {
    struct batch b;
    if (position + 1 >= end || !in_bytes(position, 0, &b, sizeof b)) return END;
    if (b.magic != BATCH_MAGIC || b.generation != generation || b.number != number + 1
        || b.crc != crc32(0, &b, sizeof b - 4) || b.size > (end - position - 1) * SECTOR) return END;
    uint32_t start = position + 1, crc = 0;
    static char piece[4096];
    for (uint32_t at = 0; at < b.size;) {
        uint32_t n = b.size - at < sizeof piece ? b.size - at : sizeof piece;
        if (!in_bytes(start, at, piece, n)) return END;
        crc = crc32(crc, piece, n);
        at += n;
    }
    if (crc != b.data_crc) return END;
    for (uint32_t at = 0; at < b.size;) {
        struct record r;
        if (b.size - at < sizeof r || !in_bytes(start, at, &r, sizeof r)) return BROKEN;
        at += sizeof r;
        struct entry *e = entry(r.id);
        if (!e || r.size > b.size - at || (r.kind != FILE && r.kind != FOLDER && r.kind != DELETED)) return BROKEN;
        r.name[NAME_CAP - 1] = 0;
        /* Where the data is, in units of 4 bytes: enough for 16 GiB. */
        *e = (struct entry){ r, start * (SECTOR / 4) + at / 4, NULL };
        if (r.id > last_id) last_id = r.id;
        at += padded(r.size);
    }
    position = start + sectors_for(b.size);
    number = b.number;
    return GOOD;
}

/* Builds the tree from the entries. */
static bool build(void) {
    uint32_t files = 0, linked = 0;
    for (uint32_t i = 1; i < entry_cap; i++) {
        struct entry *e = &entries[i];
        if (e->r.kind != FILE && e->r.kind != FOLDER) continue;
        struct node *n = kmalloc(sizeof *n);
        if (!n) return false;
        *n = (struct node){ .dir = e->r.kind == FOLDER, .mtime = e->r.mtime, .id = i };
        strlcpy(n->name, e->r.name, sizeof n->name);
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
            struct node *parent = !p ? &fs_root : p < entry_cap && entries[p].at == ~0u ? entries[p].node : NULL;
            if (!parent) continue;
            struct node *n = e->node;
            if (e->r.size) {
                n->data = kmalloc(e->r.size);
                if (!n->data || !in_bytes(e->at / (SECTOR / 4), e->at % (SECTOR / 4) * 4, n->data, e->r.size)) return false;
                n->size = n->cap = e->r.size;
            }
            if (!fs_attach(parent, n)) return false;
            e->at = ~0u;
            linked++;
            more = true;
        }
    }
    return linked == files;
}

/* Frees what build() made but didn't attach. */
static void drop_entries(void) {
    for (uint32_t i = 1; i < entry_cap; i++) {
        struct node *n = entries[i].node;
        if (n && entries[i].at != ~0u) { kfree(n->data); kfree(n); }
    }
    kfree(entries);
    entries = NULL;
    entry_cap = 0;
}

static bool blank(uint32_t sector, uint32_t count) {
    if (!disk_read(sector, buffer, count)) return false;
    for (uint32_t i = 0; i < count * SECTOR; i++) if (buffer[i]) return false;
    return true;
}

static void not_used(const char *why) {
    store_state = STORE_UNUSABLE;
    console_color(YELLOW);
    kprintf("The disk is left alone: %s.\nChanges to files are NOT saved.\n", why);
    console_color(GREY);
}

/* Where the size is in a label, or NULL. Disks of earlier versions have another name in front: any word will do. */
static const char *after_label(const char *label) {
    const char *p = label;
    while ((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z')) p++;
    return p > label && p - label < 16 && !memcmp(p, KIND, strlen(KIND)) ? p + strlen(KIND) : NULL;
}

/* Returns whether the files came from the disk. */
bool store_load(void) {
    disk_init();
    if (!disk_sectors) return false;
    static char label[SECTOR + 1];
    if (!disk_read(0, label, 1)) { not_used("it cannot be read"); return false; }
    half_sectors = (disk_sectors - FIRST) / 2;
    if (half_sectors > 64 * 2048) half_sectors = 64 * 2048;      /* 64 MiB */
    bool fresh = false;
    const char *size = after_label(label);
    if (!size) {
        if (disk_sectors < 8192) { not_used("it is smaller than 4 MiB"); return false; }
        if (!blank(0, 128)) { not_used("it holds something else than Plan Π files"); return false; }
        fresh = true;
    } else {
        half_sectors = 0;
        for (const char *p = size; *p >= '0' && *p <= '9'; p++) half_sectors = half_sectors * 10 + *p - '0';
        if (half_sectors < 1024 || half_sectors > 64 * 2048 || half_sectors > (disk_sectors - FIRST) / 2) {
            not_used("its label or its size is wrong");
            return false;
        }
    }

    struct half h[2];
    bool valid[2];
    for (int i = 0; i < 2; i++) {
        in_count = 0;
        valid[i] = !fresh && in_bytes(half_start(i), 0, &h[i], sizeof h[i]) && h[i].magic == HALF_MAGIC
            && h[i].sectors == half_sectors && h[i].crc == crc32(0, &h[i], sizeof h[i] - 4);
    }
    /* A label and nothing else: the first save was cut short. */
    if (!fresh && !valid[0] && !valid[1] && blank(half_start(0), 1) && blank(half_start(1), 1)) fresh = true;
    bool ok = fresh;
    in_count = 0;
    for (int attempt = 0; attempt < 2 && !ok; attempt++) {
        int i = valid[0] && (!valid[1] || (int32_t)(h[0].generation - h[1].generation) > 0) ? 0 : 1;
        if (!valid[i]) break;
        valid[i] = false;
        generation = h[i].generation;
        number = last_id = 0;
        position = half_start(i) + 1;
        uint32_t end = half_start(i) + half_sectors;
        enum result r = read_batch(end);
        snapshot_end = position;
        if (r == END) continue;                 /* damaged: the other half may be older but whole */
        while (r == GOOD) r = read_batch(end);
        if (r == BROKEN || !build()) {
            drop_entries();
            fs_forget();
            not_used("there is not enough memory for its files, or it is damaged");
            return false;
        }
        drop_entries();
        half = i;
        ok = true;
        if (attempt) kprintf("The disk was damaged. These are files from some time before that.\n");
    }
    if (!ok) { not_used("it is damaged"); return false; }
    if (!fresh && memcmp(label, NAME KIND, strlen(NAME KIND))) write_label();     /* from now on, this name; if not, the next time */
    /* The tree must always fit into a half. */
    fs_limit = (half_sectors - 64) * SECTOR;
    fs_keep_graves = true;
    store_state = STORE_ON;
    saved = fresh ? fs_save_count - 1 : fs_save_count;
    return !fresh;
}
