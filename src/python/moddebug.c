/* _debug: runs a program step by step, for /bin/debugrun.py.
 *
 * After start(hook), the compiler puts an instruction with the line's number before each statement
 * (compile.c), and the functions that run are kept in a list. Programs that aren't debugged have neither.
 * The hook is called where the program stops, and has to say how to go on. While it runs, nothing stops.
 *
 * There are no objects for the functions that run: they would outlive them. All is asked by number,
 * 0 for the innermost, and only a hook can ask. */
#include "py/bc.h"
#include "py/objfun.h"
#include "py/runtime.h"
#include "py/scope.h"
#include "py/mphal.h"

bool planpi_debugging;

struct running {                        /* a function that runs; lives on the C stack */
    struct running *up;
    mp_code_state_t *code;
    mp_obj_dict_t *locals;              /* of a class or module */
    size_t line;
};

struct names {                          /* what the compiler knows about a function */
    const byte *code;                   /* keeps it, so that no other can have its address */
    bool dict;                          /* a class or module: the variables are in a dictionary */
    size_t n;
    struct { qstr name; uint16_t place; bool cell; } of[];
};

static struct running *top;
static size_t depth, limit;             /* it stops at each statement of a function not deeper than limit */
static bool inside;                     /* the hook runs */
static qstr last_file;                  /* the breakpoints of the file that ran last */
static mp_map_t *last_lines;
static unsigned countdown, every = 1;
static mp_uint_t last_look;

#define NAMES_KEY(code) MP_OBJ_NEW_SMALL_INT((uintptr_t)(code) >> 3)
#define LOOK_US 50000

/* ---- from the compiler ---- */
void planpi_debug_scope(const byte *code, scope_t *scope) {
    struct names *names = m_malloc(sizeof *names + scope->id_info_len * sizeof names->of[0]);
    names->code = code;
    names->dict = !SCOPE_IS_FUNC_LIKE(scope->kind);
    names->n = 0;
    for (int i = 0; i < scope->id_info_len; i++) {
        id_info_t *id = &scope->id_info[i];
        bool cell = id->kind == ID_INFO_KIND_CELL || id->kind == ID_INFO_KIND_FREE;
        byte first = *qstr_str(id->qst);
        if ((!cell && id->kind != ID_INFO_KIND_LOCAL) || !(first == '_' || first >= 0x80 || unichar_isalpha(first))) continue;     /* or hidden */
        size_t n = names->n++;
        while (n && names->of[n - 1].place > id->local_num) { names->of[n] = names->of[n - 1]; n--; }
        names->of[n].name = id->qst;
        names->of[n].place = id->local_num;
        names->of[n].cell = cell;
    }
    mp_map_lookup(&MP_STATE_VM(debug_names), NAMES_KEY(code), MP_MAP_LOOKUP_ADD_IF_NOT_FOUND)->value = MP_OBJ_FROM_PTR(names);
}

void planpi_debug_compiled(qstr source_file, size_t line) {
    mp_map_elem_t *file = mp_map_lookup(&MP_STATE_VM(debug_lines), MP_OBJ_NEW_QSTR(source_file), MP_MAP_LOOKUP_ADD_IF_NOT_FOUND);
    if (!file->value) file->value = mp_obj_new_dict(0);
    mp_obj_dict_store(file->value, MP_OBJ_NEW_SMALL_INT(line), mp_const_true);
}

/* ---- what is known about a running function ---- */
static struct names *names_of(struct running *r) {
    mp_map_elem_t *e = mp_map_lookup(&MP_STATE_VM(debug_names), NAMES_KEY(r->code->fun_bc->bytecode), MP_MAP_LOOKUP);
    struct names *names = e ? MP_OBJ_TO_PTR(e->value) : NULL;
    return names && names->code == r->code->fun_bc->bytecode ? names : NULL;
}

static mp_obj_t *place_of(struct running *r, struct names *names, size_t i) {
    return &r->code->state[r->code->n_state - 1 - names->of[i].place];
}

