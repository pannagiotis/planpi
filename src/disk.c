/* The first IDE hard disk. If the controller can, it reads and writes memory itself (DMA); otherwise the processor
 * moves every word. Only store.c and blocks.c use it. */
#include "kernel.h"

#define DATA   0x1F0
#define COUNT  0x1F2
#define DEVICE 0x1F6
#define STATUS 0x1F7                            /* written: the command */
#define CONTROL 0x3F6
enum { ERR = 1, DRQ = 8, DF = 32, BUSY = 128 };

uint32_t disk_sectors;                          /* 0 = there is no disk */
static uint32_t block = 1;                      /* sectors moved each time the disk is ready */

/* Waits until the disk isn't busy; false after an error, or about ten seconds. */
static bool settle(uint8_t want) {
    for (int i = 0; i < 4; i++) inb(CONTROL);   /* the status needs 400 ns to be valid */
    uint32_t start = uptime_ticks();
    for (uint32_t i = 0; i < 50000000 && uptime_ticks() - start < 10 * TIMER_HZ; i++) {
        uint8_t s = inb(STATUS);
        if (s & BUSY) continue;
        return !(s & (ERR | DF)) && (s & want) == want;
    }
    return false;
}

static bool command(uint8_t code, uint32_t sector, uint32_t count) {
    if (!settle(0) && (inb(STATUS) & BUSY)) return false;
    outb(DEVICE, 0xE0 | (sector >> 24 & 15));
    if (!settle(0) && (inb(STATUS) & BUSY)) return false;
    outb(COUNT, count);                         /* 256 is 0 */
    outb(COUNT + 1, sector);
    outb(COUNT + 2, sector >> 8);
    outb(COUNT + 3, sector >> 16);
    outb(STATUS, code);
    return true;
}

/* While the disk flushes, others may want to read: then they wait for that, and its result is kept. */
static volatile bool flushing, flushed_well;
static void flush_ends(void) {
    if (!flushing) return;
    uint32_t start = uptime_ticks();
    while (inb(CONTROL) & BUSY) if (uptime_ticks() - start > 60 * TIMER_HZ) break;
    flushed_well = settle(0);
    flushing = false;
}

/* ---- the controller moves the data ---- */
static uint16_t master;                         /* its ports for that; 0: it can't */

static uint32_t pci_read(uint32_t function, uint32_t at) { outl(0xCF8, 0x80000000u | function << 8 | at); return inl(0xCFC); }

static void find_master(void) {
    for (uint32_t f = 0; f < 32 * 8; f++) {     /* on the first bus: a disk controller (class 1, 1) that can do it (0x80) */
        if (pci_read(f, 0) == ~0u || (pci_read(f, 8) >> 8 & 0xFFFF80) != 0x010180) continue;
        uint32_t ports = pci_read(f, 0x20);
        if (!(ports & 1) || !(ports & 0xFFF0)) continue;
        uint32_t on = (pci_read(f, 4) & 0xFFFF) | 5;            /* ports, and memory of its own accord */
        outl(0xCF8, 0x80000000u | f << 8 | 4);
        outl(0xCFC, on);
        master = ports & 0xFFF0;
        return;
    }
}

/* False if that didn't work; then it is done the other way, from now on. */
static bool by_itself(uint32_t sector, const void *memory, uint32_t count, bool write) {
    static struct { uint32_t at; uint16_t bytes, last; } pieces[8] __attribute__((aligned(64)));
    uint32_t at = (uint32_t)memory, left = count * 512, n = 0;
    if (!master || at % 4 || at >= HEAP_BASE || at + left > USER_BASE) return false;     /* only where addresses are those of the RAM */
    while (left) {                              /* none may cross a multiple of 64 KiB */
        uint32_t some = 0x10000 - at % 0x10000;
        if (some > left) some = left;
        pieces[n].at = at;
        pieces[n].bytes = some;                 /* 64 KiB is 0 */
        pieces[n++].last = some == left ? 0x8000 : 0;
        at += some;
        left -= some;
    }
    outb(master, 0);
    outl(master + 4, (uint32_t)pieces);
    outb(master + 2, inb(master + 2) | 6);      /* forget what was */
    asm volatile("" ::: "memory");
    if (!command(write ? 0xCA : 0xC8, sector, count)) return false;
    outb(master, write ? 1 : 9);
    uint32_t start = uptime_ticks();
    uint8_t s = 1;
    for (uint32_t i = 0; i < 50000000 && uptime_ticks() - start < 10 * TIMER_HZ; i++) if (!((s = inb(master + 2)) & 1) || s & 2) break;
    bool ok = !(s & 3) && settle(0);
    outb(master, 0);
    asm volatile("" ::: "memory");
    if (!ok) master = 0;
    return ok;
}

