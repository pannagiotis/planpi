/* The first IDE hard disk, by programmed I/O. Only store.c uses it. */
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

bool disk_read(uint32_t sector, void *to, uint32_t count) {
    if (!disk_sectors || count > disk_sectors || sector > disk_sectors - count) return false;
    while (count) {
        uint32_t now = count < 256 ? count : 256;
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

bool disk_write(uint32_t sector, const void *from, uint32_t count) {
    if (!disk_sectors || count > disk_sectors || sector > disk_sectors - count) return false;
    while (count) {
        uint32_t now = count < 256 ? count : 256;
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

/* Returns when everything written is really on the disk. Other tasks run meanwhile. */
bool disk_flush(void) {
    if (!command(0xE7, 0, 0)) return false;
    uint32_t start = uptime_ticks();
    while (inb(CONTROL) & BUSY) {
        if (uptime_ticks() - start > 60 * TIMER_HZ) return false;
        task_sleep(1);
    }
    return settle(0);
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
}
