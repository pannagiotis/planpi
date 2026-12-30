/* MicroPython configuration for Plan Π. */
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <alloca.h>

/* As complete as possible, except for what follows. */
#define MICROPY_CONFIG_ROM_LEVEL (MICROPY_CONFIG_ROM_LEVEL_EVERYTHING)

/* Anything that gives Python code raw memory access or lets it run bytecode it
 * made itself must stay off: this is what keeps programs apart. */
#define MICROPY_PY_UCTYPES (0)
#define MICROPY_PY_MACHINE (0)
#define MICROPY_PY_MARSHAL (0)
#define MICROPY_PY_STRUCT_UNSAFE_TYPECODES (0)
#define MICROPY_PY_FUNCTION_ATTRS_CODE (0)
#define MICROPY_PERSISTENT_CODE_LOAD (0)
#define MICROPY_PERSISTENT_CODE_SAVE (0)
#define MICROPY_EMIT_X86 (0)
#define MICROPY_EMIT_X64 (0)
#define MICROPY_MODULE_FROZEN_MPY (0)
#define MICROPY_MODULE_FROZEN_STR (0)

/* No hardware for these. */
#define MICROPY_PY_FRAMEBUF (0)
#define MICROPY_PY_SSL (0)
#define MICROPY_PY_SOCKET (0)
#define MICROPY_PY_NETWORK (0)
#define MICROPY_PY_WEBSOCKET (0)
#define MICROPY_PY_ONEWIRE (0)
#define MICROPY_PY_PLATFORM (0)

/* Memory: each program's heap starts small and grows by whole blocks. */
#define MICROPY_ENABLE_GC (1)
#define MICROPY_GC_SPLIT_HEAP (1)
#define MICROPY_GC_SPLIT_HEAP_AUTO (1)
#define MP_PLAT_ALLOC_HEAP(size) program_heap_alloc(size)
#define MP_PLAT_FREE_HEAP(ptr) program_heap_free(ptr)
#define MICROPY_ENABLE_FINALISER (1)
#define MICROPY_TRACKED_ALLOC (1)        /* for Mbed TLS */
#define MICROPY_ALLOC_PATH_MAX (256)
#define MICROPY_ENABLE_EMERGENCY_EXCEPTION_BUF (1)
#define MICROPY_EMERGENCY_EXCEPTION_BUF_SIZE (256)

#define MICROPY_OPT_COMPUTED_GOTO (1)
#define MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE (1024)

#define MICROPY_USE_INTERNAL_ERRNO (1)
#define MICROPY_LONGINT_IMPL (MICROPY_LONGINT_IMPL_MPZ)
#define MICROPY_FLOAT_IMPL (MICROPY_FLOAT_IMPL_DOUBLE)
#define MICROPY_FLOAT_USE_NATIVE_FLT16 (0)
#define MICROPY_ERROR_REPORTING (MICROPY_ERROR_REPORTING_DETAILED)
#define MICROPY_ENABLE_SOURCE_LINE (1)
#define MICROPY_ENABLE_DOC_STRING (1)
#define MICROPY_WARNINGS (1)
#define MICROPY_KBD_EXCEPTION (1)
#define MICROPY_HELPER_REPL (1)
#define MICROPY_REPL_AUTO_INDENT (1)
#define MICROPY_REPL_EMACS_KEYS (1)
#define MICROPY_READLINE_HISTORY_SIZE (50)

