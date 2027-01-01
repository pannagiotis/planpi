/* Programs: each is a task with its own MicroPython interpreter and memory. */
#include <string.h>

#include "py/builtin.h"
#include "py/compile.h"
#include "py/cstack.h"
#include "py/gc.h"
#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/objexcept.h"
#include "py/objmodule.h"
#include "py/persistentcode.h"
#include "py/repl.h"
#include "py/runtime.h"
#include "extmod/vfs.h"
#include "genhdr/mpversion.h"
#include "shared/runtime/gchelper.h"
#include "port.h"

struct program *program;
enum { CHAR_CTRL_C = 3, CHAR_CTRL_D = 4 };      /* what input() is told */

/* ---- built-in exceptions of CPython that MicroPython lacks ---- */
#define mp_type_Warning planpi_type_Warning
#define EXCEPTION(name, base_name) \
    MP_DEFINE_CONST_OBJ_TYPE(planpi_type_##name, MP_QSTR_##name, MP_TYPE_FLAG_NONE, \
        make_new, mp_obj_exception_make_new, print, mp_obj_exception_print, \
        attr, mp_obj_exception_attr, parent, &mp_type_##base_name);
EXCEPTION(FileNotFoundError, OSError)
EXCEPTION(FileExistsError, OSError)
EXCEPTION(IsADirectoryError, OSError)
EXCEPTION(NotADirectoryError, OSError)
EXCEPTION(PermissionError, OSError)
EXCEPTION(ProcessLookupError, OSError)
EXCEPTION(ConnectionError, OSError)
EXCEPTION(BrokenPipeError, OSError)
#define mp_type_ConnectionError planpi_type_ConnectionError
#define mp_type_SSLError planpi_type_SSLError
EXCEPTION(ConnectionRefusedError, ConnectionError)
EXCEPTION(ConnectionResetError, ConnectionError)
EXCEPTION(ConnectionAbortedError, ConnectionError)
EXCEPTION(BlockingIOError, OSError)
EXCEPTION(gaierror, OSError)
EXCEPTION(SSLError, OSError)
EXCEPTION(SSLCertVerificationError, SSLError)
EXCEPTION(ModuleNotFoundError, ImportError)
EXCEPTION(RecursionError, RuntimeError)
EXCEPTION(UnboundLocalError, NameError)
EXCEPTION(Warning, Exception)
EXCEPTION(UserWarning, Warning)
EXCEPTION(DeprecationWarning, Warning)
EXCEPTION(RuntimeWarning, Warning)
EXCEPTION(TimeoutError, OSError)
EXCEPTION(SystemError, Exception)
EXCEPTION(UnicodeDecodeError, UnicodeError)
EXCEPTION(UnicodeEncodeError, UnicodeError)
EXCEPTION(FutureWarning, Warning)
EXCEPTION(PendingDeprecationWarning, Warning)
EXCEPTION(ImportWarning, Warning)
EXCEPTION(SyntaxWarning, Warning)
EXCEPTION(UnicodeWarning, Warning)
EXCEPTION(ResourceWarning, Warning)
EXCEPTION(BytesWarning, Warning)
EXCEPTION(BufferError, Exception)

/* ---- limits ---- */
MP_NORETURN void planpi_forbidden(void) {
    nlr_raise(mp_obj_new_exception_arg1(&planpi_type_PermissionError, MP_OBJ_NEW_SMALL_INT(MP_EACCES)));
}

bool planpi_may(const char *path, int what) {
    if (!view_may(program->view, path, what)) return false;
    if (!(what & ~(LOOK | READ)) && !strcmp(path, program->path)) return true;     /* its own source */
    return limits_allow(program->limits, false, path, what);     /* in user mode, the kernel knows what it owns */
}

void planpi_check(const char *path, int what) { if (!planpi_may(path, what)) planpi_forbidden(); }
void planpi_check_new(const char *path) { planpi_check(path, fs_stat(path) == FS_NONE ? ADD : WRITE); }
void planpi_only_unlimited(void) { if (program->limits) planpi_forbidden(); }

/* ---- memory: recorded in the program, so nothing is lost if it is killed ---- */
size_t program_heap_most(void) { return program->heap_most ? program->heap_most : 44u << 20; }
void *program_heap_alloc(size_t size) {
    struct program *p = program;
    if (size > PROGRAM_HEAP || p->heap_used + size > PROGRAM_HEAP) return NULL;
    preempt_disable();
    struct heap_block *b = kmalloc(sizeof *b + size);
    if (b) {
        b->next = p->blocks;
        b->size = size;
        p->blocks = b;
        p->heap_used += size;
    }
    preempt_enable();
    return b ? b + 1 : NULL;
}

void program_heap_free(void *ptr) {
    struct program *p = program;
    struct heap_block *b = (struct heap_block *)ptr - 1;
    preempt_disable();
    for (struct heap_block **l = &p->blocks; *l; l = &(*l)->next) {
        if (*l != b) continue;
        *l = b->next;
        p->heap_used -= b->size;
        kfree(b);
        break;
    }
    preempt_enable();
}

size_t gc_get_max_new_split(void) {
    /* Leave the rest of the system some memory, too. */
    size_t mine = PROGRAM_HEAP - program->heap_used;
    size_t free = memory_stats().free_pages * PAGE_SIZE / 2;
    return mine < free ? mine : free;
}

void gc_collect(void) {
    gc_collect_start();
    gc_helper_collect_regs_and_stack();
    gc_collect_end();
}

MP_NORETURN void planpi_raise_stream(int result) {
    if (result == STREAM_INTERRUPTED) mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    int code = result == STREAM_FULL ? MP_ENOSPC : 32 /* EPIPE */;
    nlr_raise(mp_obj_new_exception_arg1(result == STREAM_FULL ? &mp_type_OSError : &planpi_type_BrokenPipeError, MP_OBJ_NEW_SMALL_INT(code)));
}

/* ---- interruption ---- */

/* Raises KeyboardInterrupt if Ctrl-C was pressed. */
const char planpi_help_text[] =
    "Python in Plan Π (MicroPython, made more like CPython).\n\n"
    "help(thing)        what a module, class or object has, such as help(str)\n"
    "help('modules')    the built-in modules; more are in /lib\n"
    "import planpi       keys, colors, starting programs: help(planpi)\n\n"
    "Up and Down recall earlier lines. An empty line ends a block.\n"
    "Ctrl-C interrupts; Ctrl-D or exit() leaves.\n";

static void check_interrupt(void) {
    task_interrupted();
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
}

/* ---- hardware interface that MicroPython asks for ---- */
static uint64_t boot_ns;

void program_arrived(void) { if (boot_ns) boot_ns = clock_epoch() * 1000000000ull - uptime_us() * 1000; }     /* another machine, another clock */

uint64_t mp_hal_time_ns(void) {
    if (!boot_ns) boot_ns = clock_epoch() * 1000000000ull - uptime_us() * 1000;
    return boot_ns + uptime_us() * 1000;
}

void mp_hal_delay_us(mp_uint_t us) {
    uint64_t end = uptime_us() + us;
    for (;;) {
        check_interrupt();
        uint64_t now = uptime_us();
        if (now >= end) { check_interrupt(); return; }      /* others may have run since the check above */
        /* A task sleeps for whole ticks and up to one more; spin for the rest. */
        uint32_t tick = 1000000 / TIMER_HZ;
        if (end - now > 2 * tick) task_sleep((end - now) / 1000 - 2 * tick / 1000);
    }
}

void mp_hal_delay_ms(mp_uint_t ms) {
    for (; ms > 1000000; ms -= 1000000) mp_hal_delay_us(1000000000);
    mp_hal_delay_us(ms * 1000);
}

void planpi_rest(int ms) {
    int ticks = ms < 0 || ms > 50 ? 5 : (ms * (int)TIMER_HZ + 999) / 1000;
    if (ticks) net_wait(-1, 0, false, uptime_ticks() + ticks);
}

/* Errors, and what isn't the output. In user mode, the kernel does this for the call that prints. */
void planpi_say(const char *s, size_t n) {
    if (program->err) stream_write(program->err, s, n);
    else console_write(s, n);
}
mp_uint_t mp_hal_stdout_tx_strn(const char *s, size_t n) { planpi_say(s, n); return n; }
void mp_hal_stdout_tx_str(const char *s) { planpi_say(s, strlen(s)); }

/* Reads a line the way input() does; returns 0 or the control character. */
int planpi_input_line(vstr_t *line, const char *prompt) {
    char buf[LINE_CAP];
    (void)prompt;
    check_interrupt();
    if (program->in) {
        for (bool any = false;; any = true) {
            int n = stream_read(program->in, buf, 1);
            if (n < 0) { check_interrupt(); return CHAR_CTRL_C; }
            if (!n) return any ? 0 : CHAR_CTRL_D;
            if (*buf == '\n') return 0;
            vstr_add_byte(line, *buf);
        }
    }
    if (!has_keyboard()) return CHAR_CTRL_D;    /* no keyboard in the background */
    int n = read_line(buf, sizeof buf);
    if (n == LINE_INTERRUPTED) check_interrupt();
    if (n < 0) return n == LINE_EOF ? CHAR_CTRL_D : CHAR_CTRL_C;
    vstr_add_strn(line, buf, n);
    return 0;
}

uint32_t planpi_random(void) {
    return random_u32();
}

void nlr_jump_fail(void *val) {
#ifdef PLANPI_HOST
    if (val) mp_obj_print_exception(&mp_plat_print, MP_OBJ_FROM_PTR(val));
    __builtin_trap();
#endif
    (void)val;
    kprintf("%s: internal error in the Python interpreter\n", program->path);
    task_exit(STATUS_KILLED);
}

/* ---- running code ---- */

/* Prints an uncaught exception and returns the program's exit status. */
static int report(mp_obj_t exc) {
    if (mp_obj_is_subclass_fast(MP_OBJ_FROM_PTR(mp_obj_get_type(exc)), MP_OBJ_FROM_PTR(&mp_type_SystemExit))) {
        mp_obj_t v = mp_obj_exception_get_value(exc);
        mp_int_t status = 0;
        if (v == mp_const_none || mp_obj_get_int_maybe(v, &status)) return status;
        mp_obj_print(v, PRINT_STR);
        mp_print_str(&mp_plat_print, "\n");
        return 1;
    }
    if (program->out) {                         /* the next program of the pipeline has ended, or all were interrupted */
        if (mp_obj_is_subclass_fast(MP_OBJ_FROM_PTR(mp_obj_get_type(exc)), MP_OBJ_FROM_PTR(&planpi_type_BrokenPipeError))) return 1;
        if (mp_obj_is_type(exc, &mp_type_KeyboardInterrupt)) return 1;
    }
    console_leave();
    mp_obj_print_exception(&mp_plat_print, exc);
    return 1;
}

static bool execute(mp_lexer_t *lex, mp_parse_input_kind_t kind) {
    qstr source = lex->source_name;
    mp_parse_tree_t tree = mp_parse(lex, kind);
    mp_obj_t code = mp_compile(&tree, source, kind == MP_PARSE_SINGLE_INPUT);
    mp_call_function_0(code);
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    return true;
}

/* ---- the interactive prompt, on the kernel's line editor ---- */
#define REPL_HISTORY 64
static char *lines[REPL_HISTORY];
static unsigned line_count;
static int indent;
static const char *prompt_text;

static const char *repl_recall(int age) {
    return (unsigned)age > line_count || age > REPL_HISTORY ? NULL : lines[(line_count - age) % REPL_HISTORY];
}

static void repl_remember(const char *line, size_t len) {
    const char *last = repl_recall(1);
    if (!len || (last && !strcmp(last, line))) return;
    char *copy = program_heap_alloc(len + 1);
    if (!copy) return;
    memcpy(copy, line, len + 1);
    char **place = &lines[line_count++ % REPL_HISTORY];
    if (*place) program_heap_free(*place);
    *place = copy;
}

static void print_nothing(void *data, const char *s, size_t n) { (void)data; (void)s; (void)n; }

static size_t repl_match(const char *line, size_t pos, const mp_print_t *print, const char **found) {
    size_t n = 0;
    nlr_buf_t nlr;                              /* looking at objects can run code */
    if (nlr_push(&nlr) == 0) {
        n = mp_repl_autocomplete(line, pos, print, found);
        nlr_pop();
    }
    return n;
}

static bool repl_complete(const char *line, size_t pos, char *add) {
    static const mp_print_t silent = { NULL, print_nothing };
    const char *found;
    size_t n = repl_match(line, pos, &silent, &found);
    if (!n || n == (size_t)-1 || n > NAME_CAP) return false;
    memcpy(add, found, n);
    add[n] = 0;
    return true;
}

static bool repl_list(const char *line, size_t pos) {
    static const mp_print_t silent = { NULL, print_nothing };
    const char *found;
    if (repl_match(line, pos, &silent, &found) != (size_t)-1) return false;
    repl_match(line, pos, &mp_plat_print, &found);
    return true;
}

static void repl_prompt(void) { mp_hal_stdout_tx_str(prompt_text); }

/* Adds a line to "line"; returns its length, or LINE_INTERRUPTED or LINE_EOF. */
static int repl_line(vstr_t *line, const char *prompt) {
    static const struct line_hooks hooks = { repl_recall, repl_complete, repl_list, repl_prompt, &indent };
    static char buf[4096];
    prompt_text = prompt;
    if (program->in) {                          /* a line that somebody typed elsewhere */
        repl_prompt();
        for (int length = 0;; length++) {
            char c;
            int got = stream_read(program->in, &c, 1);
            if (got < 0) return LINE_INTERRUPTED;
            if (!got) return length ? length : LINE_EOF;
            if (c == '\n') return length;
            vstr_add_byte(line, c);
        }
    }
    if (!has_keyboard()) return LINE_EOF;
    repl_prompt();
    int n = edit_line(buf, sizeof buf, &hooks);
    if (n >= 0) {
        repl_remember(buf, n);
        vstr_add_strn(line, buf, n);
    }
    return n;
}

static int interactive(void) {
    mp_printf(&mp_plat_print, "Python %s on Plan Π (%s). Ctrl-D or exit() to leave.\n",
              MICROPY_VERSION_STRING, MICROPY_BANNER_NAME_AND_VERSION);
    for (;;) {
        vstr_t line;
        vstr_init(&line, 32);
        indent = 0;
        size_t start = 0;
        int n = repl_line(&line, ">>> ");
        while (n >= 0 && mp_repl_continue_with_input(vstr_null_terminated_str(&line))) {
            /* The next line starts below this one, or further in after a colon. */
            size_t end = line.len, spaces = start;
            while (spaces < end && line.buf[spaces] == ' ') spaces++;
            while (end > start && line.buf[end - 1] == ' ') end--;
            indent = spaces - start + (end > start && line.buf[end - 1] == ':' ? 4 : 0);
            if (indent > 60) indent = 60;
            vstr_add_byte(&line, '\n');
            start = line.len;
            n = repl_line(&line, "... ");
            /* Enter on an indented but otherwise empty line ends the block, as on an empty one. */
            for (end = line.len; end > start && line.buf[end - 1] == ' '; end--) { }
            if (end == start) line.len = start;
        }
        task_interrupted();
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_CLEAR_EXCEPTIONS);
        if (n == LINE_INTERRUPTED) continue;
        if (n == LINE_EOF) return 0;

        nlr_buf_t nlr;
        if (nlr_push(&nlr) == 0) {
            execute(mp_lexer_new_from_str_len(MP_QSTR__lt_stdin_gt_, line.buf, line.len, 0), MP_PARSE_SINGLE_INPUT);
            nlr_pop();
        } else {
            mp_obj_t exc = MP_OBJ_FROM_PTR(nlr.ret_val);
            int status = report(exc);
            if (mp_obj_is_subclass_fast(MP_OBJ_FROM_PTR(mp_obj_get_type(exc)), MP_OBJ_FROM_PTR(&mp_type_SystemExit)))
                return status;
        }
    }
}

