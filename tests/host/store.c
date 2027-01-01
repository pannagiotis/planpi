/* Tries the real fs.c and store.c on a simulated disk, which loses power at random
 * moments: writes that weren't flushed are then lost, done or half done. After each
 * restart the files must be exactly as at the last completed save, or as at the one
 * that was under way. With "damage", bytes of the disk change too; then nothing may
 * crash. Usage: store ROUNDS SEED [damage] */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>
#include "node.h"

#define SECTORS 16384
static struct shared {
    uint8_t disk[SECTORS * 512];
    uint32_t committed, trying, found, crashes, compactions, boots;
    bool have_committed;
    struct { char name[16]; uint32_t sum; bool sure; } snapshots[1000];
    uint32_t made, looked, lost, kept, had, had_all, found_all;
} *shared;

void planpi_strlcpy(char *d, const char *s, size_t cap) {
    size_t n = strlen(s);
    if (n >= cap) n = cap - 1;
    memmove(d, s, n);
    d[n] = 0;
}
static void meanwhile(void);                    /* what programs do while a save waits */
void *kmalloc(size_t n) { return malloc(n); }
void kfree(void *p) { free(p); }
void kprintf(const char *fmt, ...) { if (getenv("LOUD")) { va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap); fflush(stdout); } }
void console_color(uint8_t c) { (void)c; }
/* So little RAM that most blocks of large files aren't in it, and that small files need blocks, too. */
struct mem_stats memory_stats(void) { return (struct mem_stats){ 1200, 600, 0, 0 }; }
char *pages_take(uint32_t count, bool must) { return must || rand() % 4 ? memset(malloc(count * PAGE_SIZE), 0xAA, count * PAGE_SIZE) : NULL; }
void pages_give(void *at, uint32_t count) { free(at); }
void task_sleep(uint32_t ms) { if (rand() % 3 == 0) meanwhile(); }
void preempt_disable(void) { }
void preempt_enable(void) { }
static uint32_t ticks, today_is = 20000;
uint32_t uptime_ticks(void) { return ticks; }
uint32_t clock_epoch(void) { return today_is * 86400 + 1000; }
void task_wake(const void *c) { (void)c; }
void task_wait_on(const void *c) { (void)c; abort(); }
void task_wait_until(const void *c, uint32_t t) { (void)c; (void)t; abort(); }
bool task_interrupted(void) { return false; }
const char activity;

/* ---- the disk ---- */
uint32_t disk_sectors;
static struct { uint32_t sector; uint8_t data[512]; } *cache;
static uint32_t cached;
static long until_crash;

void disk_init(void) { disk_sectors = SECTORS; }

static void crash(void) {
    int how = rand() % 4;                       /* all lost, a part in any order, a beginning, an end */
    uint32_t some = cached ? rand() % (cached + 1) : 0;
    for (uint32_t i = 0; i < cached; i++) {
        if (how == 0 || (how == 1 && rand() % 2) || (how == 2 && i > some) || (how == 3 && i < some)) continue;
        memcpy(shared->disk + cache[i].sector * 512, cache[i].data, 512);
    }
    shared->crashes++;
    _exit(0);
}

bool disk_read(uint32_t sector, void *to, uint32_t count) {
    if (sector + count > SECTORS) return false;
    memcpy(to, shared->disk + sector * 512, count * 512);
    for (uint32_t i = 0; i < cached; i++)
        if (cache[i].sector >= sector && cache[i].sector < sector + count) memcpy((char *)to + (cache[i].sector - sector) * 512, cache[i].data, 512);
    return true;
}

bool disk_write(uint32_t sector, const void *from, uint32_t count) {
    if (sector + count > SECTORS) abort();
    for (uint32_t i = 0; i < count; i++) {
        if (until_crash-- <= 0) crash();
        cache = realloc(cache, (cached + 1) * sizeof *cache);
        cache[cached].sector = sector + i;
        memcpy(cache[cached++].data, (const char *)from + i * 512, 512);
    }
    return true;
}

bool disk_flush(bool wait) {
    if (until_crash-- <= 0) crash();
    uint32_t n = cached;
    if (!wait && rand() % 3 == 0) meanwhile();  /* what is written now may be on the disk or not, but no harm is done if it isn't */
    if (cached > n) {
        for (uint32_t i = 0; i < n; i++) memcpy(shared->disk + cache[i].sector * 512, cache[i].data, 512);
        memmove(cache, cache + n, (cached - n) * sizeof *cache);
        cached -= n;
        if (until_crash-- <= 0) crash();
        return true;
    }
    for (uint32_t i = 0; i < cached; i++) memcpy(shared->disk + cache[i].sector * 512, cache[i].data, 512);
    cached = 0;
    if (until_crash-- <= 0) crash();
    return true;
}

