/* Starts and ends programs. Each runs in user mode, in memory of its own, with its own copy of the
 * Python interpreter's variables (see user.c); the kernel itself contains no Python. */
#include "program.h"

#define USER_KERNEL_STACK (32u << 10)           /* for its system calls */

void program_free(void *which) {
    struct program *p = which;
    program_ended(p);
    kfree(p->limits);
    kfree(p->view);
    kfree(p->args);
    kfree(p->user);
    user_space_free(p->space);
    kfree(p);
}

/* Whatever reads from it, or writes to it, must hear at once that it has ended. */
void program_ended(void *which) {
    struct program *p = which;
    struct stream *in = p->in, *out = p->out, *err = p->err;
    p->in = p->out = p->err = NULL;
    stream_close(in, false);
    stream_close(out, true);
    stream_close(err, true);
    for (int i = 0; i < MAX_FEEDS; i++) {       /* those that read from it find the end */
        struct stream *feed = p->feeds[i];
        p->feeds[i] = NULL;
        stream_close(feed, true);
    }
}

void program_interrupt(void *program) { user_interrupt(program); }

int program_start(const char *path, const char *args, const char *cwd, struct stream *in, struct stream *out, struct stream *err, struct view *view, const char *terminal, volatile int *keyboard, bool admin) {
    struct program *p = kmalloc(sizeof *p);
    if (p) memset(p, 0, sizeof *p);
    if (!p || !(p->args = kmalloc(strlen(args) + 1))
        || !limits_load(view_source(view, path), view, &p->limits)      /* those of the real program, whatever its name is here */
        || !(p->space = user_space_new(limits_memory(p->limits))) || !(p->user = user_state_new())) {
        stream_close(in, false);
        stream_close(out, true);
        stream_close(err, true);
        kfree(view);
        if (!p) return -1;
        user_space_free(p->space);
        kfree(p->limits);
        kfree(p->args);
        kfree(p);
        return -1;
    }
    p->admin = admin && !p->limits;
    p->in = in;
    p->out = out;
    p->err = err;
    p->view = view;
    strlcpy(p->terminal, terminal, sizeof p->terminal);
    strlcpy(p->path, path, sizeof p->path);
    strlcpy(p->args, args, strlen(args) + 1);
    strlcpy(p->cwd, cwd, sizeof p->cwd);
    const char *name = *path ? path : "python";
    for (const char *s = path; *s; s++) if (*s == '/') name = s + 1;
    preempt_disable();                          /* else it could ask for the keyboard before it has it */
    int pid = task_spawn(name, user_main, p, USER_KERNEL_STACK);
    if (keyboard && pid > 0) *keyboard = pid;
    preempt_enable();
    if (pid < 0) program_free(p);
    return pid;
}

/* ---- for programs that start others. Those with limits may not, which user.c has seen to. ---- */
static int space_for(const struct program *p, const char *path, const char *name, struct view **out) {
    char buf[PATH_CAP];
    const char *source = view_real(p->view, path, buf);
    *out = NULL;
    if (!name) {                                /* the same as here */
        if (!p->view) return 0;
        if (!(*out = view_copy(p->view))) return START_MEMORY;
    } else {
        if (p->view) return START_FORBIDDEN;    /* one doesn't get out of a space */
        int line = view_load(name, out);
        if (line == VIEW_NONE) return START_NO_SPACE;
        if (line == VIEW_MEMORY) return START_MEMORY;
        if (line) return START_MISTAKE - line;
    }
    view_own(*out, path, source);
    return 0;
}

int program_launch(const char *path, const char *args, const char *folder, const char *space, int how) {
    struct program *p = task_program();
    struct view *view;
    bool here = how & LAUNCH_HERE, admin = p->admin && !(how & LAUNCH_ORDINARY);
    char buf[PATH_CAP];
    const char *source = view_real(p->view, path, buf);
    if (!p->admin && source && !rights_allow(source, READ, NULL, true)) return START_FORBIDDEN;        /* it could read itself */
    if (how & LAUNCH_ADMIN && !admin) {
        if (p->view || space) return START_FORBIDDEN;           /* the names of files would mean something else */
        size_t size = strlen(path) + strlen(args) + 2;
        char *text = kmalloc(size);
        if (!text) return START_MEMORY;
        ksnprintf(text, size, "%s %s", path, args);
        int answer = admin_ask(text, true);
        if (answer) return answer;
        admin = true;
    }
    int problem = space_for(p, path, space, &view);
    if (problem) return problem;
    if (view && view_stat(view, folder) != FS_DIR) folder = "/";
    bool mine = here && foreground == task_pid();
    if (mine) { p->raw_keys = raw_keys; raw_keys = false; }
    stream_share(p->in, false);
    stream_share(p->out, true);
    stream_share(p->err, true);
    int pid = program_start(path, args, folder, p->in, p->out, p->err, view, here ? p->terminal : "", mine ? &lent : NULL, admin);
    if (pid < 0 && mine) raw_keys = p->raw_keys;
    return pid < 0 ? START_MEMORY : pid;
}

bool program_lend(int pid) {
    struct program *p = task_program();
    if (foreground != task_pid()) return task_wait(pid);
    if (!task_run_foreground(pid)) return false;
    raw_keys = p->raw_keys;
    return true;
}

int program_shell(const char *line, char folder[PATH_CAP], const char *in, bool feeds, const char *out, const char *terminal, int pids[MAX_STAGES]) {
    struct program *p = task_program();
    struct stream *feed = NULL;
    int number = 0;
    if (p->view) return START_FORBIDDEN;        /* its files have other names */
    if (feeds) {
        while (number < MAX_FEEDS && p->feeds[number]) number++;
        if (number == MAX_FEEDS || !(feed = p->feeds[number] = stream_pipe(true))) return START_MEMORY;
    }
    if (shell_run(line, folder, in, feed, out, terminal, pids)) return number;
    if (feed) { p->feeds[number] = NULL; stream_close(feed, true); }
    return START_MEMORY;
}

int program_feed(int number, const char *data, size_t size) {
    struct program *p = task_program();
    if (number < 0 || number >= MAX_FEEDS || !p->feeds[number]) return -1;
    if (data) return stream_write(p->feeds[number], data, size) == STREAM_OK;
    struct stream *s = p->feeds[number];
    p->feeds[number] = NULL;
    stream_close(s, true);
    return 0;
}
