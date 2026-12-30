/* /proc: a folder for each task, named by its number. What its files hold is put together at the
 * moment they are looked at, so it is always right and nothing has to keep it up to date:
 *
 *     status      name, state, processor time, memory, rights and so on, as "name: value"
 *     args        the program and what it was started with
 *     folder      where it was started
 *     parent      who started it; 0 if that one has ended
 *     space       the space it is in, if any
 *     limits      what it may do, if that is limited
 *     windows     its windows, a line for each
 *     terminal    the window of the terminal that it was started in, if that is a term9
 *     ctl         "kill", "interrupt" (Ctrl-C), "stop" and "start" can be written there
 *
 * And /proc/stats: what the whole machine has done since the start, for /apps/stats.py.
 *
 * Nobody can change anything else here, and only the administrator can stop the administrator's programs. A limited program sees only its own folder (limits.c). */
#include "node.h"
#include "program.h"

static const char *const files[] = { "status", "args", "folder", "parent", "space", "limits", "windows", "terminal", "ctl" };
enum { STATUS, ARGS, FOLDER, PARENT, SPACE, LIMITS, WINDOWS, TERMINAL, CTL, FILES, STATS = FILES };

struct counters counters;

static bool task_of(int pid, struct task *t) {
    for (int i = 0; i < MAX_TASKS; i++) if (task_info(i, t) && t->pid == pid) return true;
    return false;
}

void proc_add(int pid) {
    char path[PATH_CAP];
    ksnprintf(path, sizeof path, "/proc/%d", pid);
    if (!fs_live(path, pid, -1)) return;        /* no room: it runs without */
    for (int i = 0; i < FILES; i++) {
        ksnprintf(path, sizeof path, "/proc/%d/%s", pid, files[i]);
        fs_live(path, pid, i);
    }
}

void proc_remove(int pid) {
    char path[PATH_CAP];
    ksnprintf(path, sizeof path, "/proc/%d", pid);
    fs_live_remove(path);
}

void proc_init(void) {
    if (fs_stat("/proc") != FS_NONE) fs_rename("/proc", "/proc.old");      /* the user's own, from before this was here */
    fs_live("/proc", 0, -1);
    fs_live("/proc/stats", 0, STATS);
    proc_add(0);
}

static size_t stats_text(char *out, size_t cap) {
    uint32_t cycles, idle, load, t = uptime_ticks();
    struct mem_stats m = memory_stats();
    struct counters c = counters;
    task_load(&cycles, &idle, &load);
    ksnprintf(out, cap, "time: %u.%02u\ncycles: %u\nidle: %u\nload: %u.%02u\nmemory: %u\nfree: %u\nswitches: %u\ninterrupts: %u\ncalls: %u\n"
              "packets in: %u\nbytes in: %u\npackets out: %u\nbytes out: %u\n", t / TIMER_HZ, t % TIMER_HZ, cycles, idle, load / TIMER_HZ, load % TIMER_HZ,
              m.total_pages * PAGE_SIZE, m.free_pages * PAGE_SIZE, c.switches, c.interrupts, c.calls, c.packets_in, c.bytes_in, c.packets_out, c.bytes_out);
    return strlen(out);
}

/* With preemption disabled: the task can't be freed meanwhile. Returns the length. */
size_t proc_text(int pid, int file, char *out, size_t cap) {
    static const char *const states[] = { "unused", "ready", "running", "sleeping", "waiting", "ended" };
    struct task t, parent;
    *out = 0;
    if (file == STATS) return stats_text(out, cap);
    if (!task_of(pid, &t)) return 0;
    struct program *p = t.program;
    switch (file) {
    case STATUS: {
        uint32_t age = uptime_ticks() - t.started;
        uint32_t memory = p ? user_space_size(p->space) : 0;
        ksnprintf(out, cap, "name: %s\nstate: %s\ncpu: %u.%02u\nrunning: %u.%02u\nmemory: %u\nmode: %s\nrights: %s\n", t.name,
                  t.stopped ? "stopped" : states[t.state], t.cpu_ticks / TIMER_HZ, t.cpu_ticks % TIMER_HZ, age / TIMER_HZ, age % TIMER_HZ, memory, t.user ? "user" : "kernel",
                  !p ? "kernel" : p->admin ? "administrator" : p->limits ? "limited" : "usual");
        break;
    }
    case ARGS:
        if (p) {                                /* what the administrator's have been told is nobody's business */
            const char *args = rights_over(pid) ? p->args : "";
            ksnprintf(out, cap, "%s%s%s\n", *p->path ? p->path : "python", *args ? " " : "", args);
        }
        break;
    case FOLDER: if (p) ksnprintf(out, cap, "%s\n", p->cwd); break;
    case PARENT: ksnprintf(out, cap, "%d\n", task_of(t.parent, &parent) && parent.state != DEAD ? t.parent : 0); break;
    case SPACE: if (p && view_name(p->view)) ksnprintf(out, cap, "%s\n", view_name(p->view)); break;
    case LIMITS: if (p) limits_text(p->limits, out, cap); break;
    case WINDOWS: fs_windows(pid, out, cap); break;
    case TERMINAL: if (p && *p->terminal) ksnprintf(out, cap, "%s\n", p->terminal); break;
    case CTL: if (p) strlcpy(out, "kill\ninterrupt\nstop\nstart\n", cap); break;
    }
    return strlen(out);
}

/* Something was written into a file. Returns whether that was possible. */
bool proc_write(int pid, int file, const char *data, size_t size) {
    static const char *const orders[] = { "kill", "interrupt", "stop", "start" };
    if (file != CTL) return false;
    while (size && (*data == ' ' || *data == '\n')) data++, size--;
    if (!size) return true;                     /* also after "kill", when there is nothing left */
    struct task t;
    if (!task_of(pid, &t) || !t.program || !rights_over(pid)) return false;
    for (const char *end = data + size; data < end;) {
        while (data < end && (*data == ' ' || *data == '\n' || *data == '\r')) data++;
        if (data == end) break;
        const char *word = data;
        while (data < end && *data != ' ' && *data != '\n' && *data != '\r') data++;
        int order = -1;
        for (int i = 0; i < 4; i++) if (strlen(orders[i]) == (size_t)(data - word) && !memcmp(orders[i], word, data - word)) order = i;
        switch (order) {
        case 0: if (!task_kill(pid)) return false; break;
        case 1: task_interrupt(pid); break;
        case 2: if (!task_hold(pid, true)) return false; break;
        case 3: task_hold(pid, false); break;
        default: return false;
        }
    }
    return true;
}
