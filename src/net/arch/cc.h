#pragma once
/* What lwIP asks of the compiler and the kernel. */
#include "../../kernel.h"
#define LWIP_NO_INTTYPES_H 1
#define LWIP_NO_LIMITS_H 1
#define LWIP_NO_UNISTD_H 1
#define LWIP_NO_CTYPE_H 1
#define INT_MAX __INT_MAX__
#define SSIZE_MAX __INT_MAX__
typedef int ssize_t;
#define X8_F "x"
#define U16_F "u"
#define S16_F "d"
#define X16_F "x"
#define U32_F "u"
#define S32_F "d"
#define X32_F "x"
#define SZT_F "u"
#define LWIP_PLATFORM_DIAG(x) ((void)0)
#define LWIP_PLATFORM_ASSERT(x) panic("network: %s", x)
#define LWIP_RAND() random_u32()
#define atoi(s) ((void)(s), 0)                  /* only for finding a card by its name */
