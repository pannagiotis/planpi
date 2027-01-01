#pragma once
/* The tree of files, as fs.c changes it and store.c saves it. */
#include "kernel.h"

/* ---- blocks.c: contents of large files, on the disk ---- */
#define BLOCK (32u << 10)
#define LARGE (64u << 10)                       /* files above this are there, if the disk has room for blocks */
struct cached;
struct block { uint32_t at : 31, fresh : 1, crc; struct cached *in; };    /* fresh: the disk's tree doesn't name it yet, so it can be written over */
struct body { uint32_t count, cap; struct block *b; };
#define BLOCK_LOST 1u                           /* as the checksum of a block without a place: it was damaged */
extern uint32_t blocks_total, blocks_free;
extern uint32_t blocks_waiting;                 /* that will be free after the next batch */
extern uint32_t blocks_ram;                     /* bytes of RAM for the lists of blocks */
extern bool blocks_failed;                      /* the disk has */
extern bool blocks_unflushed;                   /* some may not be on the disk yet, only on the way */
bool blocks_init(uint32_t first, uint32_t sectors);
void blocks_clean(uint32_t count);
uint32_t blocks_dirty(void);
void blocks_batch(void);
void blocks_committed(void);
struct body *body_new(void);
void body_free(struct body *body);
bool body_write(struct body *body, uint32_t offset, const char *data, uint32_t size);
bool body_read(struct body *body, uint32_t offset, char *to, uint32_t size);
bool body_shorten(struct body *body, uint32_t size);
bool body_load(struct body *body, const uint32_t *pairs, uint32_t count, uint32_t *lost);
bool body_view(struct body *body, const uint32_t *pairs, uint32_t count);
void body_drop(struct body *body, bool taken);
void blocks_keep(uint32_t at);
void blocks_kept(bool more);
uint32_t blocks_only_kept(void);
void body_saved(struct body *body);

/* What a file held before a program began to write it anew. The disk keeps that until the program has finished, so that
 * a power failure never leaves an empty or half written file: see fs_empty(). */
struct before {
    struct before *next;
    struct node *node;
    char *data;
    size_t size, cap;
    struct body *body;
    uint32_t mtime, since;                      /* since: in ticks */
    int pid;                                    /* who writes; 0: the kernel, for a line of the shell */
};

struct node {
    struct node *next, *children;               /* children are sorted by name */
    char *name;
    bool dir, dirty;                            /* dirty: differs from what is on the disk */
    bool ram;                                   /* never in blocks: windows, and what isn't saved */
    int8_t live;                                /* in /proc: 1 a folder, more: a file, see proc.c */
    bool snapshot;                              /* a folder that is one, held by body; its children are only there while somebody looks */
    bool frozen;                                /* that, or something in it: it never changes */
    union { char *data; struct node *root; };   /* root: the snapshot that a frozen file is in; */
    size_t size;
    union { size_t cap; uint32_t skip; };       /* cap: bytes allocated. skip: where it begins in its first block, */
    struct body *body;                          /* of a large file, instead of data */
    uint32_t mtime, changed;
    int owner;                                  /* see fs_mkdir_owned */
    int pid;                                    /* the task that it is about */
    union { uint32_t id, first; };              /* on the disk; 0 = not there yet. first: which in the snapshot's table */
    struct before *before;
};

extern struct node fs_root;
#define FS_MAX 60000                            /* files and folders */
extern uint32_t fs_change_count, fs_count;
extern uint32_t fs_save_count;                  /* counts changes that belong on the disk */
extern struct node *fs_graves;                  /* deleted, but still on the disk; linked by next */
extern bool fs_keep_graves;
extern size_t fs_limit;                         /* bytes for all files in RAM; 0 = only what RAM allows */
bool fs_window_lasts(const struct node *w);      /* a window that isn't a program's: see fs.c */
struct node *fs_new_node(const char *name, bool dir);      /* not in the tree yet; NULL without memory */
void fs_free_node(struct node *n);
bool fs_attach(struct node *parent, struct node *n); /* false if the name is taken or there is no room */
void fs_settle(struct node *dir);               /* large files into blocks, that were loaded into RAM */
/* While a file is written anew, what the disk still has of it. */
extern struct before *fs_unfinished;
void fs_finish_old(uint32_t ticks);             /* those that have been like that for longer */
struct node *fs_snapshot_node(uint32_t year, const char *name, bool make);
void fs_unlink(struct node *parent, struct node *n);
struct node *fs_child(struct node *dir, const char *name);
bool fs_same(struct node *n, const struct before *b, struct node *old);

/* ---- snapshots.c ---- */
#define SNAPSHOTS "/snapshots"
bool snapshot_open(struct node *root);          /* its files become nodes, until others are looked at */
void snapshot_close(struct node *root);
struct body *snapshot_body(struct node *n);     /* the blocks of a file in one, or NULL */
int snapshot_make(bool daily, char name[16]);   /* while a batch is put together: 1 done; 0 it is there; -1 no room */
bool snapshots_mark(void);                      /* finds out which blocks they need */
bool snapshots_thin(void);                      /* removes an old one, if the disk is nearly full */
void snapshots_idle(void);
extern bool snapshots_removed;
extern bool store_repaired;                     /* something of the disk was lost */

void fs_forget(void);                           /* empties the tree, without touching the disk */