#define MICROPY_PY_BUILTINS_HELP (1)
#define MICROPY_PY_BUILTINS_HELP_TEXT planpi_help_text
#define MICROPY_PY_BUILTINS_HELP_MODULES (1)
#define MICROPY_PY_BUILTINS_INPUT (1)
#define mp_hal_readline planpi_input_line
#define MICROPY_PORT_BUILTINS \
    { MP_ROM_QSTR(MP_QSTR_exit), MP_ROM_PTR(&mp_sys_exit_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_quit), MP_ROM_PTR(&mp_sys_exit_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_IOError), MP_ROM_PTR(&mp_type_OSError) }, \
    { MP_ROM_QSTR(MP_QSTR_EnvironmentError), MP_ROM_PTR(&mp_type_OSError) }, \
    { MP_ROM_QSTR(MP_QSTR_FileNotFoundError), MP_ROM_PTR(&planpi_type_FileNotFoundError) }, \
    { MP_ROM_QSTR(MP_QSTR_FileExistsError), MP_ROM_PTR(&planpi_type_FileExistsError) }, \
    { MP_ROM_QSTR(MP_QSTR_IsADirectoryError), MP_ROM_PTR(&planpi_type_IsADirectoryError) }, \
    { MP_ROM_QSTR(MP_QSTR_NotADirectoryError), MP_ROM_PTR(&planpi_type_NotADirectoryError) }, \
    { MP_ROM_QSTR(MP_QSTR_PermissionError), MP_ROM_PTR(&planpi_type_PermissionError) }, \
    { MP_ROM_QSTR(MP_QSTR_ProcessLookupError), MP_ROM_PTR(&planpi_type_ProcessLookupError) }, \
    { MP_ROM_QSTR(MP_QSTR_ConnectionError), MP_ROM_PTR(&planpi_type_ConnectionError) }, \
    { MP_ROM_QSTR(MP_QSTR_ConnectionRefusedError), MP_ROM_PTR(&planpi_type_ConnectionRefusedError) }, \
    { MP_ROM_QSTR(MP_QSTR_ConnectionResetError), MP_ROM_PTR(&planpi_type_ConnectionResetError) }, \
    { MP_ROM_QSTR(MP_QSTR_ConnectionAbortedError), MP_ROM_PTR(&planpi_type_ConnectionAbortedError) }, \
    { MP_ROM_QSTR(MP_QSTR_BlockingIOError), MP_ROM_PTR(&planpi_type_BlockingIOError) }, \
    { MP_ROM_QSTR(MP_QSTR_BrokenPipeError), MP_ROM_PTR(&planpi_type_BrokenPipeError) }, \
    { MP_ROM_QSTR(MP_QSTR_ModuleNotFoundError), MP_ROM_PTR(&planpi_type_ModuleNotFoundError) }, \
    { MP_ROM_QSTR(MP_QSTR_RecursionError), MP_ROM_PTR(&planpi_type_RecursionError) }, \
    { MP_ROM_QSTR(MP_QSTR_UnboundLocalError), MP_ROM_PTR(&planpi_type_UnboundLocalError) }, \
    { MP_ROM_QSTR(MP_QSTR_Warning), MP_ROM_PTR(&planpi_type_Warning) }, \
    { MP_ROM_QSTR(MP_QSTR_UserWarning), MP_ROM_PTR(&planpi_type_UserWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_DeprecationWarning), MP_ROM_PTR(&planpi_type_DeprecationWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_RuntimeWarning), MP_ROM_PTR(&planpi_type_RuntimeWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_TimeoutError), MP_ROM_PTR(&planpi_type_TimeoutError) }, \
    { MP_ROM_QSTR(MP_QSTR_SystemError), MP_ROM_PTR(&planpi_type_SystemError) }, \
    { MP_ROM_QSTR(MP_QSTR_UnicodeDecodeError), MP_ROM_PTR(&planpi_type_UnicodeDecodeError) }, \
    { MP_ROM_QSTR(MP_QSTR_UnicodeEncodeError), MP_ROM_PTR(&planpi_type_UnicodeEncodeError) }, \
    { MP_ROM_QSTR(MP_QSTR_FutureWarning), MP_ROM_PTR(&planpi_type_FutureWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_PendingDeprecationWarning), MP_ROM_PTR(&planpi_type_PendingDeprecationWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_ImportWarning), MP_ROM_PTR(&planpi_type_ImportWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_SyntaxWarning), MP_ROM_PTR(&planpi_type_SyntaxWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_UnicodeWarning), MP_ROM_PTR(&planpi_type_UnicodeWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_ResourceWarning), MP_ROM_PTR(&planpi_type_ResourceWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_BytesWarning), MP_ROM_PTR(&planpi_type_BytesWarning) }, \
    { MP_ROM_QSTR(MP_QSTR_BufferError), MP_ROM_PTR(&planpi_type_BufferError) },

