/* Tries the real spaces.c with random files in /home/spaces and random names, under the memory
 * checkers, and checks that what is hidden or only for reading stays so. Usage: spaces ROUNDS SEED */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "node.h"

void planpi_strlcpy(char *d, const char *s, size_t cap) {
    size_t n = strlen(s);
    if (n >= cap) n = cap - 1;
    memmove(d, s, n);
    d[n] = 0;
}
void *kmalloc(size_t n) { return malloc(n); }
void kfree(void *p) { free(p); }
void kprintf(const char *fmt, ...) { }
struct mem_stats memory_stats(void) { return (struct mem_stats){ 16384, 8192, 0, 0 }; }
void preempt_disable(void) { }
void preempt_enable(void) { }
uint32_t uptime_ticks(void) { return 0; }
uint32_t clock_epoch(void) { return 1000; }
void task_wake(const void *c) { }
void task_wait_on(const void *c) { }
void task_wait_until(const void *c, uint32_t t) { }
bool task_interrupted(void) { return false; }
int task_pid(void) { return 1; }
const char activity;

#define CHECK(ok) do { if (!(ok)) { fprintf(stderr, "%s:%d: %s\npath %s, other %s, the space:\n%s\n", __FILE__, __LINE__, #ok, path, other, text); abort(); } } while (0)
static char text[20000], path[PATH_CAP], other[PATH_CAP], own[PATH_CAP];

static int limited;
static void name(char *to) {                    /* like "/a/b" */
    static const char *const parts[] = { "a", "b", "c", "a", "b", "..", ".", "\xce\xb1", "read", "x y" };
    int n = rand() % 5;
    *to = 0;
    for (int i = 0; i < n; i++) sprintf(to + strlen(to), "/%s", parts[rand() % 10]);
    if (!n) strcpy(to, "/");
    if (rand() % 60 == 0) for (int i = 0; i < rand() % 9; i++) { size_t l = strlen(to); to[l] = '/'; memset(to + l + 1, 'l', 60); to[l + 61] = 0; }
}

static void make(void) {
    static const char *const odd[] = { "", ":", ": ", "/a", "/a:", "/a: ", " read", "everything else: ", "everything else", "# x", "\r", "hidden", "\t", ": : :", " " };
    int lines = rand() % 20 ? rand() % 7 : rand() % 40;
    char a[1000], b[1000];
    *text = 0;
    for (int i = 0; i < lines; i++) {
        name(a), name(b);
        char *to = text + strlen(text);
        switch (rand() % 24) {
        case 9: if (rand() % 3) { sprintf(to, "limits: yes\n%s", rand() % 4 ? "everything else: hidden\n" : ""); break; }
                sprintf(to, "%s: %s\n", rand() % 2 ? "limits" : "network", rand() % 3 ? "yes" : rand() % 2 ? "no" : "internet"); break;
        case 10: case 11: sprintf(to, "%s: %s%s\n", rand() % 2 ? "/windows" : a, rand() % 3 ? "/windows" : rand() % 2 ? "/far/a/windows" : "/far/a", rand() % 6 ? "" : "/b"); break;
        case 0: sprintf(to, "%s%s%s\n", odd[rand() % 15], rand() % 2 ? a : "", odd[rand() % 15]); break;
        case 1: sprintf(to, "everything else: %s\n", rand() % 3 ? "hidden" : rand() % 2 ? "read" : "as usual"); break;
        case 2: case 3: case 4: sprintf(to, "%s: hidden\n", a); break;
        case 5: case 6: case 7: case 8: sprintf(to, "%s: %s read\n", a, b); break;
        default: sprintf(to, "%s: %s\n", a, b);
        }
    }
    size_t n = strlen(text);
    if (n && rand() % 4 == 0) text[n - 1] = 0;
    if (n && rand() % 20 == 0) text[rand() % n] = rand();
    if (rand() % 300 == 0) { memset(text, 'q', 3000); text[3000] = 0; }
}

static void random_path(char *to) { char a[1000]; do name(a); while (!path_join("/", a, to)); }