static mp_obj_t locals_of(struct running *r) {
    struct names *names = names_of(r);
    if (names && names->dict) return MP_OBJ_FROM_PTR(r->locals);
    mp_obj_t all = mp_obj_new_dict(0);
    for (size_t i = 0; names && i < names->n; i++) {
        mp_obj_t value = *place_of(r, names, i);
        if (value && names->of[i].cell) value = mp_obj_cell_get(value);
        if (value) mp_obj_dict_store(all, MP_OBJ_NEW_QSTR(names->of[i].name), value);
    }
    return all;
}

static qstr file_of(struct running *r) { return r->code->fun_bc->context->constants.source_file; }

/* (file, name, line) */
static mp_obj_t describe(struct running *r) {
    size_t line = r->line;
    if (!line) {                        /* nothing in it is a statement, as in a lambda */
        const byte *ip = r->code->fun_bc->bytecode;
        MP_BC_PRELUDE_SIG_DECODE(ip);
        MP_BC_PRELUDE_SIZE_DECODE(ip);
        const byte *lines_end = ip + n_info, *start = ip + n_info + n_cell;
        for (size_t i = 0; i < 1 + n_pos_args + n_kwonly_args; i++) ip = mp_decode_uint_skip(ip);
        line = mp_bytecode_get_source_line(ip, lines_end, r->code->ip > start ? r->code->ip - start : 0);
        (void)n_state; (void)n_exc_stack; (void)scope_flags; (void)n_def_pos_args;
    }
    mp_obj_t items[] = { MP_OBJ_NEW_QSTR(file_of(r)), MP_OBJ_NEW_QSTR(mp_obj_fun_bc_get_name(MP_OBJ_FROM_PTR(r->code->fun_bc))),
                         MP_OBJ_NEW_SMALL_INT(line) };
    return mp_obj_new_tuple(3, items);
}

/* ---- while the program runs ---- */

/* Calls the hook: "line", "file" (the first statement of a file it knows nothing of) or "look" (now and then). */
static void call_hook(qstr why) {
    nlr_buf_t nlr;
    inside = true;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t next = mp_call_function_1(MP_STATE_VM(debug_hook), MP_OBJ_NEW_QSTR(why));
        if (next != mp_const_none) limit = mp_obj_get_int(next);
        nlr_pop();
        inside = false;
        last_look = mp_hal_ticks_us();
    } else {
        inside = false;
        nlr_jump(nlr.ret_val);
    }
}

static bool breakpoint_at(size_t line) {
    qstr file = file_of(top);
    if (file != last_file || !last_lines) {
        mp_map_t *files = mp_obj_dict_get_map(MP_STATE_VM(debug_breaks));
        mp_map_elem_t *e = mp_map_lookup(files, MP_OBJ_NEW_QSTR(file), MP_MAP_LOOKUP);
        if (!e) {
            call_hook(MP_QSTR_file);
            e = mp_map_lookup(mp_obj_dict_get_map(MP_STATE_VM(debug_breaks)), MP_OBJ_NEW_QSTR(file), MP_MAP_LOOKUP);
            if (!e) return false;
        }
        last_file = file;
        last_lines = mp_obj_dict_get_map(e->value);
    }
    return last_lines->used && mp_map_lookup(last_lines, MP_OBJ_NEW_SMALL_INT(line), MP_MAP_LOOKUP);
}

void planpi_debug_line(size_t line) {
    if (inside || !top || !planpi_debugging) return;
    top->line = line;
    if (!countdown--) {                 /* asking for the time takes long: only so often that it happens every 25 ms or so */
        mp_uint_t passed = mp_hal_ticks_us() - last_look;
        if (passed > LOOK_US / 2 && every > 1) every /= 2;
        if (passed < LOOK_US / 4 && every < 4096) every *= 2;
        countdown = every;
        if (passed > LOOK_US) call_hook(MP_QSTR_look);
    }
    bool at = breakpoint_at(line);      /* first: it may be a new file */
    if (depth <= limit || at) call_hook(MP_QSTR_line);
}