/* ---- one life of the computer ---- */
static bool damaged;
static bool frozen_too;                         /* only what a snapshot has */
static uint32_t state(const struct node *dir) {
    bool in_windows = !strcmp(dir->name, "windows");
    uint32_t sum = 1;
    for (const struct node *n = dir->children; n; n = n->next) {
        if (in_windows && !fs_window_lasts(n)) continue;    /* a program's: must not be there after a restart */
        if (frozen_too && dir == &fs_root && (!strcmp(n->name, "windows") || !strcmp(n->name, "tmp") || !strcmp(n->name, "snapshots"))) continue;
        if (n->snapshot) { sum = crc32(sum, n->name, strlen(n->name) + 1); continue; }
        struct body *body = n->before ? n->before->body : n->frozen ? snapshot_body((struct node *)n) : n->body;
        const char *data = n->before ? n->before->data : n->frozen ? NULL : n->data;
        size_t size = n->before ? n->before->size : n->size, skip = n->frozen ? n->skip : 0;
        sum = crc32(sum, n->name, strlen(n->name) + 1);
        sum = crc32(sum, &n->dir, 1);
        if (body && size) {
            char *all = malloc(size + 1);
            if (!body_read(body, skip, all, size) && !damaged) _exit(7);
            sum = crc32(sum, all, size);
            free(all);
        } else if (!body && size && n->frozen) _exit(9);
        else if (!n->dir) sum = crc32(sum, data, size);
        sum = crc32(sum, &size, 4);
        uint32_t below = state(n);
        sum = crc32(sum, &below, 4);
    }
    return sum;
}

static void random_path(char *out) {
    strcpy(out, rand() % 3 ? "" : "/windows");
    int depth = 1 + rand() % 4;
    for (int i = 0; i < depth; i++) sprintf(out + strlen(out), "/%c", 'a' + rand() % 5);
}

static void change_something(void) {
    char a[PATH_CAP], b[PATH_CAP];
    static char data[400000];
    random_path(a);
    random_path(b);
    size_t size = rand() % 20 ? (size_t)rand() % 2000 : (size_t)rand() % sizeof data;
    if (rand() % 4) memset(data, rand(), size);
    else for (size_t i = 0; i < size; i++) data[i] = rand();
    switch (rand() % 15) {
    case 12: case 13: fs_empty(a, rand() % 3); if (rand() % 2) fs_write_at(a, 0, data, size); break;
    case 14: if (rand() % 2) fs_finish(a); else fs_finish_all(rand() % 3); break;
    case 0: case 1: fs_mkdir(a); break;
    case 2: case 3: fs_write(a, data, size, false); break;
    case 4: fs_write(a, data, size % 100, true); break;
    case 5: fs_rename(a, b); break;
    case 6: fs_remove(a); break;
    case 7: fs_write_at(a, rand() % 3000, data, size % 500); break;
    case 9: fs_write_at(a, rand() % 500000, data, size); break;
    case 10: fs_resize(a, rand() % (rand() % 2 ? 500000 : 3000)); break;
    case 11: fs_write(a, data, size, true); break;
    case 8:                                     /* a window, of a program or not */
        fs_mkdir("/windows");
        sprintf(a, "/windows/%c", 'a' + rand() % 5);
        fs_mkdir(a);
        strcat(a, "/contents");
        const char *text = rand() % 2 ? "title: x\npid: 12\n\n" : "title: x\n\npid: 12\n";
        fs_write(a, text, strlen(text), false);
        break;
    }
}

static bool saving;
static uint32_t between[200], states;           /* what the files were like at some moment of this save */
static void meanwhile(void) {
    if (!saving) return;
    for (int i = rand() % 3; i >= 0; i--) change_something();
}
/* Called when a batch is formed: the files are saved as they are now. */
static bool made_one;
static uint32_t whole(struct node *dir) { frozen_too = true; uint32_t s = state(dir); frozen_too = false; return s; }
void batch_formed(void) {
    shared->trying = state(&fs_root);
    struct node *all = fs_child(&fs_root, "snapshots");
    for (struct node *y = all ? all->children : NULL; y; y = y->next) for (struct node *s = y->children; s; s = s->next) {
        if (s->id || !s->snapshot) continue;
        sprintf(shared->snapshots[shared->made % 1000].name, "%s/%s", y->name, s->name);
        shared->snapshots[shared->made % 1000].sum = whole(&fs_root);
        shared->snapshots[shared->made % 1000].sure = false;
        shared->made++;
    }
}
/* Each snapshot that is there must hold what the files were. */
static void check_snapshots(bool all_of_them) {
    struct node *all = fs_child(&fs_root, "snapshots");
    for (struct node *y = all ? all->children : NULL; y; y = y->next) for (struct node *s = y->children; s; s = s->next) {
        char name[32];
        if (!s->snapshot) _exit(10);
        if (!all_of_them && rand() % 4) continue;
        sprintf(name, "%s/%s", y->name, s->name);
        if (!snapshot_open(s)) _exit(11);
        struct node top = { .dir = true, .name = "", .children = s->children };
        uint32_t sum = state(&top);
        bool fine = false;
        for (int i = 0; i < 1000; i++) fine |= !strcmp(shared->snapshots[i].name, name) && shared->snapshots[i].sum == sum;
        if (!fine) { printf("snapshot %s\n", name); fflush(stdout); _exit(12); }
        shared->looked++;
    }
}

