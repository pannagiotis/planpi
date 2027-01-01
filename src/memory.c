/* Physical page allocator, paging, kernel heap. */
#include "kernel.h"
#include "user/calls.h"

#define MAX_RAM   (2048u << 20)                 /* RAM beyond this is ignored: the addresses above are for programs and the heap */
#define MAX_PAGES (MAX_RAM / PAGE_SIZE)
#define PRESENT   1u
#define WRITABLE  2u
#define USER      4u

extern char kernel_ro_end[], kernel_end[];

/* ---- physical pages: one bit each, set = in use ---- */
static uint32_t bitmap[MAX_PAGES / 32];
static uint32_t total_pages, free_pages, top_page, next_hint;

static bool page_used(uint32_t p) { return bitmap[p / 32] >> (p % 32) & 1; }

static uint32_t page_alloc(void) {              /* physical address, 0 if none */
    if (!free_pages) return 0;
    for (uint32_t i = 0; i < top_page; i++) {
        uint32_t p = (next_hint + i) % top_page;
        if (!(p % 32) && bitmap[p / 32] == ~0u && p + 32 <= top_page) { i += 31; continue; }
        if (page_used(p)) continue;
        bitmap[p / 32] |= 1u << (p % 32);
        free_pages--;
        next_hint = p + 1;
        return p * PAGE_SIZE;
    }
    return 0;
}

static void page_free(uint32_t phys) {
    uint32_t p = phys / PAGE_SIZE;
    bitmap[p / 32] &= ~(1u << (p % 32));
    free_pages++;
}

/* What the disk's blocks take in RAM (blocks.c) can be had back. */
static bool pages_free(uint32_t want) {
    while (free_pages < want && blocks_give_back()) { }
    return free_pages >= want;
}

char *pages_take(uint32_t count, bool must) {
    if (!must && free_pages < total_pages / 8 + count) return NULL;
    static uint32_t hint;
    char *found = NULL;
    uint32_t f = irq_save(), groups = top_page / count;
    for (uint32_t i = 0; i < groups && !found; i++) {
        uint32_t g = (hint + i) % groups * count, n = 0;
        while (n < count && !page_used(g + n)) n++;
        if (n < count) continue;
        for (n = 0; n < count; n++) bitmap[(g + n) / 32] |= 1u << ((g + n) % 32);
        free_pages -= count;
        hint = g / count + 1;
        found = (char *)(g * PAGE_SIZE);
    }
    irq_restore(f);
    return found;
}

void pages_give(void *at, uint32_t count) {
    uint32_t f = irq_save();
    for (uint32_t i = 0; i < count; i++) page_free((uint32_t)at + i * PAGE_SIZE);
    irq_restore(f);
}

struct mb_info { uint32_t flags, mem_lower, mem_upper, unused[8], mmap_length, mmap_addr; };
struct mb_mmap { uint32_t size; uint64_t addr, len; uint32_t type; } __attribute__((packed));

static void pages_init(const struct mb_info *mb) {
    if (!(mb->flags & (1 << 6))) panic("bootloader gave no memory map");
    memset(bitmap, 0xFF, sizeof bitmap);
    uint32_t first = ((uint32_t)kernel_end + PAGE_SIZE - 1) / PAGE_SIZE;
    for (uint32_t a = mb->mmap_addr; a < mb->mmap_addr + mb->mmap_length;) {
        const struct mb_mmap *m = (const struct mb_mmap *)a;
        a += m->size + 4;
        if (m->type != 1 || m->addr >= MAX_RAM) continue;
        uint64_t end = m->addr + m->len;
        if (end > MAX_RAM) end = MAX_RAM;
        uint32_t p = ((uint32_t)m->addr + PAGE_SIZE - 1) / PAGE_SIZE;
        if (p < first) p = first;               /* low memory and the kernel stay reserved */
        for (; p < (uint32_t)end / PAGE_SIZE; p++) {
            if (!page_used(p)) continue;
            bitmap[p / 32] &= ~(1u << (p % 32));
            total_pages++;
            if (p >= top_page) top_page = p + 1;
        }
    }
    free_pages = total_pages;
}

/* ---- paging: RAM is identity mapped, the heap lives at HEAP_BASE ---- */
static uint32_t page_dir[1024] __attribute__((aligned(4096)));

