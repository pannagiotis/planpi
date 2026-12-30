/* kmalloc: for the kernel, and once more in each program in user mode, for its own memory. */
#include "kernel.h"

#ifdef USER_PROGRAM
#define HEAP_START USER_HEAP
#define HEAP_LIMIT (USER_HEAP_END - USER_HEAP)
#define irq_save() 0                            /* nothing else runs in there */
#define irq_restore(f) (void)(f)
#define panic(...) (kprintf(__VA_ARGS__), task_exit(STATUS_KILLED))
#else
#define HEAP_START HEAP_BASE
#define HEAP_LIMIT HEAP_MAX
#endif

/* ---- heap: first fit over an address-ordered list of adjacent blocks ---- */
#define MAGIC_FREE 0xF4EEB10Cu
#define MAGIC_USED 0xA110CA7Eu

struct block { size_t size; struct block *prev, *next; uint32_t magic; };
_Static_assert(sizeof(struct block) == 16, "headers keep 16-byte alignment");

static struct block *first_block, *last_block;
uint32_t heap_size, heap_used;

static void merge_next(struct block *b) {
    struct block *n = b->next;
    b->size += sizeof *n + n->size;
    b->next = n->next;
    if (n->next) n->next->prev = b; else last_block = b;
}

static bool heap_grow(size_t bytes) {
    uint32_t pages = (bytes + sizeof(struct block) + PAGE_SIZE - 1) / PAGE_SIZE;
    struct block *b = (struct block *)(HEAP_START + heap_size);
    if (pages * PAGE_SIZE > HEAP_LIMIT - heap_size || !heap_more(b, pages)) return false;
    heap_size += pages * PAGE_SIZE;
    *b = (struct block){ pages * PAGE_SIZE - sizeof *b, last_block, NULL, MAGIC_FREE };
    if (last_block) last_block->next = b; else first_block = b;
    last_block = b;
    if (b->prev && b->prev->magic == MAGIC_FREE) merge_next(b->prev);
    return true;
}

void *kmalloc(size_t n) {
    if (n > HEAP_LIMIT / 2) return NULL;
    n = n ? (n + 15) & ~15u : 16;
    uint32_t f = irq_save();
    struct block *b;
    do {
        for (b = first_block; b; b = b->next)
            if (b->magic == MAGIC_FREE && b->size >= n) break;
    } while (!b && heap_grow(n));
    if (b) {
        if (b->size >= n + sizeof *b + 16) {    /* split off the tail */
            struct block *rest = (struct block *)((char *)(b + 1) + n);
            *rest = (struct block){ b->size - n - sizeof *b, b, b->next, MAGIC_FREE };
            if (b->next) b->next->prev = rest; else last_block = rest;
            b->next = rest;
            b->size = n;
        }
        b->magic = MAGIC_USED;
        heap_used += b->size;
    }
    irq_restore(f);
    return b ? b + 1 : NULL;
}

#ifndef USER_PROGRAM
/* After large files, the memory at the end goes back, for programs. A little stays, so that this happens rarely. */
static void heap_shrink(void) {
    struct block *b = last_block;
    if (b->magic != MAGIC_FREE || b->size < 512 << 10) return;
    uint32_t keep = ((uint32_t)(b + 1) + (128 << 10) + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1u), end = HEAP_START + heap_size;
    heap_less((void *)keep, (end - keep) / PAGE_SIZE);
    b->size = keep - (uint32_t)(b + 1);
    heap_size = keep - HEAP_START;
}
#endif

void kfree(void *p) {
    if (!p) return;
    uint32_t f = irq_save();
    struct block *b = (struct block *)p - 1;
    if (b->magic != MAGIC_USED) panic("kfree(%p): double free or corrupted heap", p);
    b->magic = MAGIC_FREE;
    heap_used -= b->size;
    if (b->next && b->next->magic == MAGIC_FREE) merge_next(b);
    if (b->prev && b->prev->magic == MAGIC_FREE) merge_next(b->prev);
#ifndef USER_PROGRAM
    heap_shrink();
#endif
    irq_restore(f);
}