/* Splits the arguments at spaces; quotes keep words together. */
static void add_arguments(mp_obj_t argv, const char *s) {
    for (;;) {
        while (*s == ' ') s++;
        if (!*s) return;
        vstr_t word;
        vstr_init(&word, 16);
        for (char quote = 0; *s && (quote || *s != ' '); s++) {
            if (quote ? *s == quote : *s == '"' || *s == '\'') quote = quote ? 0 : *s;
            else vstr_add_byte(&word, *s);
        }
        mp_obj_list_append(argv, mp_obj_new_str_from_vstr(&word));
    }
}

static int start(struct program *p) {
    mp_obj_t mount[] = { MP_OBJ_FROM_PTR(m_new_obj(mp_obj_base_t)), MP_OBJ_NEW_QSTR(MP_QSTR__slash_) };
    ((mp_obj_base_t *)MP_OBJ_TO_PTR(mount[0]))->type = &planpi_vfs_type;
    mp_vfs_mount(2, mount, (mp_map_t *)&mp_const_empty_map);
    MP_STATE_VM(vfs_cur) = MP_STATE_VM(vfs_mount_table);

    /* The first entry of sys.path is the program's own folder, or "" for the current one. */
    mp_obj_t path = mp_sys_path = mp_obj_new_list(0, NULL), argv = mp_sys_argv;
    mp_obj_list_init(MP_OBJ_TO_PTR(argv), 0);
    mp_obj_list_init(&MP_STATE_VM(planpi_meta_path), 0);
    const char *slash = p->path;
    for (const char *s = p->path; *s; s++) if (*s == '/') slash = s;
    size_t dir = slash == p->path && *slash ? 1 : slash - p->path;
    mp_obj_list_append(path, mp_obj_new_str(p->path, dir));
    mp_obj_list_append(path, mp_obj_new_str("/lib", 4));
    /* What pip installed. Any program can write there, so those of the system and the administrator's don't look. */
    if (!p->admin && strncmp(p->path, "/bin/", 5) && strncmp(p->path, "/apps/", 6) && strncmp(p->path, "/lib/", 5))
        mp_obj_list_append(path, mp_obj_new_str("/home/python", 12));
    mp_obj_list_append(argv, mp_obj_new_str(p->path, strlen(p->path)));
    add_arguments(argv, p->args);
    MP_STATE_VM(sys_mutable)[MP_SYS_MUTABLE_TRACEBACKLIMIT] = MP_OBJ_NEW_SMALL_INT(20);
    p->ready = true;

    if (p->path[0]) {
        qstr name = qstr_from_str(p->path);
        mp_store_global(MP_QSTR___file__, MP_OBJ_NEW_QSTR(name));
        execute(mp_lexer_new_from_file(name), MP_PARSE_FILE_INPUT);
        return 0;
    }
    size_t n;
    mp_obj_t *items;
    mp_obj_list_get(argv, &n, &items);
    if (n < 2) return interactive();
    const char *option = mp_obj_str_get_str(items[1]);
    if (strcmp(option, "-c") || n < 3) {
        mp_print_str(&mp_plat_print, "usage: python [file [arguments] | -c code]\n");
        return 2;
    }
    const char *code = mp_obj_str_get_data(items[2], &n);
    execute(mp_lexer_new_from_str_len(MP_QSTR__lt_string_gt_, code, n, 0), MP_PARSE_FILE_INPUT);
    return 0;
}

void program_main(void *arg) {
    struct program *p = program = arg;
    int status;
#ifdef PLANPI_HOST                               /* see tests/host */
    mp_cstack_init_with_top((char *)__builtin_frame_address(0) + 4096, 4 << 20);
#else
    mp_cstack_init_with_top((void *)(task_stack_base() + task_stack_size()), task_stack_size() - 16384);
    void *heap = program_heap_alloc(PROGRAM_HEAP_START);
    if (!heap) {
        kprintf("%s: not enough memory\n", p->path);
        task_exit(1);
    }
    gc_init(heap, (char *)heap + PROGRAM_HEAP_START);
#endif
    mp_init();

    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        status = start(p);
        nlr_pop();
    } else {
        status = report(MP_OBJ_FROM_PTR(nlr.ret_val));
    }
    if (nlr_push(&nlr) == 0) {
        if (mp_obj_is_callable(MP_STATE_VM(sys_exitfunc))) mp_call_function_0(MP_STATE_VM(sys_exitfunc));
        nlr_pop();
    } else {
        report(MP_OBJ_FROM_PTR(nlr.ret_val));
    }
    p->ready = false;
    task_exit(status);
}
