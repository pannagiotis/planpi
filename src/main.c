#include "kernel.h"

static void status_task(void *arg) {
    (void)arg;
    char line[81];
    for (;;) {
        struct mem_stats m = memory_stats();
        uint32_t s = uptime_ticks() / TIMER_HZ;
        ksnprintf(line, sizeof line, " Plan Π " PLANPI_VERSION "   up %02u:%02u:%02u   %u of %u KiB free   %s",
                  s / 3600, s / 60 % 60, s % 60, m.free_pages * 4, m.total_pages * 4,
                  store_state == STORE_NONE ? "no disk" : store_state != STORE_ON ? "FILES NOT SAVED"
                  : store_saved() ? "files saved" : "saving");
        console_status(line);
        for (int i = 0; i < 5; i++) {
            keyboard_update();
            task_sleep(200);
        }
    }
}

/* The words after the kernel's name, from QEMU's -append. */
bool admin_from_outside, console_from_outside;
static void read_options(const uint32_t *info) {
    if (!(info[0] & 4)) return;
    for (const char *p = (const char *)info[4]; *p;) {
        const char *word = p;
        while (*p && *p != ' ') p++;
        if (p - word == 5 && !memcmp(word, "admin", 5)) admin_from_outside = true;
        if (p - word == 7 && !memcmp(word, "console", 7)) console_from_outside = true;
        while (*p == ' ') p++;
    }
}

void kmain(uint32_t magic, uint32_t multiboot_info) {
    console_init();
    interrupts_init();
    if (magic != 0x2BADB002) panic("not started by a Multiboot bootloader");
    read_options((const uint32_t *)multiboot_info);
    memory_init(multiboot_info);
    tasks_init();
    random_init();
    input_init();
    fs_init();

    console_color(CYAN);
    kprintf("Plan Π " PLANPI_VERSION "\n");
    console_color(GREY);
    kprintf("%u KiB RAM free, timer at %u Hz. Type 'help' for commands.\n\n",
            memory_stats().free_pages * 4, TIMER_HZ);
    if (store_state == STORE_NONE) kprintf("There is no disk: files are gone after a restart.\n\n");

    if (task_spawn("disk", store_task, NULL, 16384) < 0 || task_spawn("net", net_task, NULL, 32768) < 0 || task_spawn("status", status_task, NULL, 16384) < 0 || task_spawn("shell", shell_main, NULL, 16384) < 0)
        panic("cannot start initial tasks");

    /* This context is now the idle task. */
    asm volatile("sti");
    for (;;) {
        task_reap();
        asm volatile("hlt");
    }
}
