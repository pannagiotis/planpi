/* The network card QEMU gives a PC: Intel 82540EM ("e1000"). It reads and writes the
 * packets in memory by itself; two rings of descriptors say where they are. */
#include "kernel.h"

#define RX_COUNT 64
#define TX_COUNT 64
#define BUFFER 2048
enum { CTRL_ = 0x0000, STATUS = 0x0008, ICR = 0x00C0, IMS = 0x00D0, IMC = 0x00D8, RCTL = 0x0100, TCTL = 0x0400, TIPG = 0x0410,
       RDBAL = 0x2800, RDBAH = 0x2804, RDLEN = 0x2808, RDH = 0x2810, RDT = 0x2818,
       TDBAL = 0x3800, TDBAH = 0x3804, TDLEN = 0x3808, TDH = 0x3810, TDT = 0x3818, MTA = 0x5200, RAL = 0x5400, RAH = 0x5404 };
#define DONE 1

struct rx { uint64_t at; uint16_t size, sum; uint8_t status, errors; uint16_t special; };
struct tx { uint64_t at; uint16_t size; uint8_t offset, command, status, css; uint16_t special; };
/* The kernel's own memory has the same addresses for the card as for the CPU. */
static volatile struct rx rx[RX_COUNT] __attribute__((aligned(16)));
static volatile struct tx tx[TX_COUNT] __attribute__((aligned(16)));
static uint8_t rx_data[RX_COUNT][BUFFER], tx_data[TX_COUNT][BUFFER];
static uint32_t rx_next, tx_next;
static volatile uint32_t *regs;
static void (*wake)(void);

static uint32_t get(uint32_t r) { return regs[r / 4]; }
static void set(uint32_t r, uint32_t v) { regs[r / 4] = v; }

static uint32_t pci_read(uint32_t dev, uint32_t at) { outl(0xCF8, 0x80000000u | dev << 11 | at); return inl(0xCFC); }
static void pci_write(uint32_t dev, uint32_t at, uint32_t v) { outl(0xCF8, 0x80000000u | dev << 11 | at); outl(0xCFC, v); }

static void card_irq(void) { if (get(ICR)) wake(); }        /* reading ICR clears it */

/* arrived is called from the interrupt. */
bool card_open(uint8_t mac[6], void (*arrived)(void)) {
    uint32_t dev = 0;
    while (dev < 32 && pci_read(dev, 0) != 0x100E8086) dev++;
    if (dev == 32) return false;
    uint32_t at = pci_read(dev, 0x10) & ~15u, irq = pci_read(dev, 0x3C) & 255;
    if (!at || irq > 15 || !memory_map_device(at, 128 << 10)) return false;
    pci_write(dev, 4, (pci_read(dev, 4) & 0xFFFF) | 6);     /* let it use memory */
    regs = (volatile uint32_t *)at;
    wake = arrived;

    set(IMC, ~0u);
    set(CTRL_, get(CTRL_) | 1 << 26);           /* reset */
    for (int i = 0; i < 100000 && get(CTRL_) & 1 << 26; i++) inb(0x80);
    set(IMC, ~0u);
    set(CTRL_, get(CTRL_) | 1 << 6);            /* link up */
    uint32_t lo = get(RAL), hi = get(RAH);
    for (int i = 0; i < 6; i++) mac[i] = i < 4 ? lo >> 8 * i : hi >> 8 * (i - 4);
    for (int i = 0; i < 128; i++) set(MTA + 4 * i, 0);

    for (int i = 0; i < RX_COUNT; i++) rx[i].at = (uint32_t)rx_data[i];
    set(RDBAL, (uint32_t)rx); set(RDBAH, 0); set(RDLEN, sizeof rx); set(RDH, 0); set(RDT, RX_COUNT - 1);
    set(RCTL, 1 << 1 | 1 << 15 | 1 << 26);      /* on, broadcasts too, without checksums; 2048 bytes */
    set(TDBAL, (uint32_t)tx); set(TDBAH, 0); set(TDLEN, sizeof tx); set(TDH, 0); set(TDT, 0);
    set(TIPG, 10 | 8 << 10 | 6 << 20);
    set(TCTL, 1 << 1 | 1 << 3 | 15 << 4 | 64 << 12);
    irq_install(irq, card_irq);
    set(IMS, 1 << 2 | 1 << 4 | 1 << 6 | 1 << 7); /* link, few buffers left, overrun, packet */
    get(ICR);
    return true;
}

bool card_link(void) { return regs && get(STATUS) & 2; }

/* Copies the next packet to buf (at least 2048 bytes); 0 if there is none. */
size_t card_receive(void *buf) {
    for (;;) {
        volatile struct rx *d = &rx[rx_next];
        if (!regs || !(d->status & DONE)) return 0;
        size_t size = d->size;
        bool good = d->status & 2 && !d->errors && size >= 14 && size <= BUFFER;
        if (good) memcpy(buf, rx_data[rx_next], size);
        d->status = 0;
        set(RDT, rx_next);
        rx_next = (rx_next + 1) % RX_COUNT;
        if (good) { counters.packets_in++; counters.bytes_in += size; return size; }
    }
}

/* Where to put the next packet to send; NULL if the card is behind. */
uint8_t *card_buffer(void) {
    volatile struct tx *d = &tx[tx_next];
    return regs && (!d->command || d->status & DONE) ? tx_data[tx_next] : NULL;
}

void card_send(size_t size) {
    volatile struct tx *d = &tx[tx_next];
    d->at = (uint32_t)tx_data[tx_next];
    d->size = size;
    d->status = 0;
    d->command = 1 | 2 | 8;                     /* whole packet, add its checksum, report */
    tx_next = (tx_next + 1) % TX_COUNT;
    asm volatile("" ::: "memory");
    set(TDT, tx_next);
    counters.packets_out++;
    counters.bytes_out += size;
}
