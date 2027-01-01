/* The contents of large files. They are on the disk, in blocks of 32 KiB; RAM holds those that were used last.
 *
 * What the disk already knows is never written over. A block that changes gets a new place, and the old one is only
 * free again after the batch that no longer names it (store.c) is on the disk. So when the power goes, all blocks of the
 * batch before are still there. Each has a checksum: a damaged one is noticed, and gives an error instead of wrong bytes.
 * Snapshots (snapshots.c) keep blocks as well: those are never free, and never written, as long as one names them.
 *
 * Everything here runs with preemption disabled, except blocks_give_back(). */
#include "node.h"

#define SECTORS (BLOCK / 512)
#define LEAST 8                                 /* blocks in RAM, however little there is */

struct cached { struct cached *newer, *older; struct body *body; uint32_t index; char *data; bool dirty; };

uint32_t blocks_total, blocks_free, blocks_waiting, blocks_ram;
bool blocks_failed, blocks_unflushed;
static uint32_t first_sector, hint;
static uint32_t *used, *gone, *leaving;         /* one bit each: in use by files; no longer, since the last batch; since the one being written */
static uint32_t *kept, *anew;                   /* named by a snapshot; the same, while it is found out again */
static uint32_t gone_count, leaving_count;
static struct cached *slots, *spare, *newest, *oldest;
static uint32_t most, in_ram, dirty_count, dirty_most;
static volatile bool busy;                      /* somebody holds a block: none may be given back */

static bool bit(const uint32_t *map, uint32_t i) { return map[i / 32] >> (i % 32) & 1; }

static void drop_slot(struct cached *c);

/* sectors: from first on, for blocks. Nothing is used yet. */
bool blocks_init(uint32_t first, uint32_t sectors) {
    uint32_t count = sectors / SECTORS, bytes = (count + 32) / 32 * 4, pages = memory_stats().total_pages;
    if (count < 16) return false;
    most = pages / 4 / (BLOCK / PAGE_SIZE);
    if (most < LEAST) most = LEAST;
    dirty_most = most / 4 < 512 ? most / 4 : 512;
    static char *room;                          /* it starts again when the disk is repaired */
    while (oldest) drop_slot(oldest);
    kfree(room);
    newest = spare = NULL;
    gone_count = leaving_count = blocks_waiting = 0;
    if (!(room = kmalloc(5 * bytes + most * sizeof *slots))) return false;
    memset(room, 0, 5 * bytes + most * sizeof *slots);
    slots = (struct cached *)room;
    used = (uint32_t *)(slots + most);
    gone = used + bytes / 4;
    leaving = gone + bytes / 4;
    kept = leaving + bytes / 4;
    anew = kept + bytes / 4;
    for (uint32_t i = 0; i < most; i++) { slots[i].older = spare; spare = &slots[i]; }
    first_sector = first;
    blocks_total = blocks_free = count;         /* they count from 1: 0 is one that only has zeros, and no place */
    hint = 1;
    return true;
}

static uint32_t sector_of(uint32_t block) { return first_sector + (block - 1) * SECTORS; }

static uint32_t take_block(void) {
    if (!blocks_free) return 0;
    for (uint32_t i = hint;; i = i >= blocks_total ? 1 : i + 1) {
        if (!(i % 32) && (used[i / 32] | kept[i / 32]) == ~0u && i + 31 <= blocks_total) { i += 31; continue; }
        if (bit(used, i) || bit(kept, i)) continue;
        used[i / 32] |= 1u << (i % 32);
        blocks_free--;
        return hint = i;
    }
}

static void leave_block(const struct block *b) {
    if (!b->at) return;
    if (b->fresh) { used[b->at / 32] &= ~(1u << (b->at % 32)); blocks_free++; return; }
    gone[b->at / 32] |= 1u << (b->at % 32);
    gone_count++;
    blocks_waiting += !bit(kept, b->at);
}