#define MICROPY_PY_SYS_PLATFORM "planpi"
#define MICROPY_PY_SYS_PATH_ARGV_DEFAULTS (1)
#define MICROPY_PY_SYS_STDFILES (1)
#define MICROPY_PY_SYS_STDIO_BUFFER (0)
#define MICROPY_PY_SYS_EXC_INFO (1)
#define MICROPY_PY_SYS_ATEXIT (1)
#define MICROPY_PY_SYS_SETTRACE (0)
#define MICROPY_MODULE_GETATTR (1)

/* Files. */
#define MICROPY_VFS (1)
#define MICROPY_READER_VFS (1)
#define MICROPY_ENABLE_EXTERNAL_IMPORT (1)
#define MICROPY_PY_OS (1)
#define MICROPY_PY_OS_SYNC (0)
#define MICROPY_PY_OS_UNAME (1)
#define MICROPY_HW_BOARD_NAME "planpi"
#define MICROPY_HW_MCU_NAME "i686"
#define MICROPY_PY_OS_DUPTERM (0)
#define MICROPY_PY_VFS (0)
#define MICROPY_PY_SELECT (1)
/* While select waits: until something happens anywhere, but look again after 50 ms, in case it did just before. */
#define MICROPY_INTERNAL_WFE(ms) planpi_rest(ms)
void planpi_rest(int ms);
void planpi_say(const char *s, size_t n);         /* errors, and what isn't the output */
#define MICROPY_PY_ASYNCIO (1)

/* Time and randomness. */
#define MICROPY_PY_TIME (1)
#define MICROPY_PY_TIME_GMTIME_LOCALTIME_MKTIME (1)
#define MICROPY_PY_TIME_TIME_TIME_NS (1)
#define MICROPY_PY_TIME_INCLUDEFILE "modtime.inc"
#define MICROPY_PY_TIME_EXTRA_GLOBALS PLANPI_TIME_GLOBALS
#define MICROPY_EPOCH_IS_1970 (1)
#define MICROPY_TIMESTAMP_IMPL (MICROPY_TIMESTAMP_IMPL_LONG_LONG)
#define MICROPY_PY_RANDOM_SEED_INIT_FUNC (planpi_random())
#define MICROPY_PY_OS_URANDOM (1)
#define mp_hal_get_random(n, to) random_bytes(to, n)
void random_bytes(void *to, size_t size);

typedef long mp_off_t;
#define MP_SSIZE_MAX (0x7fffffff)
#define MP_STATE_PORT MP_STATE_VM

void *program_heap_alloc(size_t size);
void program_heap_free(void *p);
uint32_t planpi_random(void);

extern const struct _mp_obj_type_t planpi_type_FileNotFoundError,
    planpi_type_FileExistsError,
    planpi_type_IsADirectoryError,
    planpi_type_NotADirectoryError,
    planpi_type_PermissionError,
    planpi_type_ProcessLookupError,
    planpi_type_ConnectionError, planpi_type_BrokenPipeError,
    planpi_type_ConnectionRefusedError, planpi_type_ConnectionResetError, planpi_type_ConnectionAbortedError,
    planpi_type_BlockingIOError, planpi_type_gaierror, planpi_type_SSLError, planpi_type_SSLCertVerificationError,
    planpi_type_ModuleNotFoundError,
    planpi_type_RecursionError,
    planpi_type_UnboundLocalError,
    planpi_type_Warning,
    planpi_type_UserWarning,
    planpi_type_DeprecationWarning,
    planpi_type_RuntimeWarning,
    planpi_type_TimeoutError,
    planpi_type_SystemError,
    planpi_type_UnicodeDecodeError,
    planpi_type_UnicodeEncodeError,
    planpi_type_FutureWarning,
    planpi_type_PendingDeprecationWarning,
    planpi_type_ImportWarning,
    planpi_type_SyntaxWarning,
    planpi_type_UnicodeWarning,
    planpi_type_ResourceWarning,
    planpi_type_BytesWarning,
    planpi_type_BufferError;

/* Its loops run millions of times when memory is scarce. In QEMU, a loop across the border of two
 * pages is three times slower, and without this it would depend on chance where they are. */
void *gc_alloc(size_t n_bytes, unsigned int alloc_flags) __attribute__((aligned(4096)));