/* An exception leaves a function: keeps what it was doing, in case nobody catches it. */
static void leaves(struct running *r, mp_obj_t exc) {
    mp_obj_t type = MP_OBJ_FROM_PTR(mp_obj_get_type(exc));
    if (mp_obj_is_subclass_fast(type, MP_OBJ_FROM_PTR(&mp_type_StopIteration)) || mp_obj_is_subclass_fast(type, MP_OBJ_FROM_PTR(&mp_type_GeneratorExit))) return;
    nlr_buf_t nlr;
    if (nlr_push(&nlr)) return;         /* no memory */
    if (MP_STATE_VM(debug_exception) != exc) {
        MP_STATE_VM(debug_exception) = exc;
        MP_STATE_VM(debug_trace) = mp_obj_new_list(0, NULL);
    }
    size_t n;
    mp_obj_t *all, items[] = { describe(r), locals_of(r), MP_OBJ_FROM_PTR(r->code->fun_bc->context->module.globals) };
    mp_obj_list_get(MP_STATE_VM(debug_trace), &n, &all);
    if (n < 200) mp_obj_list_append(MP_STATE_VM(debug_trace), mp_obj_new_tuple(3, items));
    nlr_pop();
}

mp_vm_return_kind_t planpi_debug_execute(mp_code_state_t *code, mp_obj_t inject) {
    if (inside) return mp_execute_bytecode(code, inject);
    struct running r = { top, code, mp_locals_get(), 0 };
    nlr_buf_t nlr;
    if (nlr_push(&nlr)) {               /* only when there is no memory even for the exception */
        top = r.up;
        depth--;
        nlr_jump(nlr.ret_val);
    }
    top = &r;
    depth++;
    mp_vm_return_kind_t kind = mp_execute_bytecode(code, inject);
    if (kind == MP_VM_RETURN_EXCEPTION) leaves(&r, code->state[0]);
    top = r.up;
    depth--;
    nlr_pop();
    return kind;
}

/* ---- the module ---- */
static struct running *numbered(mp_obj_t n_in) {
    mp_int_t n = mp_obj_get_int(n_in);
    struct running *r = inside ? top : NULL;
    while (r && n-- > 0) r = r->up;
    return r;
}

/* start(hook, limit): what is compiled from now on can be stopped. It stops in functions not deeper than limit, and at breakpoints.
 * hook(why) returns another limit, or None */