static void page_map(uint32_t virt, uint32_t phys, uint32_t flags) {
    uint32_t *pde = &page_dir[virt >> 22];
    if (!(*pde & PRESENT)) {
        uint32_t table = page_alloc();
        if (!table) panic("out of memory for page tables");
        memset((void *)table, 0, PAGE_SIZE);
        *pde = table | PRESENT | WRITABLE;
    }
    ((uint32_t *)(*pde & ~0xFFFu))[virt >> 12 & 1023] = phys | flags | PRESENT;
    asm volatile("invlpg (%0)" :: "r"(virt) : "memory");
}

static void paging_init(void) {
    /* Page 0 stays unmapped so NULL dereferences fault. */
    for (uint32_t a = PAGE_SIZE; a < top_page * PAGE_SIZE; a += PAGE_SIZE) {
        bool ro = a >= 0x100000 && a < (uint32_t)kernel_ro_end;
        page_map(a, a, ro ? 0 : WRITABLE);
    }
    asm volatile("mov %0, %%cr3" :: "r"(page_dir) : "memory");
    uint32_t cr0;
    asm volatile("mov %%cr0, %0" : "=r"(cr0));
    cr0 |= 0x80010000u;                         /* PG | WP */
    asm volatile("mov %0, %%cr0" :: "r"(cr0) : "memory");
}

bool memory_map_device(uint32_t at, size_t size) {
    uint32_t f = irq_save();
    bool ok = at >= HEAP_BASE + HEAP_MAX && (at >= USER_END || at + size <= USER_BASE) && at + size - 1 >= at && pages_free(size / (PAGE_SIZE * 1024) + 3);
    for (uint32_t a = at; ok && a - at < size; a += PAGE_SIZE) page_map(a, a, WRITABLE);
    irq_restore(f);
    return ok;
}

extern uint32_t heap_size, heap_used;
bool heap_more(void *at, uint32_t pages) {
    if (!pages_free(pages + pages / 1024 + 2)) return false; /* incl. page tables */
    for (uint32_t i = 0; i < pages; i++) page_map((uint32_t)at + i * PAGE_SIZE, page_alloc(), WRITABLE);
    return true;
}

void heap_less(void *at, uint32_t pages) {
    for (uint32_t i = 0; i < pages; i++) {
        uint32_t virt = (uint32_t)at + i * PAGE_SIZE, *entry = (uint32_t *)(page_dir[virt >> 22] & ~0xFFFu) + (virt >> 12 & 1023);
        page_free(*entry & ~0xFFFu);
        *entry = 0;
        asm volatile("invlpg (%0)" :: "r"(virt) : "memory");
    }
}

struct mem_stats memory_stats(void) {
    return (struct mem_stats){ total_pages, free_pages + blocks_spare_pages(), heap_used, heap_size };
}

/* ---- programs in user mode ---- */
#define TABLE_SPAN (PAGE_SIZE * 1024)
#define BORROWED 0x200u                         /* a bit that the CPU leaves to us: the page isn't the program's, and stays when it ends */
#define USER_TABLES ((USER_END - USER_BASE) / TABLE_SPAN)
struct user_space { uint32_t tables[USER_TABLES], heap_end, heap_most; };
size_t user_space_size(const struct user_space *s) { return s->heap_end - USER_HEAP; }
_Static_assert(USER_BASE % TABLE_SPAN == 0 && USER_END % TABLE_SPAN == 0 && USER_DATA % TABLE_SPAN == 0, "whole tables");

extern const char user_image[], user_image_end[];
static uint32_t user_code;                      /* the page table for the code: the same for all, and read-only */
static struct user_space *space_mapped;
static bool smap;

static uint32_t *entry_of(struct user_space *s, uint32_t at) {     /* NULL if there is no table */
    uint32_t table = s->tables[(at - USER_BASE) / TABLE_SPAN];
    return table ? (uint32_t *)(table & ~0xFFFu) + (at >> 12 & 1023) : NULL;
}

/* A new page, with nothing in it that belonged to somebody else; 0 if there is none. */
static uint32_t page_empty(void) {
    uint32_t f = irq_save(), page = page_alloc();
    irq_restore(f);
    if (page) memset((void *)page, 0, PAGE_SIZE); /* RAM is identity mapped */
    return page;
}