static bool read_sectors(uint32_t sector, void *to, uint32_t count) {
    if (!disk_sectors || count > disk_sectors || sector > disk_sectors - count) return false;
    flush_ends();
    while (count) {
        uint32_t now = count < 256 ? count : 256;
        if (by_itself(sector, to, now, false)) {
            sector += now;
            count -= now;
            to = (char *)to + now * 512;
            continue;
        }
        if (!command(block > 1 ? 0xC4 : 0x20, sector, now)) return false;
        sector += now;
        count -= now;
        while (now) {
            uint32_t n = now < block ? now : block, words = n * 128;
            if (!settle(DRQ)) return false;
            asm volatile("rep insl" : "+D"(to), "+c"(words) : "d"(DATA) : "memory");
            now -= n;
        }
    }
    return true;
}

static bool write_sectors(uint32_t sector, const void *from, uint32_t count) {
    if (!disk_sectors || count > disk_sectors || sector > disk_sectors - count) return false;
    flush_ends();
    while (count) {
        uint32_t now = count < 256 ? count : 256;
        if (by_itself(sector, from, now, true)) {
            sector += now;
            count -= now;
            from = (const char *)from + now * 512;
            continue;
        }
        if (!command(block > 1 ? 0xC5 : 0x30, sector, now)) return false;
        sector += now;
        count -= now;
        while (now) {
            uint32_t n = now < block ? now : block, words = n * 128;
            if (!settle(DRQ)) return false;
            asm volatile("rep outsl" : "+S"(from), "+c"(words) : "d"(DATA) : "memory");
            now -= n;
        }
        if (!settle(0)) return false;
    }
    return true;
}

bool disk_read(uint32_t sector, void *to, uint32_t count) {
    preempt_disable();
    bool ok = read_sectors(sector, to, count);
    preempt_enable();
    return ok;
}
bool disk_write(uint32_t sector, const void *from, uint32_t count) {
    preempt_disable();
    bool ok = write_sectors(sector, from, count);
    preempt_enable();
    return ok;
}

/* Returns when everything written is really on the disk. Other tasks run meanwhile, unless wait says no. */
bool disk_flush(bool wait) {
    preempt_disable();
    flush_ends();
    flushing = command(0xE7, 0, 0);
    bool ok = flushing;
    if (wait) flush_ends();
    preempt_enable();
    uint32_t start = uptime_ticks();
    while (flushing && inb(CONTROL) & BUSY && uptime_ticks() - start < 60 * TIMER_HZ) task_sleep(1);
    preempt_disable();
    flush_ends();
    ok = ok && flushed_well;
    preempt_enable();
    return ok;
}

void disk_init(void) {
    uint16_t info[256];
    outb(CONTROL, 2);                           /* no interrupts */
    outb(DEVICE, 0xE0);
    for (int i = 0; i < 4; i++) inb(CONTROL);
    uint8_t s = inb(STATUS);
    if (s == 0 || s == 0xFF || !command(0xEC, 0, 0) || !inb(STATUS) || !settle(DRQ)) return;
    void *to = info;
    uint32_t words = 128;
    asm volatile("rep insl" : "+D"(to), "+c"(words) : "d"(DATA) : "memory");
    disk_sectors = info[60] | (uint32_t)info[61] << 16;
    uint32_t most = info[47] & 255;
    if (most >= 16 && command(0xC6, 0, 16) && settle(0)) block = 16;
    if (info[49] & 0x100) find_master();
}
