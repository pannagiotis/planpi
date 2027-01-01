/* Preemptive round-robin kernel tasks. Slot 0 is the boot context = idle task. */
#include "kernel.h"
#include "program.h"

#define PIT_DIVISOR (1193182 / TIMER_HZ)
#define CANARY 0x5AFE57ACu

static struct task tasks[MAX_TASKS];
static uint8_t fpu[MAX_TASKS][512] __attribute__((aligned(16))); /* FXSAVE areas */
static uint8_t fpu_initial[512] __attribute__((aligned(16)));
static struct { int pid, status; } finished[64];                 /* by pid % 64 */
static struct task *current = &tasks[0];
static int next_pid = 1;
static volatile uint32_t ticks;
static volatile int preempt_off;
static uint32_t load;                           /* for each tick, how many tasks ran or wanted to */
static uint64_t started, idle_cycles, switched;         /* ticks would miss what runs just after one and is done before the next */

static uint64_t cycles(void) { uint64_t c; asm volatile("rdtsc" : "=A"(c)); return c; }

static void yield(void) { asm volatile("int %0" :: "i"(VEC_YIELD) : "memory"); }

static void timer_irq(void) {
    ticks++;
    current->cpu_ticks++;
    for (int i = 1; i < MAX_TASKS; i++) if ((tasks[i].state == READY || tasks[i].state == RUNNING) && !tasks[i].stopped && !tasks[i].frozen) load++;
}

uint32_t uptime_ticks(void) { return ticks; }
void preempt_disable(void) { preempt_off++; asm volatile("" ::: "memory"); }
void preempt_enable(void) { asm volatile("" ::: "memory"); preempt_off--; }
uint32_t task_stack_base(void) { return (uint32_t)current->stack; }
uint32_t task_stack_size(void) { return current->stack_top - (uint32_t)current->stack; }
bool task_interrupted(void) { bool i = current->interrupted; current->interrupted = false; return i; }

/* Time since boot from the tick count and the timer chip's current countdown. */
uint64_t uptime_us(void) {
    static uint64_t last;
    uint32_t f = irq_save();
    outb(0x43, 0x00);
    uint32_t left = inb(0x40);
    left |= inb(0x40) << 8;
    uint64_t now = (uint64_t)ticks * (1000000 / TIMER_HZ);
    if (left <= PIT_DIVISOR) now += (PIT_DIVISOR - left) * (1000000 / TIMER_HZ) / PIT_DIVISOR;
    if (now < last) now = last;                 /* a tick was due but not yet counted */
    last = now;
    irq_restore(f);
    return now;
}
int task_pid(void) { return current->pid; }

/* Marks a task finished. Interrupts must be disabled. */
static void finish(struct task *t, int status) {
    int pid = t->pid;
    finished[t->pid % 64].pid = t->pid;
    finished[t->pid % 64].status = status;
    t->state = DEAD;                            /* memory is freed later by task_reap */
    if (foreground == t->pid) foreground = 0;
    if (screen_owner == t->pid) screen_close();
    if (t->program) { net_program_ended(t->pid); program_ended(t->program); fs_finish_all(t->pid); }
    task_wake(tasks);
    for (int i = 1; i < MAX_TASKS; i++) {       /* those that it was holding */
        struct task *h = &tasks[i];
        if (h->holder != pid || h->state == UNUSED || h->state == DEAD) continue;
        h->holder = 0;
        h->freezing = h->frozen = false;
        if (h->made) finish(h, STATUS_KILLED);  /* the rest of it will never come */
    }
}

/* Runs with interrupts disabled, on the outgoing task's stack. */
struct frame *task_schedule(struct frame *f) {
    if (preempt_off) return f;
    if (current->stack && current->stack[0] != CANARY) panic("stack overflow in task '%s'", current->name);
    current->frame = f;
    if (current->killed && current->state != DEAD) finish(current, STATUS_KILLED);
    if (current->state == RUNNING) current->state = READY;

    struct task *next = &tasks[0];
    int cur = current - tasks;
    for (int i = MAX_TASKS; i >= 1; i--) {      /* the nearest ready slot wins */
        struct task *t = &tasks[(cur + i) % MAX_TASKS];
        if ((t->state == SLEEPING || (t->state == BLOCKED && t->timed)) && (int32_t)(ticks - t->wake_tick) >= 0) t->state = READY;
        if (t->state == READY && !t->stopped && !t->frozen && t != &tasks[0]) next = t;
    }
    if (next != current) {
        uint64_t now = cycles();
        if (current == &tasks[0]) idle_cycles += now - switched;
        switched = now;
        counters.switches++;
        asm volatile("fxsave %0" : "=m"(fpu[cur]));
        asm volatile("fxrstor %0" :: "m"(fpu[next - tasks]));
        struct program *p = next->program;
        user_space_use(p ? p->space : NULL);
        interrupts_stack(next->stack_top);
        current = next;
    }
    current->state = RUNNING;
    return current->frame;
}