static bool user_add(struct user_space *s, uint32_t at, uint32_t pages) {
    for (; pages--; at += PAGE_SIZE) {
        uint32_t *table = &s->tables[(at - USER_BASE) / TABLE_SPAN], page;
        if (!*table) {
            if (!(page = page_empty())) return false;
            *table = page | PRESENT | WRITABLE | USER;
            if (s == space_mapped) page_dir[at >> 22] = *table;
        }
        if (!(page = page_empty())) return false;
        *entry_of(s, at) = page | PRESENT | WRITABLE | USER;
    }
    return true;                                /* what wasn't mapped before isn't in the CPU's TLB */
}

void user_space_free(struct user_space *s) {
    if (!s) return;
    uint32_t f = irq_save();
    if (s == space_mapped) panic("memory of the running program freed");
    for (uint32_t i = 1; i < USER_TABLES; i++) {
        if (!s->tables[i]) continue;
        uint32_t *table = (uint32_t *)(s->tables[i] & ~0xFFFu);
        for (int k = 0; k < 1024; k++) if (table[k] && !(table[k] & BORROWED)) page_free(table[k] & ~0xFFFu);
        page_free((uint32_t)table);
    }
    irq_restore(f);
    kfree(s);
}

struct user_space *user_space_new(size_t most) {
    const struct user_header *h = (const struct user_header *)user_image;
    if (!pages_free(h->memory / PAGE_SIZE + 16)) return NULL;
    struct user_space *s = kmalloc(sizeof *s);
    if (!s) return NULL;
    memset(s, 0, sizeof *s);
    s->tables[0] = user_code | PRESENT | USER;
    s->heap_end = USER_HEAP;
    s->heap_most = USER_HEAP + (most < USER_HEAP_END - USER_HEAP ? most : USER_HEAP_END - USER_HEAP);
    if (!user_add(s, USER_DATA, (h->memory + PAGE_SIZE - 1) / PAGE_SIZE) || !user_add(s, USER_STACK - 4 * PAGE_SIZE, 4)) {
        user_space_free(s);
        return NULL;
    }
    for (uint32_t i = 0; i < h->data; i += PAGE_SIZE)
        memcpy((void *)(*entry_of(s, USER_DATA + i) & ~0xFFFu), user_image + h->code + i, h->data - i < PAGE_SIZE ? h->data - i : PAGE_SIZE);
    return s;
}

/* The previous program's memory disappears, also while kernel tasks run. */
void user_space_use(struct user_space *s) {
    uint32_t f = irq_save();
    if (s != space_mapped) {
        for (uint32_t i = 0; i < USER_TABLES; i++) page_dir[(USER_BASE >> 22) + i] = s ? s->tables[i] : 0;
        space_mapped = s;
        asm volatile("mov %0, %%cr3" :: "r"(page_dir) : "memory");
    }
    irq_restore(f);
}

uint32_t user_space_grow(struct user_space *s, uint32_t pages) {
    uint32_t at = s->heap_end;
    if (!pages || pages > (s->heap_most - at) / PAGE_SIZE) return 0;
    if (!pages_free(pages + total_pages / 16 + 16)) return 0;      /* some is left for the others */
    s->heap_end += pages * PAGE_SIZE;           /* also if it fails half-way: those pages stay its own */
    return user_add(s, at, pages) ? at : 0;
}

/* The stack gets its pages when they are used. False: at isn't in it, or there is no memory. */
bool user_space_stack(struct user_space *s, uint32_t at) {
    if (at < USER_STACK - USER_STACK_SIZE || at >= USER_STACK) return false;
    uint32_t *e = entry_of(s, at);
    return (!e || !(*e & PRESENT)) && pages_free(total_pages / 32 + 1) && user_add(s, at & ~0xFFFu, 1);
}

