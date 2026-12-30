#pragma once
#include "py/mpconfig.h"
#include "py/obj.h"
#include "../kernel.h"

static inline void mp_hal_set_interrupt_char(int c) { (void)c; }
static inline mp_uint_t mp_hal_ticks_ms(void) { return uptime_us() / 1000; }
static inline mp_uint_t mp_hal_ticks_us(void) { return uptime_us(); }
static inline mp_uint_t mp_hal_ticks_cpu(void) { return uptime_us(); }
uint64_t mp_hal_time_ns(void);
void mp_hal_delay_ms(mp_uint_t ms);
void mp_hal_delay_us(mp_uint_t us);
int mp_hal_stdin_rx_chr(void);
mp_uint_t mp_hal_stdout_tx_strn(const char *s, size_t n);
#define mp_hal_stdout_tx_strn_cooked(s, n) ((void)mp_hal_stdout_tx_strn(s, n))
void mp_hal_stdout_tx_str(const char *s);

struct _vstr_t;
int planpi_input_line(struct _vstr_t *line, const char *prompt);