static uint32_t ones(uint32_t x) {
    x -= x >> 1 & 0x55555555u;
    x = (x & 0x33333333u) + (x >> 2 & 0x33333333u);
    return ((x + (x >> 4)) & 0x0F0F0F0Fu) * 0x01010101u >> 24;
}
static void count_again(void) {
    uint32_t taken = 0, waiting = 0;
    for (uint32_t i = 0; i <= blocks_total / 32; i++) {
        taken += ones(used[i] | kept[i]);
        waiting += ones((gone[i] | leaving[i]) & ~kept[i]);
    }
    blocks_free = blocks_total - taken;
    blocks_waiting = waiting;
}

/* ---- in RAM ---- */
static void unlink_slot(struct cached *c) {
    if (c->newer) c->newer->older = c->older; else newest = c->older;
    if (c->older) c->older->newer = c->newer; else oldest = c->newer;
}
static void put_first(struct cached *c) {
    c->newer = NULL;
    c->older = newest;
    if (newest) newest->newer = c; else oldest = c;
    newest = c;
}

static void drop_slot(struct cached *c) {
    if (c->dirty) dirty_count--;
    c->body->b[c->index].in = NULL;
    unlink_slot(c);
    pages_give(c->data, BLOCK / PAGE_SIZE);
    *c = (struct cached){ .older = spare };
    spare = c;
    in_ram--;
}

static bool write_slot(struct cached *c) {
    struct block *b = &c->body->b[c->index];
    if (blocks_failed) return false;
    b->crc = crc32(0, c->data, BLOCK);
    blocks_unflushed = true;
    if (!disk_write(sector_of(b->at), c->data, SECTORS)) { blocks_failed = true; return false; }
    c->dirty = false;
    dirty_count--;
    return true;
}

/* How many pages could be free, but for what is in here. */
uint32_t blocks_spare_pages(void) { return in_ram > dirty_count + LEAST ? (in_ram - dirty_count - LEAST) * (BLOCK / PAGE_SIZE) : 0; }

/* Memory for others: false if there is none to give. Also called from inside of kmalloc, so it must not use that. */
bool blocks_give_back(void) {
    uint32_t f = irq_save();
    struct cached *c = busy || in_ram <= LEAST ? NULL : oldest;
    while (c && c->dirty) c = c->newer;
    if (c) drop_slot(c);
    irq_restore(f);
    return c != NULL;
}

static struct cached *new_slot(void) {
    char *data = spare ? pages_take(BLOCK / PAGE_SIZE, in_ram < LEAST) : NULL;
    if (data) {
        struct cached *c = spare;
        spare = c->older;
        c->data = data;
        in_ram++;
        return c;
    }
    struct cached *c = oldest;
    if (!c || (c->dirty && !write_slot(c))) return NULL;
    c->body->b[c->index].in = NULL;
    unlink_slot(c);
    return c;
}

/* The block in RAM. load: with what is on the disk, otherwise all of it is about to be written. */
static struct cached *get(struct body *body, uint32_t index, bool load) {
    struct block *b = &body->b[index];
    struct cached *c = b->in;
    if (c) {
        if (c != newest) { unlink_slot(c); put_first(c); }
        return c;
    }
    if (!(c = new_slot())) return NULL;
    bool ok = true;
    if (load && b->at) ok = disk_read(sector_of(b->at), c->data, SECTORS) && crc32(0, c->data, BLOCK) == b->crc;
    else if (load) memset(c->data, 0, BLOCK);
    c->body = body;
    c->index = index;
    c->dirty = false;
    b->in = c;
    put_first(c);
    if (ok) return c;
    drop_slot(c);
    return NULL;
}

/* ---- contents of one file ---- */
static bool make_places(struct body *body, uint32_t count) {
    if (count <= body->cap) return true;
    uint32_t cap = count + count / 4 + 4;
    struct block *b = kmalloc(cap * sizeof *b);
    if (!b) return false;
    memset(b, 0, cap * sizeof *b);
    if (body->count) memcpy(b, body->b, body->count * sizeof *b);
    kfree(body->b);
    blocks_ram += (cap - body->cap) * sizeof *b;
    body->b = b;
    body->cap = cap;
    return true;
}

