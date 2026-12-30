#pragma once
#include_next <stdlib.h>
/* Only QuickJS's own runtime asks for memory this way, and modjs.c brings another. */
static inline void *malloc(size_t n) { (void)n; return NULL; }
static inline void *realloc(void *p, size_t n) { (void)p; (void)n; return NULL; }
static inline void free(void *p) { (void)p; }
#include <alloca.h>
#undef abort
#define abort() __builtin_trap()                /* ends the program: something in QuickJS is damaged */
