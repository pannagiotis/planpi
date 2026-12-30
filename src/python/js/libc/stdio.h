#pragma once
#include_next <stdio.h>
/* What QuickJS prints is only for finding mistakes in it: there is nowhere to print to. */
typedef struct nothing FILE;
#define stdout ((FILE *)0)
#define fprintf(...) ((void)0)
#define fputs(...) ((void)0)
#define fwrite(...) ((void)0)
#define putchar(c) ((void)(c))
#define fputc(...) ((void)0)