struct body *body_new(void) {
    struct body *body = kmalloc(sizeof *body);
    if (body) *body = (struct body){ 0 };
    return body;
}

static void drop_from(struct body *body, uint32_t count) {
    for (uint32_t i = count; i < body->count; i++) {
        if (body->b[i].in) drop_slot(body->b[i].in);
        leave_block(&body->b[i]);
        body->b[i] = (struct block){ 0 };
    }
    if (count < body->count) body->count = count;
}

void body_free(struct body *body) {
    if (!body) return;
    busy = true;
    drop_from(body, 0);
    busy = false;
    blocks_ram -= body->cap * sizeof *body->b;
    kfree(body->b);
    kfree(body);
}

/* data: NULL for zeros. False if there is no room, and then nothing has changed; or the disk has failed. */
bool body_write(struct body *body, uint32_t offset, const char *data, uint32_t size) {
    if (!size) return true;
    uint32_t first = offset / BLOCK, last = (offset + size - 1) / BLOCK, need = 0;
    if (!make_places(body, last + 1)) return false;
    for (uint32_t i = first; i <= last; i++) need += !body->b[i].fresh;
    if (need > blocks_free || blocks_failed) return false;
    bool ok = true;
    busy = true;
    if (last >= body->count) body->count = last + 1;
    for (uint32_t i = first; i <= last && ok; i++) {
        uint32_t skip = i == first ? offset % BLOCK : 0, n = BLOCK - skip < size ? BLOCK - skip : size;
        bool lost = n < BLOCK && !body->b[i].at && body->b[i].crc == BLOCK_LOST;      /* the rest of it isn't known */
        struct cached *c = lost ? NULL : get(body, i, n < BLOCK);
        if (!(ok = c)) break;
        struct block *b = &body->b[i];
        if (!b->fresh) {
            leave_block(b);
            b->at = take_block();
            b->fresh = true;
        }
        if (data) { memcpy(c->data + skip, data, n); data += n; }
        else memset(c->data + skip, 0, n);
        size -= n;
        if (!c->dirty) { c->dirty = true; dirty_count++; }
        if (dirty_count > dirty_most) blocks_clean(dirty_count - dirty_most);
    }
    busy = false;
    return ok;
}

bool body_read(struct body *body, uint32_t offset, char *to, uint32_t size) {
    bool ok = true;
    busy = true;
    while (size && ok) {
        uint32_t i = offset / BLOCK, skip = offset % BLOCK, n = BLOCK - skip < size ? BLOCK - skip : size;
        if (i < body->count && !body->b[i].at && body->b[i].crc == BLOCK_LOST) ok = false;
        else if (i >= body->count || (!body->b[i].at && !body->b[i].in)) memset(to, 0, n);
        else {
            struct cached *c = get(body, i, true);
            if ((ok = c)) memcpy(to, c->data + skip, n);
        }
        to += n;
        offset += n;
        size -= n;
    }
    busy = false;
    return ok;
}

/* Behind the end of a file, its last block has only zeros, so that it can become longer. */
bool body_shorten(struct body *body, uint32_t size) {
    uint32_t count = (size + BLOCK - 1) / BLOCK, rest = size % BLOCK;
    if (rest && count <= body->count && (body->b[count - 1].at || body->b[count - 1].in) && !body_write(body, size, NULL, BLOCK - rest)) return false;
    busy = true;
    drop_from(body, count);
    busy = false;
    return true;
}

/* ---- for store.c ---- */
/* Writes some blocks that have changed, the oldest first. */
void blocks_clean(uint32_t count) {
    for (struct cached *c = oldest; c && count; c = c->newer) {
        if (!c->dirty) continue;
        if (!write_slot(c)) return;
        count--;
    }
}
uint32_t blocks_dirty(void) { return dirty_count; }

