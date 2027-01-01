/* A program that goes on somewhere else: on another machine, or as a second one here.
 *
 * All that it is, is its memory, which has the same addresses everywhere, and the processor's registers. So one that is
 * between two instructions of its own can be written down, and made again wherever the same version of Plan Π runs. The kernel
 * only holds it still, gives and takes its memory, and makes a new one from that; lib/moving.py does the rest: its windows,
 * its files, and sending it. What the kernel has for it (connections, other programs that it has started, the screen) stays behind.
 *
 * Nothing in what is written down is believed: it may come from somewhere else. A made one can do what any program can
 * that is started in the same space, and it is always in one with limits.
 *
 * Whoever holds a program must let it go again. If that one ends first, it goes on by itself; one that is only being made ends. */
#include "node.h"
#include "program.h"
#include "user/calls.h"

struct user_frame { struct frame f; uint32_t esp, ss; };
void user_enter(struct user_frame *f) __attribute__((noreturn));
extern const char user_image[], user_image_end[];
#define HEADER ((const struct user_header *)user_image)
#define FLAGS 0xCD5u                            /* those that calculations set: all others are the kernel's business */

/* The addresses in one program are only right in another if both have the same library, to the last byte. */
static uint32_t build(void) {
    static uint32_t sum;
    if (!sum) sum = crc32(0, user_image, user_image_end - user_image);
    return sum;
}

/* What the program has used in /home, for files that should come along: names that end with a line's end. */
#define MOST_USED 16384
void moving_used(struct program *p, const char *path) {
    size_t n = strlen(path);
    if (memcmp(path, "/home/", 6) || !memcmp(path, "/home/settings/", 15)) return;
    for (const char *s = path; *s; s++) if (*s == '\n') return;
    preempt_disable();
    if (!p->used && (p->used = kmalloc(MOST_USED))) p->used_size = 0;
    if (p->used && p->used_size + n + 1 <= MOST_USED) {
        const char *s = p->used, *end = s + p->used_size;
        for (bool found = false; s < end || !found;) {
            if (s == end) {
                memcpy(p->used + p->used_size, path, n);
                p->used_size += n;
                p->used[p->used_size++] = '\n';
                break;
            }
            const char *start = s;
            while (*s != '\n') s++;
            found = (size_t)(s - start) == n && !memcmp(start, path, n);
            if (found) break;
            s++;
        }
    }
    preempt_enable();
}

/* The names of these files and of its windows, each followed by a line with the real one. Returns the size; more than cap: it doesn't fit. */
size_t moving_files(int pid, const struct program *p, char *out, size_t cap) {
    char path[PATH_CAP], buf[PATH_CAP];
    size_t size = 0;
    for (const char *s = p->used, *end = s + p->used_size; s && s < end; s++) {
        size_t n = 0;
        for (; *s != '\n'; s++) path[n++] = *s;
        path[n] = 0;
        const char *real = view_real(p->view, path, buf);
        if (!real || far_is(real) || fs_stat(real) < 0) continue;
        size_t more = n + strlen(real) + 2;
        if (size + more < cap) ksnprintf(out + size, cap - size, "%s\n%s\n", path, real);
        size += more;
    }
    char *windows = kmalloc(4096);
    if (windows) fs_windows(pid, windows, 4096);
    for (const char *s = windows; s && *s; s++) {
        size_t n = 0;
        for (; *s != '\n'; s++) if (n < PATH_CAP - 1) buf[n++] = *s;
        buf[n] = 0;
        const char *name = view_window_name(p->view, buf);
        size_t more = n + strlen(name) + 2;
        if (size + more < cap) ksnprintf(out + size, cap - size, "%s\n%s\n", name, buf);
        size += more;
    }
    kfree(windows);
    return size;
}

/* ---- writing down ---- */
int moving_hold(int pid) {
    if (!rights_over(pid)) return MOVE_FORBIDDEN;
    preempt_disable();
    const struct program *p = program_of(pid);
    int why = !p ? MOVE_GONE : p->admin || limits_own(p->limits) ? MOVE_FORBIDDEN : screen_owner == pid ? MOVE_SCREEN : 0;
    for (int i = 0; p && i < MAX_FEEDS; i++) if (p->feeds[i]) why = MOVE_BUSY;
    preempt_enable();
    if (why) return why;
    return task_freeze(pid) ? 0 : MOVE_BUSY;
}

bool moving_head(int pid, struct moving_head *h) {
    const uint8_t *fpu;
    preempt_disable();
    const struct user_frame *u = task_frozen(pid, &fpu);
    const struct program *p = u ? program_of(pid) : NULL;
    if (!p) { preempt_enable(); return false; }
    memset(h, 0, sizeof *h);
    h->build = build();
    h->heap_end = USER_HEAP + user_space_size(p->space);
    h->stack = user_space_lowest(p->space);
    h->data_end = USER_DATA + (HEADER->memory + PAGE_SIZE - 1) / PAGE_SIZE * PAGE_SIZE;
    const uint32_t registers[] = { u->f.edi, u->f.esi, u->f.ebp, u->f.ebx, u->f.edx, u->f.ecx, u->f.eax, u->f.eip, u->f.eflags, u->esp };
    memcpy(h->registers, registers, sizeof registers);
    memcpy(h->fpu, fpu, sizeof h->fpu);
    h->ticks = uptime_ticks() + p->shift;
    h->clock = clock_epoch();
    h->changes = fs_change_count;
    h->connections = net_count(pid);
    strlcpy(h->path, p->path, sizeof h->path);
    strlcpy(h->folder, p->cwd, sizeof h->folder);
    preempt_enable();
    return true;
}