static mp_obj_t debug_start(mp_obj_t hook, mp_obj_t limit_in) {
    if (planpi_debugging) mp_raise_ValueError(MP_ERROR_TEXT("already on"));
    limit = mp_obj_get_int(limit_in);
    MP_STATE_VM(debug_hook) = hook;
    MP_STATE_VM(debug_breaks) = mp_obj_new_dict(0);
    MP_STATE_VM(debug_exception) = MP_STATE_VM(debug_trace) = mp_const_none;
    mp_map_init(&MP_STATE_VM(debug_names), 0);
    mp_map_init(&MP_STATE_VM(debug_lines), 0);
    last_look = mp_hal_ticks_us();
    planpi_debugging = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(debug_start_obj, debug_start);

/* breaks({file: {line: anything}}): the breakpoints. For a file that isn't in it, the hook is called once it runs */
static mp_obj_t debug_breaks(mp_obj_t files) {
    if (!mp_obj_is_type(files, &mp_type_dict)) mp_raise_TypeError(NULL);
    mp_map_t *map = mp_obj_dict_get_map(files);
    for (size_t i = 0; i < map->alloc; i++) {
        if (mp_map_slot_is_filled(map, i) && !mp_obj_is_type(map->table[i].value, &mp_type_dict)) mp_raise_TypeError(NULL);
    }
    MP_STATE_VM(debug_breaks) = mp_obj_dict_copy(files);
    last_lines = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(debug_breaks_obj, debug_breaks);

/* lines(file): {line: True} where a statement begins, or None if nothing of the file was compiled */
static mp_obj_t debug_lines(mp_obj_t file) {
    mp_map_elem_t *e = MP_STATE_VM(debug_lines).alloc ? mp_map_lookup(&MP_STATE_VM(debug_lines), file, MP_MAP_LOOKUP) : NULL;
    return e ? mp_obj_dict_copy(e->value) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(debug_lines_obj, debug_lines);

static mp_obj_t debug_depth(void) { return mp_obj_new_int_from_uint(depth); }
static MP_DEFINE_CONST_FUN_OBJ_0(debug_depth_obj, debug_depth);

/* frame(n): (file, name, line) */
static mp_obj_t debug_frame(mp_obj_t n) {
    struct running *r = numbered(n);
    return r ? describe(r) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(debug_frame_obj, debug_frame);

/* variables(n): (locals, globals). Those of a function are a copy */
static mp_obj_t debug_variables(mp_obj_t n) {
    struct running *r = numbered(n);
    if (!r) return mp_const_none;
    mp_obj_t items[] = { locals_of(r), MP_OBJ_FROM_PTR(r->code->fun_bc->context->module.globals) };
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(debug_variables_obj, debug_variables);

/* set(n, name, value): changes a variable of a function; False if it has no such */
static mp_obj_t debug_set(mp_obj_t n, mp_obj_t name_in, mp_obj_t value) {
    struct running *r = numbered(n);
    struct names *names = r ? names_of(r) : NULL;
    qstr name = mp_obj_str_get_qstr(name_in);
    if (!names || names->dict) return mp_const_false;
    for (size_t i = 0; i < names->n; i++) {
        if (names->of[i].name != name) continue;
        mp_obj_t *place = place_of(r, names, i);
        if (!names->of[i].cell) *place = value;
        else if (*place) mp_obj_cell_set(*place, value);
        else return mp_const_false;
        return mp_const_true;
    }
    return mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_3(debug_set_obj, debug_set);

/* trace(): (exception, [((file, name, line), locals, globals), ...]), innermost first: the last exception that left a function */
static mp_obj_t debug_trace(void) {
    mp_obj_t items[] = { MP_STATE_VM(debug_exception), MP_STATE_VM(debug_trace) };
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(debug_trace_obj, debug_trace);

/* off(): nothing stops any more, and nothing is noted */
static mp_obj_t debug_off(void) {
    planpi_debugging = false;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(debug_off_obj, debug_off);

static const mp_rom_map_elem_t debug_table[] = {
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&debug_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_off), MP_ROM_PTR(&debug_off_obj) },
    { MP_ROM_QSTR(MP_QSTR_breaks), MP_ROM_PTR(&debug_breaks_obj) },
    { MP_ROM_QSTR(MP_QSTR_lines), MP_ROM_PTR(&debug_lines_obj) },
    { MP_ROM_QSTR(MP_QSTR_depth), MP_ROM_PTR(&debug_depth_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&debug_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_variables), MP_ROM_PTR(&debug_variables_obj) },
    { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&debug_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace), MP_ROM_PTR(&debug_trace_obj) },
};
static MP_DEFINE_CONST_DICT(debug_globals, debug_table);
const mp_obj_module_t debug_module = { { &mp_type_module }, (mp_obj_dict_t *)&debug_globals };
MP_REGISTER_MODULE(MP_QSTR__debug, debug_module);

MP_REGISTER_ROOT_POINTER(mp_obj_t debug_hook);
MP_REGISTER_ROOT_POINTER(mp_obj_t debug_breaks);
MP_REGISTER_ROOT_POINTER(mp_obj_t debug_exception);
MP_REGISTER_ROOT_POINTER(mp_obj_t debug_trace);
MP_REGISTER_ROOT_POINTER(mp_map_t debug_names);
MP_REGISTER_ROOT_POINTER(mp_map_t debug_lines);