static void use(const struct view *v) {
    char buf[PATH_CAP], child[PATH_CAP], data[8];
    random_path(path), random_path(other);
    int size = view_stat(v, path);
    const char *real = view_real(v, path, buf);
    if (!real) CHECK(size == FS_NONE || size == FS_DIR);
    if (!real) CHECK(!view_may(v, path, WRITE) && !view_may(v, path, ADD) && !view_may(v, path, REMOVE));
    if (!real) CHECK(view_read_at(v, path, 0, data, 8) < 0 && !view_write(v, path, "x", 1, false) && !view_remove(v, path) && view_take(v, path, data, 8) < 0);
    CHECK((view_changes(v, path) != 0) == (size != FS_NONE));
    view_mtime(v, path), view_owner(v, path), view_wait(v, path, 1, true, 0);
    char *names = view_list(v, path);
    CHECK((names != NULL) == (size == FS_DIR));
    const char *before = "";
    for (char *s = names; s && *s;) {           /* what is listed is there, once and in order */
        char *end = strchr(s, '\n');
        CHECK(end && end > s);
        *end = 0;
        CHECK(strcmp(before, s) < 0);
        if (path_join(path, s, child)) CHECK(view_stat(v, child) != FS_NONE);
        before = s;
        s = end + 1;
    }
    /* what is there is listed, except perhaps the program itself */
    if (names && path_join(path, "a", child) && strcmp(child, own) && strcmp(path, own) && view_stat(v, child) != FS_NONE) {
        free(names);
        names = view_list(v, path);
        char around[70000];
        snprintf(around, sizeof around, "\n%s", names);
        CHECK(strstr(around, "\na\n"));
    }
    free(names);
    if (view_limits(v) >= 0) {                  /* with limits: windows of others can't be reached, nor anything that isn't listed */
        CHECK(real == NULL || strcmp(path, own) == 0 || strncmp(real, "/home/spaces", 12));
        bool windows = real && strcmp(path, own) && (!strncmp(real, "/windows", 8) || !strncmp(real, "/far/a/windows", 14));
        if (windows) CHECK(!view_allows(v, false, path, READ) && !view_allows(v, false, path, LIST) && !view_allows(v, false, path, WRITE) && !view_allows(v, false, path, ADD) && !view_allows(v, false, path, REMOVE));
        if (!real) CHECK(!view_allows(v, false, path, WRITE) && !view_allows(v, false, path, ADD) && !view_makes_owned(v, path));
        if (view_makes_owned(v, path)) CHECK(windows);
        if (real && strcmp(path, own)) CHECK(real[1] && strcmp(real, "/far") && strcmp(real, "/far/a"));
        if (view_may(v, path, WRITE) && !windows && strcmp(path, own)) CHECK(view_allows(v, false, path, READ | LIST | WRITE));
        limited++;
    }
    /* changes, as programs make them: only after asking */
    uint32_t count = fs_change_count;
    int what = rand() % 8;
    if (what == 0 && view_may(v, path, size == FS_NONE ? ADD : WRITE)) view_write(v, path, "new", 3, false);
    if (what == 1 && view_may(v, path, ADD)) view_mkdir(v, path);
    if (what == 2 && view_may(v, path, REMOVE) && path[1]) view_remove(v, path);
    if (what == 3 && view_may(v, path, REMOVE) && view_may(v, other, ADD | WRITE | REMOVE)) view_rename(v, path, other);
    if (what == 4 && view_may(v, path, WRITE)) view_replace(v, path, NULL, 0, "z", 1);
}

int main(int count, char **args) {
    int rounds = atoi(args[1]), good = 0;
    srand(atoi(args[2]));
    fs_mkdir("/home"), fs_mkdir("/home/spaces"), fs_mkdir("/windows"), fs_mkdir("/far"), fs_mkdir("/far/a"), fs_mkdir("/far/a/windows"), fs_mkdir("/prog"), fs_write("/prog/p", "me", 2, false);
    for (int i = 0; i < rounds; i++) {
        if (i % 50 == 0) {
            char a[1000];
            fs_remove("/a"), fs_remove("/b"), fs_remove("/c");
            for (int k = 0; k < 12; k++) {
                random_path(path);
                rand() % 2 ? fs_mkdir(path) : fs_write(path, "old", 3, false);
            }
        }
        make();
        fs_write("/home/spaces/s", text, strlen(text), false);
        struct view *v = NULL;
        int result = view_load("s", &v);
        CHECK((result == 0) == (v != NULL) && result != VIEW_NONE);
        if (!v) continue;
        good++;
        random_path(path), random_path(other);
        view_own(v, path, "/prog/p");              /* a file that is there, with any name */
        strcpy(own, path);
        struct view *copy = view_copy(v);
        free(v);
        for (int k = 0; k < 20; k++) use(copy);
        free(copy);
    }
    CHECK(fs_stat("/prog/p") == 2);             /* nobody could change it */
    printf("spaces: %d rounds, %d of the spaces were right; %d names tried with limits\n", rounds, good, limited);
}
bool far_is(const char *path) { return false; }
