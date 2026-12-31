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
void kprintf(const char *fmt, ...) { if (getenv("LOUD")) { va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap); } }
void console_color(uint8_t c) { (void)c; }
/* So little RAM that most blocks of large files aren't in it, and that small files need blocks, too. */
struct mem_stats memory_stats(void) { return (struct mem_stats){ 1200, 600, 0, 0 }; }
char *pages_take(uint32_t count, bool must) { return must || rand() % 4 ? memset(malloc(count * PAGE_SIZE), 0xAA, count * PAGE_SIZE) : NULL; }
void pages_give(void *at, uint32_t count) { free(at); }
void task_sleep(uint32_t ms) { if (rand() % 3 == 0) meanwhile(); }
void preempt_disable(void) { }
void preempt_enable(void) { }
uint32_t uptime_ticks(void) { return 0; }
uint32_t clock_epoch(void) { return 1000; }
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
static uint32_t state(const struct node *dir) {
    bool in_windows = !strcmp(dir->name, "windows");
    uint32_t sum = 1;
    for (const struct node *n = dir->children; n; n = n->next) {
        if (in_windows && !fs_window_lasts(n)) continue;    /* a program's: must not be there after a restart */
        sum = crc32(sum, n->name, strlen(n->name) + 1);
        sum = crc32(sum, &n->dir, 1);
        if (n->body) {
            char *all = malloc(n->size + 1);
            if (!body_read(n->body, 0, all, n->size) && !damaged) _exit(7);
            sum = crc32(sum, all, n->size);
            free(all);
        } else sum = crc32(sum, n->data, n->size);
        sum = crc32(sum, &n->size, 4);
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
    switch (rand() % 12) {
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
void batch_formed(void) { shared->trying = state(&fs_root); }

static void check_room(void) {                  /* no block is lost, or used twice */
    uint32_t named = 0;
    void count(struct node *d) { for (struct node *n = d->children; n; n = n->next) { count(n); if (n->body) for (uint32_t i = 0; i < n->body->count; i++) named += n->body->b[i].at != 0; } }
    count(&fs_root);
    if (named + blocks_free + blocks_waiting != blocks_total) { printf("%u named, %u free, %u waiting, of %u\n", named, blocks_free, blocks_waiting, blocks_total); fflush(stdout); _exit(8); }
}

static void life(unsigned seed, bool damage) {
    srand(seed);
    damaged = damage;
    until_crash = rand() % 4 ? rand() % 3000 : rand() % 30;
    store_load();
    fs_settle(&fs_root);
    shared->boots++;
    shared->found = state(&fs_root);
    if (store_state != STORE_ON) { if (!damage) _exit(3); _exit(0); }
    if (!damage && shared->have_committed && shared->found != shared->committed && shared->found != shared->trying) _exit(4);
    if (!damage && !shared->have_committed && fs_root.children && shared->found != shared->trying) _exit(5);
    shared->committed = shared->trying = shared->found;
    if (fs_root.children) shared->have_committed = true;
    for (;;) {
        for (int i = rand() % 12; i >= 0; i--) change_something();
        shared->trying = state(&fs_root);
        saving = true;
        store_step();
        saving = false;
        check_room();
        if (store_state != STORE_ON) _exit(6);
        shared->committed = shared->trying;     /* as of batch_formed; programs may have changed more since */
        shared->have_committed = true;
    }
}

int main(int argc, char **argv) {
    int rounds = argc > 1 ? atoi(argv[1]) : 1000;
    unsigned seed = argc > 2 ? atoi(argv[2]) : 1;
    bool damage = argc > 3;
    shared = mmap(NULL, sizeof *shared, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    for (int i = 0; i < rounds; i++) {
        srand(seed + i);
        if (i % 40 == 0) memset(shared->disk, 0, sizeof shared->disk), shared->have_committed = false, shared->trying = shared->committed = 0;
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
    printf("%u starts, %u times the power went: all fine\n", shared->boots, shared->crashes);
    return 0;
}
