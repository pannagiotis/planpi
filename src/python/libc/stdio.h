#pragma once
#include <stdarg.h>
#include <stddef.h>
int printf(const char *fmt, ...);
int snprintf(char *buf, size_t cap, const char *fmt, ...);
int vsnprintf(char *buf, size_t cap, const char *fmt, va_list ap);