bool task_should_switch(void) { return current->killed; }
void *task_program(void) { return current->program; }
void task_stop(void) { current->killed = true; }

void task_exit(int status) {
    irq_save();
    finish(current, status);
    yield();
    panic("dead task scheduled");
}

static void task_returned(void) { task_exit(0); }

int task_spawn(const char *name, void (*entry)(void *), void *program, size_t stack_size) {
    task_reap();
    uint32_t *stack = kmalloc(stack_size);
    if (!stack) return -1;
    stack[0] = CANARY;

    /* Fake an interrupt frame; above it, entry's return address and argument.
     * As after a call, the argument is 16-byte aligned: SSE code needs that. */
    uint32_t *sp = stack + stack_size / 4 - 4;
    *sp = (uint32_t)program;
    *--sp = (uint32_t)task_returned;
    struct frame *fr = (struct frame *)sp - 1;
    memset(fr, 0, sizeof *fr);
    fr->ds = fr->es = 0x10;
    fr->cs = 0x08;
    fr->eip = (uint32_t)entry;
    fr->eflags = 0x202;                         /* interrupts enabled */

    preempt_disable();                          /* it is in /proc before it runs */
    uint32_t f = irq_save();
    int pid = -1;
    for (int i = 1; i < MAX_TASKS; i++) {
        struct task *t = &tasks[i];
        if (t->state != UNUSED) continue;
        *t = (struct task){ .pid = pid = next_pid++, .state = READY, .frame = fr, .stack = stack,
                            .stack_top = (uint32_t)stack + stack_size, .started = ticks, .parent = current->pid,
                            .program = program, .user = program != NULL };
        strlcpy(t->name, name, sizeof t->name);
        memcpy(fpu[i], fpu_initial, sizeof fpu[i]);
        break;
    }
    irq_restore(f);
    if (pid < 0) kfree(stack);
    else proc_add(pid);
    preempt_enable();
    return pid;
}

void task_reap(void) {
    for (int i = 1; i < MAX_TASKS; i++) {
        uint32_t f = irq_save();
        struct task t = tasks[i];
        bool dead = t.state == DEAD && &tasks[i] != current;
        if (dead) tasks[i].state = UNUSED;
        irq_restore(f);
        if (!dead) continue;
        proc_remove(t.pid);
        kfree(t.stack);
        if (t.program) { far_ended(t.program); program_free(t.program); }
    }
}

/* Stops a program dead, whatever it is doing. That is safe because everything it
 * owns is on record, and the kernel's own structures are only changed with
 * interrupts or preemption disabled. Kernel tasks cannot be killed. */
bool task_kill(int pid) {
    uint32_t f = irq_save();
    bool ok = false;
    for (int i = 1; i < MAX_TASKS; i++) {
        struct task *t = &tasks[i];
        if (t->state == UNUSED || t->state == DEAD || t->pid != pid || !t->program) continue;
        if (t == current) t->killed = true; else finish(t, STATUS_KILLED);
        ok = true;
    }
    irq_restore(f);
    return ok;
}

/* The owner of the screen can't be stopped: nobody could start it again. */
bool task_hold(int pid, bool stop) {
    uint32_t f = irq_save();
    bool ok = false;
    for (int i = 1; i < MAX_TASKS; i++) {
        struct task *t = &tasks[i];
        if (t->state == UNUSED || t->state == DEAD || t->pid != pid || !t->program || (stop && screen_owner == pid)) continue;
        t->stopped = stop;
        ok = true;
    }
    irq_restore(f);
    return ok;
}

/* ---- standing still for moving.c ---- */
static struct task *with_program(int pid) {
    for (int i = 1; i < MAX_TASKS; i++)
        if (tasks[i].state != UNUSED && tasks[i].state != DEAD && tasks[i].pid == pid && tasks[i].program) return &tasks[i];
    return NULL;
}

/* It stops on its way back from the kernel (user_resume). If it only waits for news or for time to pass, that is at once:
 * it finds that there are none, and would wait again. Other waits must end by themselves: so it doesn't always work. */
bool task_freeze(int pid) {
    uint32_t f = irq_save(), end = ticks + 3 * TIMER_HZ;
    struct task *t = with_program(pid);
    bool ok = false;
    if (t && t != current && !t->holder && !t->stopped) {
        t->holder = current->pid;
        t->freezing = true;
        while ((t = with_program(pid)) && !(ok = t->frozen) && (int32_t)(end - ticks) > 0 && !current->interrupted) {
            if ((t->state == BLOCKED && t->channel == &activity) || (t->state == SLEEPING && t->resting)) t->state = READY;
            task_sleep(10);
        }
        if (t && !ok) { t->freezing = false; t->holder = 0; }
    }
    irq_restore(f);
    return ok;
}

void task_thaw(int pid) {
    uint32_t f = irq_save();
    struct task *t = with_program(pid);
    if (t && t->holder == current->pid) { t->holder = 0; t->freezing = t->frozen = t->made = false; }
    irq_restore(f);
}

