/* A program, as the kernel sees it. Its interpreter, in user mode, has a struct of its own like this, and each uses only some of it. */
#pragma once
#include "kernel.h"

struct heap_block { struct heap_block *next; size_t size; uint32_t pad[2]; };

#define MAX_FEEDS 8

struct program {
    /* only the kernel's */
    struct user_space *space;           /* all its memory */
    struct user_state *user;
    bool acting;                        /* during a line that the shell does for it as the administrator */
    int far_error;                      /* what went wrong when it last used a folder of far.c; 0: nothing */
    bool raw_keys;                      /* as it was before another program got the keyboard */
    uint32_t shift;                     /* its clock is so many ticks ahead: it has come from somewhere else (moving.c) */
    char *used;                         /* files in /home that it has used, see moving.c */
    size_t used_size;
    void *arrival;
    /* only the interpreter's */
    struct heap_block *blocks;          /* everything allocated for Python */
    size_t heap_used, heap_most;
    bool ready;                         /* it can take Ctrl-C */
    /* both */
    char path[PATH_CAP], cwd[PATH_CAP], *args;
    struct stream *in, *out, *err;      /* NULL: the console */
    struct stream *feeds[MAX_FEEDS];    /* what it writes for the programs that it has started; see planpi.feed() */
    char terminal[NAME_CAP + 16];       /* the window of the term9 where it was started; or empty */
    struct view *view;                  /* the space it is in; NULL: none */
    struct limits *limits;              /* NULL: it may do what /limits/everyone says; or all, if it is the administrator's */
    bool admin;                         /* it may do everything */
    char line[LINE_CAP + 1];            /* sys.stdin's current line */
    int line_pos, line_len;
};

#define USER_KERNEL_STACK (64u << 10)   /* for its system calls */

/* moving.c */
struct moving_head;
enum { MOVE_GONE = -1, MOVE_FORBIDDEN = -2, MOVE_SCREEN = -3, MOVE_BUSY = -4, MOVE_VERSION = -5, MOVE_WRONG = -6, MOVE_MEMORY = -7 };
void moving_used(struct program *p, const char *path);
size_t moving_files(int pid, const struct program *p, char *out, size_t cap);
int moving_hold(int pid);
bool moving_head(int pid, struct moving_head *h);
int moving_make(const struct moving_head *h, const char *args, struct view *view);
struct program *program_of(int pid);    /* with preemption off, or NULL */
bool limits_own(const struct limits *l);        /* it has a file in /limits */
int net_count(int pid);                 /* its connections */

/* user.c */
struct user_state *user_state_new(void);
void user_interrupt(struct program *p);
