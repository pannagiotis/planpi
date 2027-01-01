/* For tests without a disk: then there are no blocks (src/blocks.c), and large files stay in memory. */
#include "kernel.h"
bool disk_read(uint32_t sector, void *to, uint32_t count) { return false; }
bool disk_write(uint32_t sector, const void *from, uint32_t count) { return false; }
char *pages_take(uint32_t count, bool must) { return NULL; }
void pages_give(void *at, uint32_t count) { }
uint32_t crc32(uint32_t crc, const void *data, size_t size) { return crc; }
enum store_state store_state;
