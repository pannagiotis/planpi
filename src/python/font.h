#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
/* Fonts with outlines, as tools/make_fonts.py makes them. Nothing in the data is trusted. */
struct font { const uint8_t *data; size_t size; int units, ascent, descent, gap, count; };
struct glyph { int x, y, w, h; };               /* the mask's place: from the pen, and from the baseline downwards */

bool font_open(struct font *f, const uint8_t *data, size_t size);
int font_find(const struct font *f, uint32_t c);            /* the number of a character; if it isn't there, of the one that stands for it */
int font_advance(const struct font *f, int number);         /* in units */
/* Sizes are in tenths of a pixel. False: there is nothing to draw. */
bool font_box(const struct font *f, int number, int size, struct glyph *g);
/* mask: w * h bytes; room: w * h + 2 floats. */
void font_draw(const struct font *f, int number, int size, const struct glyph *g, uint8_t *mask, float *room);
