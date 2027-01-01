/* What the kernel and a program in user mode agree on. A call is "int $49": its number in eax, up
 * to five values in ebx, ecx, edx, esi, edi, the result in eax (CALL_TIME: also edx). */
#pragma once
#include "../kernel.h"

enum call {
    CALL_EXIT, CALL_ABOUT, CALL_MEMORY, CALL_MEMORY_STATS, CALL_TIME, CALL_CLOCK, CALL_SLEEP, CALL_INTERRUPTED, CALL_TASK,
    CALL_ALIVE, CALL_WAIT, CALL_STATUS, CALL_RANDOM, CALL_RANDOM_READY, CALL_SYNC,
    CALL_PRINT, CALL_MOVE, CALL_STYLE, CALL_CLEAR, CALL_HAS_KEYBOARD, CALL_KEY_READY, CALL_KEY, CALL_LINE, CALL_LAYOUT,
    CALL_IN, CALL_IN_READY, CALL_OUT,
    CALL_MAY, CALL_OWNS, CALL_STAT, CALL_MTIME, CALL_CHANGES, CALL_OWNER, CALL_CHANGE_WAIT, CALL_READ, CALL_LIST, CALL_WRITE,
    CALL_WRITE_AT, CALL_REPLACE, CALL_CREATE, CALL_TAKE, CALL_MKDIR, CALL_REMOVE, CALL_REMOVE_EMPTY, CALL_RENAME, CALL_FAR_RESIZE, CALL_FAR_ABOUT, CALL_FINISH, CALL_RESIZE, CALL_SPACE,
    CALL_MAY_NET, CALL_MAY_ADDRESS, CALL_NET_OPEN, CALL_NET_CONNECT, CALL_NET_ERROR, CALL_NET_BIND, CALL_NET_LISTEN, CALL_NET_ACCEPT,
    CALL_NET_SEND, CALL_NET_SEND_TO, CALL_NET_RECEIVE, CALL_NET_SHUTDOWN, CALL_NET_CLOSE, CALL_NET_READY, CALL_NET_WAIT,
    CALL_NET_ADDRESS, CALL_NET_LOOKUP, CALL_SIZE,
    CALL_LEAVE, CALL_RAW, CALL_COLUMN, CALL_WRAP, CALL_PASTING,
    CALL_RELEASE, CALL_FAR_SERVE, CALL_FAR_WANTED, CALL_FAR_NEXT, CALL_FAR_DATA, CALL_FAR_REPLY, CALL_FAR_ERROR,
    /* those from here on are never for programs with limits */
    CALL_START, CALL_LEND, CALL_KILL, CALL_SHELL, CALL_FEED, CALL_SET_LAYOUT, CALL_REAL, CALL_PASSWORD, CALL_SNAPSHOT, CALL_MOVING, CALL_SCREEN_OPEN,
    /* and these only for the owner of the screen */
    CALL_SCREEN_CLOSE, CALL_SCREEN_SHOW, CALL_SCREEN_POINTER, CALL_SCREEN_EVENT, CALL_SCREEN_WAIT, CALL_CONSOLE_DRAW, CALL_CONSOLE_PLACE,
    CALL_CONSOLE_SIZE, CALL_CONSOLE_TEXT, CALL_SHELL_FOLDER, CALL_PASTE, CALL_TYPE, CALL_POWEROFF,
    CALL_ADMIN_NEXT, CALL_ADMIN_ANSWER, CALLS   /* the last two: only for the desktop */
};
enum { ABOUT_PATH, ABOUT_ARGS, ABOUT_FOLDER, ABOUT_IN, ABOUT_OUT, ABOUT_SPACE, ABOUT_LIMITED, ABOUT_PID, ABOUT_ADMIN, ABOUT_GRAPHICS, ABOUT_MEMORY };   /* CALL_ABOUT: texts, and numbers */

/* Those with more values than fit in registers: addresses in the program, or numbers. */
struct user_shell { uint32_t line, folder, in, feeds, out, terminal, pids; };
struct user_task { int pid, state; uint32_t cpu_ticks; char name[16]; };
struct user_console { int x, y; uint32_t top, from, to; int clip[4]; };
struct user_place { struct console_place place; bool positioned; };

/* CALL_MOVING: what to do, and what with. A program that stands still, written down: see moving.c. */
enum { MOVING_HOLD, MOVING_GO, MOVING_HEAD, MOVING_FILES, MOVING_GET, MOVING_PUT, MOVING_MAKE, MOVING_OWN };
struct moving_head {
    uint32_t build, heap_end, stack, data_end;  /* its memory: USER_DATA to data_end, USER_HEAP to heap_end, stack to USER_STACK */
    uint32_t ticks, clock, changes, connections;
    uint32_t registers[10];                     /* edi, esi, ebp, ebx, edx, ecx, eax, eip, eflags, esp */
    uint8_t fpu[512];
    char path[PATH_CAP], folder[PATH_CAP];
};
struct moving_make { uint32_t head, args, space, windows; };    /* windows: two lines for each that has another name here */

/* What a program is, at the start of its file: code for USER_BASE, then the variables for USER_DATA. */
#define USER_MAGIC 0x53556F6Bu
struct user_header {
    uint32_t magic;
    uint32_t start;                             /* where it starts */
    uint32_t interrupt;                         /* called, like an interrupt, for Ctrl-C */
    uint32_t arrived;                           /* the same, when it goes on somewhere else */
    uint32_t code, data, memory;                /* bytes: code in whole pages, variables in the file, all variables */
};
