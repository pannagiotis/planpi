#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
/* Supplied by whoever uses it: memory full of zeros, or NULL. */
void *image_alloc(size_t size);
void image_free(void *p);

const char *image_size(const uint8_t *data, size_t size, int *w, int *h);  /* the format, or NULL */
/* Decodes to rows of red, green, blue in to[w * h * 3], scaled to that size; what is
 * see-through shows the background. NULL, or what is wrong; part of it may be done then. */
/* svg.c. color: that of the text around it, fill: of what doesn't say another one. */
bool svg_size(const uint8_t *data, size_t size, int *w, int *h, bool *loose);     /* loose: it has only a shape */
const char *svg_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint32_t color, uint32_t fill, uint8_t *to);
/* webp.c. row gets red, green, blue and how solid it is of each pixel, from top to bottom. */
bool webp_size(const uint8_t *data, size_t size, int *w, int *h);
const char *webp_decode(const uint8_t *data, size_t size, void (*row)(void *arg, int y, const uint8_t *pixels), void *arg);
const char *image_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint8_t *to);