/* This is what the batch that is put together now says of the file. */
void body_saved(struct body *body) { for (uint32_t i = 0; i < body->count; i++) body->b[i].fresh = false; }

void blocks_batch(void) {
    if (!gone_count) return;
    for (uint32_t i = 0; i <= blocks_total / 32; i++) { leaving[i] |= gone[i]; gone[i] = 0; }
    leaving_count += gone_count;
    gone_count = 0;
}

/* It is on the disk: what it doesn't name any more is free. */
void blocks_committed(void) {
    if (!leaving_count) return;
    for (uint32_t i = 0; i <= blocks_total / 32; i++) { used[i] &= ~leaving[i]; leaving[i] = 0; }
    leaving_count = 0;
    count_again();
}

/* At start: count places and checksums, as the disk has them. False if that can't be; with repair, such a block is only marked
 * as lost, and so is one that doesn't hold what it should: *lost counts them. */
bool body_load(struct body *body, const uint32_t *pairs, uint32_t count, uint32_t *lost) {
    if (!make_places(body, count)) return false;
    for (uint32_t i = 0; i < count; i++) {
        uint32_t at = pairs[2 * i], crc = pairs[2 * i + 1];
        bool good = at <= blocks_total && !(at && bit(used, at));
        if (!good && !lost) return false;
        if (good && at && lost) {
            static uint8_t piece[4096];
            uint32_t sum = 0;
            for (uint32_t k = 0; k < BLOCK / sizeof piece && good; k++)
                if ((good = disk_read(sector_of(at) + k * (sizeof piece / 512), piece, sizeof piece / 512))) sum = crc32(sum, piece, sizeof piece);
            good = good && sum == crc;
        }
        body->count = i + 1;
        body->b[i] = good ? (struct block){ .at = at, .crc = crc } : (struct block){ .crc = BLOCK_LOST };
        if (!good) ++*lost;
        if (!good || !at) continue;
        used[at / 32] |= 1u << (at % 32);
        if (!bit(kept, at)) blocks_free--;
    }
    return true;
}

/* ---- for snapshots.c ---- */
/* Blocks for reading only, that a snapshot names. */
bool body_view(struct body *body, const uint32_t *pairs, uint32_t count) {
    if (!make_places(body, count)) return false;
    for (uint32_t i = 0; i < count; i++) {
        uint32_t at = pairs[2 * i];
        body->b[i] = at <= blocks_total ? (struct block){ .at = at, .crc = pairs[2 * i + 1] } : (struct block){ .crc = BLOCK_LOST };
    }
    body->count = count;
    return true;
}

/* Forgets the body, but its blocks stay as they are: they belong to a snapshot. taken: until now they were in use as a file's. */
void body_drop(struct body *body, bool taken) {
    if (!body) return;
    busy = true;
    for (uint32_t i = 0; i < body->count; i++) {
        uint32_t at = body->b[i].at;
        if (body->b[i].in) drop_slot(body->b[i].in);
        if (taken && at) used[at / 32] &= ~(1u << (at % 32));
    }
    busy = false;
    blocks_ram -= body->cap * sizeof *body->b;
    kfree(body->b);
    kfree(body);
    if (taken) count_again();
}

void blocks_keep(uint32_t at) { if (at && at <= blocks_total) anew[at / 32] |= 1u << (at % 32); }

/* What was said with blocks_keep since the last time is what snapshots name; more: beside what they did before. */
void blocks_kept(bool more) {
    for (uint32_t i = 0; blocks_total && i <= blocks_total / 32; i++) { kept[i] = more ? kept[i] | anew[i] : anew[i]; anew[i] = 0; }
    if (blocks_total) count_again();
}
uint32_t blocks_only_kept(void) {
    uint32_t n = 0;
    for (uint32_t i = 0; blocks_total && i <= blocks_total / 32; i++) n += ones(kept[i] & ~(used[i] & ~gone[i] & ~leaving[i]));
    return n;
}
