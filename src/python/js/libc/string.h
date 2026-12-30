#pragma once
#include_next <string.h>
static inline char *strrchr(const char *s, int c) { const char *found = NULL; for (;; s++) { if (*s == (char)c) found = s; if (!*s) return (char *)found; } }