void task_make(int pid) {
    uint32_t f = irq_save();
    struct task *t = with_program(pid);
    t->holder = current->pid;
    t->frozen = t->made = true;
    irq_restore(f);
}

bool task_freezing(void) { return current->freezing; }

/* For user_resume, with interrupts off: whether the current task must stand still now. */
bool task_freezes(void) {
    if (current->freezing) current->frozen = true;
    return current->frozen;
}

const struct user_frame *task_frozen(int pid, const uint8_t **state) {
    struct task *t = with_program(pid);
    if (!t || !t->frozen || t->made || t->holder != current->pid) return NULL;
    *state = fpu[t - tasks];
    return (const struct user_frame *)t->frame;
}

/* Whether the current task has made it, and it hasn't begun yet. */
bool task_made(int pid) {
    struct task *t = with_program(pid);
    return t && t->made && t->holder == current->pid;
}

void task_rest(uint32_t ms) {
    uint32_t f = irq_save();
    if (!current->freezing) {
        current->resting = true;
        task_sleep(ms);
        current->resting = false;
    }
    irq_restore(f);
}

void task_interrupt(int pid) {
    uint32_t f = irq_save();
    for (int i = 1; i < MAX_TASKS; i++) {
        struct task *t = &tasks[i];
        if (t->state == UNUSED || t->state == DEAD || t->pid != pid || !t->program) continue;
        t->interrupted = true;
        program_interrupt(t->program);
        if (t->state == SLEEPING || t->state == BLOCKED) t->state = READY;
    }
    irq_restore(f);
}

int task_exit_status(int pid) {
    uint32_t f = irq_save();
    int status = pid > 0 && finished[pid % 64].pid == pid ? finished[pid % 64].status : 0;
    irq_restore(f);
    return status;
}

void task_sleep(uint32_t ms) {
    uint32_t f = irq_save();
    if (current->interrupted) { irq_restore(f); return; }
    current->wake_tick = ticks + ms / (1000 / TIMER_HZ) + 1;
    current->state = SLEEPING;
    yield();
    irq_restore(f);
}

void task_wait_on(const void *channel) {
    current->channel = channel;
    current->timed = false;
    current->state = BLOCKED;
    yield();
}

void task_wait_until(const void *channel, uint32_t tick) {
    current->channel = channel;
    current->wake_tick = tick;
    current->timed = true;
    current->state = BLOCKED;
    yield();
}

void task_wake(const void *channel) {
    uint32_t f = irq_save();
    for (int i = 1; i < MAX_TASKS; i++)
        if (tasks[i].state == BLOCKED && tasks[i].channel == channel) tasks[i].state = READY;
    irq_restore(f);
}

bool task_alive(int pid) {
    uint32_t f = irq_save();
    bool alive = false;
    for (int i = 0; i < MAX_TASKS; i++)
        if (tasks[i].pid == pid && tasks[i].state != UNUSED && tasks[i].state != DEAD) alive = true;
    irq_restore(f);
    return alive;
}

bool task_awaited(int pid) {
    uint32_t f = irq_save();
    bool is = false;
    for (int i = 0; i < MAX_TASKS; i++)
        if (tasks[i].pid == pid && tasks[i].state != UNUSED && tasks[i].state != DEAD && !tasks[i].released) is = true;
    irq_restore(f);
    return is;
}

void task_release(void) {
    current->released = true;
    task_wake(tasks);
}

bool task_may_wait(void) { return !preempt_off; }

bool task_wait(int pid) {
    uint32_t f = irq_save();
    while (task_awaited(pid) && !current->interrupted) task_wait_on(tasks);
    irq_restore(f);
    return !task_awaited(pid);
}

bool task_run_foreground(int pid) {
    int owner = foreground;
    uint32_t f = irq_save();
    if (task_alive(pid)) foreground = pid;
    if (lent == pid) lent = 0;
    irq_restore(f);
    bool done = task_wait(pid);
    foreground = owner;
    return done;
}

bool task_info(int slot, struct task *out) {
    uint32_t f = irq_save();
    *out = tasks[slot];
    irq_restore(f);
    return out->state != UNUSED && out->state != DEAD;
}

void task_load(uint32_t *all, uint32_t *idle, uint32_t *waited) {
    uint32_t f = irq_save();
    *all = (cycles() - started) >> 20;
    *idle = idle_cycles >> 20;
    *waited = load;
    irq_restore(f);
}

void tasks_init(void) {
    started = switched = cycles();
    tasks[0].state = RUNNING;
    strlcpy(tasks[0].name, "idle", sizeof tasks[0].name);
    asm volatile("fxsave %0" : "=m"(fpu_initial));
    uint16_t divisor = PIT_DIVISOR;
    outb(0x43, 0x34);
    outb(0x40, divisor & 0xFF);
    outb(0x40, divisor >> 8);
    irq_install(0, timer_irq);
}