/* ---- making one again ---- */
struct arrival { struct user_frame u; uint8_t fpu[512] __attribute__((aligned(16))); };

/* The new task begins here. On its way it makes a call, as for Ctrl-C, which tells its library that it is somewhere else. */
static void arrive(void *program) {
    struct program *p = program;
    struct arrival a = *(struct arrival *)p->arrival;
    kfree(p->arrival);
    p->arrival = NULL;
    if (a.u.esp < 4 || !user_range(p->space, a.u.esp - 4, 4, true)) task_exit(STATUS_KILLED);
    a.u.esp -= 4;
    user_open();
    *(uint32_t *)a.u.esp = a.u.f.eip;
    user_shut();
    a.u.f.eip = HEADER->arrived;
    asm volatile("fxrstor %0" :: "m"(a.fpu));   /* the kernel itself uses none of that */
    user_enter(&a.u);
}

/* view: with limits; it is the new program's, or freed. The program stands still until it is let go. */
int moving_make(const struct moving_head *h, const char *args, struct view *view) {
    char buf[PATH_CAP], path[PATH_CAP], folder[PATH_CAP];
    struct program *p = NULL;
    int why = MOVE_VERSION, pid;
    if (h->build != build()) goto fail;
    why = MOVE_WRONG;
    if (h->path[0] != '/' || h->folder[0] != '/' || !path_join("/", h->path, path) || !path_join("/", h->folder, folder)
        || h->heap_end < USER_HEAP || h->heap_end > USER_HEAP_END || h->heap_end % PAGE_SIZE
        || h->stack < USER_STACK - USER_STACK_SIZE || h->stack >= USER_STACK || h->stack % PAGE_SIZE) goto fail;
    const char *source = view_real(view, path, buf);
    if (!source || view_limits(view) < 0) { why = MOVE_FORBIDDEN; goto fail; }
    view_own(view, path, source);
    why = MOVE_MEMORY;
    p = kmalloc(sizeof *p);
    if (!p) goto fail;
    memset(p, 0, sizeof *p);
    struct arrival *a = p->arrival = kmalloc(sizeof *a);
    if (!a || !(p->args = kmalloc(strlen(args) + 1)) || !(p->user = user_state_new()) || !limits_load(source, view, &p->limits)) goto fail;
    size_t most = limits_memory(p->limits), heap = h->heap_end - USER_HEAP;
    if (heap > most || !(p->space = user_space_new(most))) goto fail;
    if (heap && !user_space_grow(p->space, heap / PAGE_SIZE)) goto fail;
    for (uint32_t at = USER_STACK - PAGE_SIZE; at >= h->stack; at -= PAGE_SIZE) if (!user_range(p->space, at, 1, true)) goto fail;
    strlcpy(p->path, path, sizeof p->path);
    strlcpy(p->args, args, strlen(args) + 1);
    strlcpy(p->cwd, view_stat(view, folder) == FS_DIR ? folder : "/", sizeof p->cwd);

    memset(a, 0, sizeof *a);
    const uint32_t *r = h->registers;
    a->u.f = (struct frame){ .ds = 0x23, .es = 0x23, .cs = 0x1B, .edi = r[0], .esi = r[1], .ebp = r[2], .ebx = r[3], .edx = r[4], .ecx = r[5], .eax = r[6],
                             .eip = r[7], .eflags = (r[8] & FLAGS) | 0x202 };
    a->u.esp = r[9];
    a->u.ss = 0x23;
    memcpy(a->fpu, h->fpu, sizeof a->fpu);
    *(uint32_t *)(a->fpu + 24) &= 0xFFBF;       /* MXCSR: other bits would be an exception, in the kernel */

    /* Its clock goes on where it was, and the time until now has passed for it, too. */
    uint32_t now = clock_epoch(), passed = now > h->clock && now - h->clock < 10u * 365 * 86400 ? now - h->clock : 0;
    p->shift = h->ticks + passed * TIMER_HZ - uptime_ticks();
    preempt_disable();                          /* all that changes from now on has a number that it hasn't seen yet */
    if (fs_change_count < h->changes && h->changes < 0x80000000u) fs_change_count = h->changes;
    p->view = view;
    const char *name = path;
    for (const char *s = path; *s; s++) if (*s == '/') name = s + 1;
    if ((pid = task_spawn(name, arrive, p, USER_KERNEL_STACK)) > 0) task_make(pid);
    preempt_enable();
    if (pid > 0) return pid;
    p->view = NULL;
fail:
    if (p) { user_space_free(p->space); kfree(p->limits); kfree(p->args); kfree(p->user); kfree(p->arrival); kfree(p); }
    kfree(view);
    return why;
}
