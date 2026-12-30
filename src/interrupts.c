/* IDT, 8259 PIC, exception reporting. */
#include "kernel.h"

#define PIC1 0x20
#define PIC2 0xA0

struct idt_entry { uint16_t off_lo, sel; uint8_t zero, type; uint16_t off_hi; } __attribute__((packed));

extern const uint8_t isr_stubs[];
static struct idt_entry idt[VEC_SYSTEM + 1];

/* Where the CPU finds the kernel stack when it leaves user mode. No I/O ports are allowed there. */
static struct { uint32_t link, esp0, ss0, unused[22]; uint16_t trap, io_map; } tss = { .ss0 = 0x10, .io_map = sizeof tss };
_Static_assert(sizeof tss == 104, "as the CPU wants it");
void interrupts_stack(uint32_t top) { tss.esp0 = top; }

static void (*irq_handlers[16])(void);

static const char *const exception_names[32] = {
    "divide error", "debug", "NMI", "breakpoint", "overflow", "bound range", "invalid opcode",
    "device not available", "double fault", "coprocessor overrun", "invalid TSS",
    "segment not present", "stack fault", "general protection fault", "page fault", "reserved",
    "x87 error", "alignment check", "machine check", "SIMD error",
};

static void halt_forever(void) __attribute__((noreturn));
static void halt_forever(void) { for (;;) asm volatile("cli; hlt"); }

static void backtrace(const uint32_t *ebp) {
    kprintf("Backtrace:");
    /* Frame pointers must climb the stack; stop as soon as one doesn't. */
    for (int i = 0; i < 12 && ebp && !((uintptr_t)ebp & 3); i++) {
        if (!ebp[1]) break;
        kprintf(" %p", (void *)ebp[1]);
        const uint32_t *next = (const uint32_t *)ebp[0];
        if (next <= ebp || next > ebp + 4096) break;
        ebp = next;
    }
    kprintf("\n(resolve with: addr2line -fe build/planpi.elf <address>)\n");
}

void panic(const char *fmt, ...) {
    char msg[128];
    va_list ap;
    asm volatile("cli");
    va_start(ap, fmt);
    kvsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    screen_panic();
    console_color(RED);
    kprintf("\n*** KERNEL PANIC: %s\n", msg);
    backtrace(__builtin_frame_address(0));
    halt_forever();
}

static void exception(const struct frame *f) {
    uint32_t cr2;
    asm volatile("mov %%cr2, %0" : "=r"(cr2));
    const char *name = exception_names[f->vector];
    screen_panic();
    console_color(RED);
    kprintf("\n*** KERNEL PANIC: %s (vector %u, error %x)\n", name ? name : "reserved", f->vector, f->error);
    if (f->vector == 14)
        kprintf("%s at address %p\n", f->error & 2 ? "write" : "read", (void *)cr2);
    kprintf("eip=%08x eflags=%08x esp=%08x ebp=%08x\n", f->eip, f->eflags, (uint32_t)(f + 1), f->ebp);
    kprintf("eax=%08x ebx=%08x ecx=%08x edx=%08x esi=%08x edi=%08x\n",
            f->eax, f->ebx, f->ecx, f->edx, f->esi, f->edi);
    backtrace((const uint32_t *)f->ebp);
    halt_forever();
}

/* The PIC raises IRQ 7/15 for glitches; real ones are marked in-service. */
static bool spurious(int irq) {
    if (irq != 7 && irq != 15) return false;
    uint16_t port = irq == 7 ? PIC1 : PIC2;
    outb(port, 0x0B);
    if (inb(port) & 0x80) return false;
    if (irq == 15) outb(PIC1, 0x20);            /* the master did see a real one */
    return true;
}

static struct frame *handle(struct frame *f) {
    if (f->vector < VEC_IRQ0) {
        if ((f->cs & 3) && f->vector == 14 && user_grow(f)) return f;
        /* NMI, double fault and machine check are never the program's doing. */
        if ((f->cs & 3) && f->vector != 2 && f->vector != 8 && f->vector != 18) user_fault(f, exception_names[f->vector]);
        exception(f);
    }
    if (f->vector == VEC_YIELD) return task_schedule(f);
    if (f->vector == VEC_SYSTEM) { counters.calls++; user_call(f); return f; }

    int irq = f->vector - VEC_IRQ0;
    if (spurious(irq)) return f;
    counters.interrupts++;
    random_event(irq);
    if (irq_handlers[irq]) irq_handlers[irq]();
    if (irq >= 8) outb(PIC2, 0x20);
    outb(PIC1, 0x20);
    return irq == 0 || task_should_switch() ? task_schedule(f) : f; /* preempt on timer ticks */
}

/* Called from isr_common; returns the frame to resume. */
struct frame *isr_dispatch(struct frame *f) {
    f = handle(f);
    while ((f->cs & 3) && !user_resume(f)) f = task_schedule(f);    /* it has been stopped */
    return f;
}

void irq_install(int irq, void (*handler)(void)) {
    irq_handlers[irq] = handler;
    uint16_t port = (irq < 8 ? PIC1 : PIC2) + 1;
    outb(port, inb(port) & ~(1 << (irq & 7)));
}

void interrupts_init(void) {
    for (int i = 0; i <= VEC_SYSTEM; i++) {
        uint32_t a = (uint32_t)isr_stubs + 16 * i;
        idt[i] = (struct idt_entry){ a & 0xFFFF, 0x08, 0, i == VEC_SYSTEM ? 0xEE : 0x8E, a >> 16 };   /* only this one may be called from user mode */
    }
    struct { uint16_t limit; uint32_t base; } __attribute__((packed)) ptr = { sizeof idt - 1, (uint32_t)idt };
    asm volatile("lidt %0" :: "m"(ptr));

    extern uint64_t gdt_tss;
    uint32_t t = (uint32_t)&tss;
    gdt_tss = (uint64_t)(t >> 24) << 56 | 0x89ull << 40 | (uint64_t)(t & 0xFFFFFF) << 16 | (sizeof tss - 1);
    asm volatile("ltr %w0; lldt %w1" :: "r"(0x28), "r"(0));

    /* Move IRQs away from the CPU exception vectors, to 32..47. */
    outb(PIC1, 0x11); outb(PIC2, 0x11);
    outb(PIC1 + 1, VEC_IRQ0); outb(PIC2 + 1, VEC_IRQ0 + 8);
    outb(PIC1 + 1, 4); outb(PIC2 + 1, 2);
    outb(PIC1 + 1, 1); outb(PIC2 + 1, 1);
    outb(PIC1 + 1, 0xFB); outb(PIC2 + 1, 0xFF); /* mask all but the cascade */
}