static void check_room(void) {                  /* no block is lost, or used twice */
    uint32_t named = 0;
    static bool seen[SECTORS];
    memset(seen, 0, sizeof seen);
    void mark(struct body *b) { for (uint32_t i = 0; b && i < b->count; i++) if (b->b[i].at) { if (seen[b->b[i].at]) _exit(13); seen[b->b[i].at] = true; named++; } }
    void count(struct node *d) { for (struct node *n = d->snapshot ? NULL : d->children; n; n = n->next) { count(n); mark(n->body); if (n->before) mark(n->before->body); } }
    count(&fs_root);
    named += blocks_only_kept();
    if (snapshots_removed) return;
    if (named + blocks_free + blocks_waiting != blocks_total) { printf("%u named, %u free, %u waiting, of %u\n", named, blocks_free, blocks_waiting, blocks_total); fflush(stdout); _exit(8); }
}

static uint32_t files(const struct node *d) { uint32_t c = 0; for (const struct node *n = d->snapshot ? NULL : d->children; n; n = n->next) c += (!n->dir && !n->owner && strcmp(d->name, "contents")) + files(n); return c; }
static uint32_t files_there(void) { struct node *r = fs_child(&fs_root, "recovered"), *w = fs_child(&fs_root, "windows"); return files(&fs_root) - (r ? 1 : 0) - (w ? files(w) : 0); }
static void life(unsigned seed, bool damage) {
    srand(seed);
    damaged = damage;
    until_crash = rand() % 4 ? rand() % 3000 : rand() % 30;
    store_load();
    fs_settle(&fs_root);
    shared->boots++;
    shared->found = state(&fs_root);
    if (store_state != STORE_ON) { if (!damage) _exit(3); shared->lost++; shared->had = 0; _exit(0); }
    shared->kept++;
    if (damage) { uint32_t n = files_there(); shared->had_all += shared->had; shared->found_all += n < shared->had ? n : shared->had; }
    shared->had = files_there();
    if (!damage) check_snapshots(true);
    if (rand() % 3 == 0) today_is += rand() % 40;
    if (!damage && shared->have_committed && shared->found != shared->committed && shared->found != shared->trying) _exit(4);
    if (!damage && !shared->have_committed && fs_root.children && shared->found != shared->trying) _exit(5);
    shared->committed = shared->trying = shared->found;
    if (fs_root.children) shared->have_committed = true;
    for (;;) {
        for (int i = rand() % 12; i >= 0; i--) change_something();
        shared->trying = state(&fs_root);
        ticks += rand() % 500;
        if (rand() % 6 == 0) { extern void ask_snapshot(void); ask_snapshot(); }
        if (rand() % 8 == 0) {
            struct node *all = fs_child(&fs_root, "snapshots");
            for (struct node *y = all ? all->children : NULL; y; y = y->next) if (y->children && rand() % 2) {
                char path[64]; sprintf(path, "/snapshots/%s/%s", y->name, y->children->name); fs_remove(path); break;
            }
        }
        saving = true;
        store_step();
        saving = false;
        check_room();
        if (!damage) check_snapshots(false);
        if (store_state != STORE_ON) _exit(6);
        shared->committed = shared->trying;     /* as of batch_formed; programs may have changed more since */
        shared->have_committed = true;
        shared->had = files_there();
    }
}

int main(int argc, char **argv) {
    int rounds = argc > 1 ? atoi(argv[1]) : 1000;
    unsigned seed = argc > 2 ? atoi(argv[2]) : 1;
    bool damage = argc > 3;
    shared = mmap(NULL, sizeof *shared, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    for (int i = 0; i < rounds; i++) {
        srand(seed + i);
        if (i % 40 == 0) memset(shared->disk, 0, sizeof shared->disk), shared->had = 0, shared->have_committed = false, shared->trying = shared->committed = 0;
        if (damage && i % 40)
            for (int k = rand() % 6; k >= 0; k--) {
                uint32_t at = rand() % 2 ? rand() % (64 * 512) : rand() % sizeof shared->disk;
                memset(shared->disk + at, rand(), 1 + rand() % 8);
            }
        pid_t pid = fork();
        if (!pid) life(seed + i, damage);
        int status;
        waitpid(pid, &status, 0);
        if (status) { printf("round %d (seed %u): status %d, signal %d\n", i, seed + i, WEXITSTATUS(status), WTERMSIG(status)); return 1; }
    }
    printf("%u starts, %u times the power went; %u snapshots, looked into %u; %u disks used, %u refused, %u of %u files there: all fine\n", shared->boots, shared->crashes, shared->made, shared->looked, shared->kept, shared->lost, shared->found_all, shared->had_all);
    return 0;
}