/* Lets a program draw into the kernel's buffer for the screen, at USER_SCREEN. from: whole pages; NULL: no longer. */
bool user_space_screen(struct user_space *s, const void *from, size_t size) {
    bool ok = true;
    uint32_t f = irq_save();
    for (uint32_t i = (USER_SCREEN - USER_BASE) / TABLE_SPAN; i < USER_TABLES; i++)
        if (s->tables[i]) memset((void *)(s->tables[i] & ~0xFFFu), 0, PAGE_SIZE);
    if (!from) size = 0;
    for (uint32_t done = 0; ok && done < size; done += PAGE_SIZE) {
        uint32_t at = USER_SCREEN + done, there = (uint32_t)from + done, *table = &s->tables[(at - USER_BASE) / TABLE_SPAN];
        if (!*table) {
            uint32_t page = page_empty();
            if (!(ok = page)) break;
            *table = page | PRESENT | WRITABLE | USER;
            if (s == space_mapped) page_dir[at >> 22] = *table;
        }
        uint32_t phys = ((uint32_t *)(page_dir[there >> 22] & ~0xFFFu))[there >> 12 & 1023] & ~0xFFFu;
        *entry_of(s, at) = phys | PRESENT | WRITABLE | USER | BORROWED;
    }
    asm volatile("mov %0, %%cr3" :: "r"(page_dir) : "memory");
    irq_restore(f);
    return ok;
}

bool user_range(struct user_space *s, uint32_t at, size_t size, bool write) {
    if (!size) return true;
    if (at < USER_BASE || at >= USER_END || size > USER_END - at) return false;
    for (uint32_t a = at & ~0xFFFu; a < at + size; a += PAGE_SIZE) {
        uint32_t *e = entry_of(s, a), need = PRESENT | USER | (write ? WRITABLE : 0);
        if ((!e || (*e & need) != need) && !user_space_stack(s, a)) return false;
    }
    return true;
}

uint32_t user_space_lowest(struct user_space *s) {
    uint32_t at = USER_STACK - PAGE_SIZE, *e;
    while (at > USER_STACK - USER_STACK_SIZE && (e = entry_of(s, at - PAGE_SIZE)) && *e & PRESENT) at -= PAGE_SIZE;
    return at;
}

/* Another program's memory; it stands still. Its own pages only: not the code, and not the screen. data has been checked. */
bool user_space_copy(struct user_space *s, uint32_t at, char *data, size_t size, bool write) {
    if (at < USER_DATA || at >= USER_STACK || size > USER_STACK - at) return false;
    while (size) {
        uint32_t *e = entry_of(s, at), n = PAGE_SIZE - at % PAGE_SIZE;
        if (!e || !(*e & PRESENT) || *e & BORROWED) return false;
        char *page = (char *)(*e & ~0xFFFu) + at % PAGE_SIZE;   /* RAM is identity mapped */
        if (n > size) n = size;
        user_open();
        if (write) memcpy(page, data, n); else memcpy(data, page, n);
        user_shut();
        at += n;
        data += n;
        size -= n;
    }
    return true;
}

/* With SMAP, the CPU stops the kernel itself from using a program's memory by mistake. */
void user_open(void) { if (smap) asm volatile("stac" ::: "memory", "cc"); }
void user_shut(void) { if (smap) asm volatile("clac" ::: "memory", "cc"); }

static void user_init(void) {
    const struct user_header *h = (const struct user_header *)user_image;
    uint32_t size = user_image_end - user_image;
    if (h->magic != USER_MAGIC || h->code % PAGE_SIZE || h->code > TABLE_SPAN || h->data > h->memory
        || h->code + h->data > size || h->memory > USER_HEAP - USER_DATA) panic("the program for user mode is damaged");
    user_code = page_empty();
    if (!user_code) panic("not enough memory");
    for (uint32_t i = 0; i < h->code; i += PAGE_SIZE) ((uint32_t *)user_code)[i / PAGE_SIZE] = ((uint32_t)user_image + i) | PRESENT | USER;

    /* If the CPU can: never run a program's memory with the kernel's rights (SMEP), nor use it but where
     * that is meant (SMAP); and keep the addresses of the kernel's tables to itself (UMIP). */
    uint32_t a = 0, b, c = 0, d, cr4;
    asm volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    if (a < 7) return;
    a = 7; c = 0;
    asm volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    asm volatile("mov %%cr4, %0" : "=r"(cr4));
    if (b >> 7 & 1) cr4 |= 1 << 20;
    if (b >> 20 & 1) { cr4 |= 1 << 21; smap = true; }
    if (c >> 2 & 1) cr4 |= 1 << 11;
    asm volatile("mov %0, %%cr4" :: "r"(cr4));
}

void memory_init(uint32_t multiboot_info) {
    pages_init((const struct mb_info *)multiboot_info);
    paging_init();
    user_init();
}
