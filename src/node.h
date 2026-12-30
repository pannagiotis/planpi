#pragma once
/* The tree of files, as fs.c changes it and store.c saves it. */
#include "kernel.h"

struct node {
    struct node *next, *children;               /* children are sorted by name */
    char name[NAME_CAP];
    bool dir, dirty;                            /* dirty: differs from what is on the disk */
    char *data;
    size_t size, cap;                           /* cap: bytes allocated */
    uint32_t mtime, changed;
    int owner;                                  /* see fs_mkdir_owned */
    int8_t live;                                /* in /proc: 1 a folder, more: a file, see proc.c */
    int pid;                                    /* the task that it is about */
    uint32_t id;                                /* on the disk; 0 = not there yet */
};

extern struct node fs_root;
#define FS_MAX 60000                            /* files and folders */
extern uint32_t fs_change_count, fs_count;
extern uint32_t fs_save_count;                  /* counts changes that belong on the disk */
extern struct node *fs_graves;                  /* deleted, but still on the disk; linked by next */
extern bool fs_keep_graves;
extern size_t fs_limit;                         /* bytes for all files; 0 = only what RAM allows */
bool fs_window_lasts(const struct node *w);      /* a window that isn't a program's: see fs.c */
bool fs_attach(struct node *parent, struct node *n); /* false if the name is taken or there is no room */
void fs_forget(void);                           /* empties the tree, without touching the disk */
