/* Runs the scripts of a page with QuickJS. A script comes from a stranger. It sees numbers for the nodes of its own
 * page and the functions below, which check them; it can't ask for memory without end, run without end or fill the
 * stack; and all it wants from outside goes to one function of the browser, host(), which decides. The document that
 * scripts know is made of these functions in root/lib/web/page.js. That runs with the scripts and has no more rights
 * than they: nothing is safer or less safe for what is written there. */
#include <string.h>

#include "py/runtime.h"
#include "py/objstr.h"
#include "port.h"
#include "webjs.h"
#include "quickjs.h"

#ifndef PLANPI_HOST
#include <sys/time.h>
int gettimeofday(struct timeval *tv, void *zone) {     /* for Date and for the start of Math.random() */
    (void)zone;
    tv->tv_sec = clock_epoch();
    tv->tv_usec = uptime_ticks() % TIMER_HZ * (1000000 / TIMER_HZ);
    return 0;
}
#endif

enum { JS_MEMORY = 20 << 20, JS_INNER = 24 << 20, JS_INNERS = 60 << 20,     /* for a page; for one inside of another, and all of those */
       JS_STACK = 600 << 10, MOST_FOUND = 20000 };
#ifdef PLANPI_HOST
enum { SECONDS = 8, MOST_WORK = 6, WORKER_STACK = 2 << 20, WORKER_USES = 1 << 20 };         /* the checker makes functions large */
#else
enum { SECONDS = 30,                           /* for one script */
       MOST_WORK = 120,                         /* seconds that one piece of work of a worker may take, all its turns together */
       WORKER_STACK = 256 << 10, WORKER_USES = 192 << 10 };     /* the rest is for functions of the engine that don't look */
#endif

struct chunk { struct chunk *next, *prev; size_t size; };
struct js {
    struct web *w;
    mp_obj_t *host;
    JSRuntime *rt;
    JSContext *ctx;
    JSValue api;                                /* what page.js returned: the functions that the browser calls */
    void *raised;                               /* by Python, inside of a script */
    bool late;                                  /* it took too long */
    int times;                                  /* how often: the third time was the last */
    int deep;                                   /* calls of Python on the stack */
    uint32_t until, looked;                     /* in ticks */
    uint32_t placing;                           /* how long pages were laid out only because this script asked where something is */
    struct chunk *chunks;                       /* all its memory */
    void *spare[24];                            /* by size */
    char *at, *end;
    size_t used;
    struct node **found;
    struct worker *worker;                      /* NULL: these are the scripts of a page */
};

static size_t inners;                           /* what the scripts of all pages inside of others have */
static size_t most_of(const struct js *j) { return j->w->inner ? JS_INNER : JS_MEMORY; }

/* ---- memory: many small pieces, and at the end all of it at once ---- */
static void *take_chunk(struct js *j, size_t size) {
    if (j->used + size > most_of(j) + (most_of(j) >> 2) || (j->w->inner && inners + size > JS_INNERS)) return NULL;
    struct chunk *c = program_heap_alloc(sizeof *c + 8 + size);
    if (!c) return NULL;
    *c = (struct chunk){ .next = j->chunks, .size = size };
    if (c->next) c->next->prev = c;
    j->chunks = c;
    j->used += size;
    if (j->w->inner) inners += size;
    return (char *)(c + 1) + (sizeof(struct chunk) % 8 ? 4 : 0);
}
static void drop_chunk(struct js *j, void *p) {
    struct chunk *c = (struct chunk *)((char *)p - (sizeof(struct chunk) % 8 ? 4 : 0)) - 1;
    if (c->prev) c->prev->next = c->next; else j->chunks = c->next;
    if (c->next) c->next->prev = c->prev;
    j->used -= c->size;
    if (j->w->inner) inners -= c->size;
    program_heap_free(c);
}
enum { HEAD = 8, SMALL = 2048, CHUNK = 64 << 10 };
static int size_class(size_t n, size_t *full) {         /* steps of 16 up to 128, then of 32, 64 ... */
#ifdef PLANPI_HOST
    (void)full; (void)n;
    return -1;                                  /* each on its own, for the checker */
#else
    if (n > SMALL) return -1;
    if (n <= 64) { int i = n ? (n - 1) / 16 : 0; *full = (i + 1) * 16; return i; }
    int up = 25 - __builtin_clz(n - 1);         /* 65-128: 0 */
    size_t step = 16u << up, from = 64u << up;
    int i = (n - from - 1) / step;
    *full = from + (i + 1) * step;
    return 4 + up * 4 + i;
#endif
}
static void *js_get(JSMallocState *s, size_t n) {
    struct js *j = s->opaque;
    if (n > JS_MEMORY || s->malloc_size + n > s->malloc_limit) return NULL;
    size_t full = 0;
    int c = size_class(n, &full);
    char *p;
    if (c < 0) {
        full = (n + 7) & ~(size_t)7;
        if (!(p = take_chunk(j, full + HEAD))) return NULL;
        *(uint32_t *)p = full;
        *(int *)(p + 4) = -1;
    } else if (j->spare[c]) {
        p = (char *)j->spare[c] - HEAD;
        j->spare[c] = *(void **)(p + HEAD);
    } else {
        if ((size_t)(j->end - j->at) < full + HEAD) {
            char *more = take_chunk(j, CHUNK);
            if (!more) return NULL;
            j->at = more;
            j->end = more + CHUNK;
        }
        p = j->at;
        j->at += full + HEAD;
        *(uint32_t *)p = full;
        *(int *)(p + 4) = c;
    }
    s->malloc_count++;
    s->malloc_size += full + HEAD;
    return p + HEAD;
}
static size_t js_size(const void *p) { return p ? *(const uint32_t *)((const char *)p - HEAD) : 0; }
static void js_give(JSMallocState *s, void *p) {
    struct js *j = s->opaque;
    if (!p) return;
    int c = *(int *)((char *)p - 4);
    s->malloc_count--;
    s->malloc_size -= js_size(p) + HEAD;
    if (c < 0) { drop_chunk(j, (char *)p - HEAD); return; }
    *(void **)p = j->spare[c];
    j->spare[c] = p;
}
static void *js_change(JSMallocState *s, void *p, size_t n) {
    if (!p) return n ? js_get(s, n) : NULL;
    if (!n) { js_give(s, p); return NULL; }
    size_t old = js_size(p);
    if (n <= old && (old < 256 || n > old / 2)) return p;
    void *new = js_get(s, n);
    if (!new) return n <= old ? p : NULL;
    memcpy(new, p, old < n ? old : n);
    js_give(s, p);
    return new;
}
static const JSMallocFunctions memory = { js_get, js_give, js_change, js_size };

/* ---- time ---- */
static int pause_worker(struct js *j);
static int too_long(JSRuntime *rt, void *opaque) {      /* 1 ends the script */
    struct js *j = opaque;
    (void)rt;
    if (j->worker) return pause_worker(j);
    if (j->raised || j->late) return 1;
    uint32_t now = uptime_ticks();
    if ((int32_t)(now - j->until) >= 0) { j->late = true; return 1; }
    if (now - j->looked < TIMER_HZ / 10) return 0;
    j->looked = now;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        j->w->work = 1 << 20;
        web_tick(j->w);                         /* looks whether the user wants to stop */
        nlr_pop();
        return 0;
    }
    j->raised = nlr.ret_val;
    return 1;
}

/* ---- the functions of the tree ---- */
static struct js *js_of(JSContext *ctx) { return JS_GetContextOpaque(ctx); }
static JSValue stop(JSContext *ctx) {           /* Python raised something: no script may catch it */
    JSValue v = JS_ThrowInternalError(ctx, "stopped");
    JS_SetUncatchableException(ctx, true);
    return v;
}
/* What a function of web*.c raises: it is out of memory, or the user wants to stop. */
static JSValue failed(JSContext *ctx, void *raised) {
    struct js *j = js_of(ctx);
    j->w->arena = 0;
    mp_const_obj_t type = MP_OBJ_FROM_PTR(((mp_obj_base_t *)raised)->type);
    if (mp_obj_is_subclass_fast(type, MP_OBJ_FROM_PTR(&mp_type_MemoryError))) return JS_ThrowOutOfMemory(ctx);
    if (mp_obj_is_subclass_fast(type, MP_OBJ_FROM_PTR(&mp_type_RuntimeError))) return JS_ThrowRangeError(ctx, "too deep in each other");
    j->raised = raised;
    return stop(ctx);
}

struct arg { struct str s; const char *held; };
static struct node *node_arg(JSContext *ctx, JSValueConst v) {         /* NULL: an exception is there */
    int32_t n;
    struct web *w = js_of(ctx)->w;
    if (JS_ToInt32(ctx, &n, v)) return NULL;
    if (n < 0 || n >= w->node_count) { JS_ThrowRangeError(ctx, "there is no such node"); return NULL; }
    return w->nodes[n];
}
static bool text_arg(JSContext *ctx, JSValueConst v, struct arg *a) {
    size_t n;
    a->held = JS_ToCStringLen(ctx, &n, v);
    a->s = (struct str){ a->held, n };
    return a->held != NULL;
}
static JSValue string(JSContext *ctx, struct str s) { return JS_NewStringLen(ctx, s.p, s.n); }
static JSValue number_of(const struct node *e) { return JS_NewInt32(NULL, e ? e->number : -1); }

enum { F_make, F_text, F_tag, F_kind, F_data, F_up, F_first, F_last, F_next, F_prev, F_put, F_cut, F_get, F_set, F_names, F_html, F_parse, F_find, F_fits, F_box, F_look, F_on, F_clicks,
       F_started, F_copy, F_there, F_host, F_now, F_size, F_root, F_note, F_script, F_count };
static const struct { const char *name; uint8_t args; } functions[F_count] = {
    [F_make] = { "make", 1 }, [F_text] = { "text", 2 }, [F_tag] = { "tag", 1 }, [F_kind] = { "kind", 1 }, [F_data] = { "data", 1 }, [F_up] = { "up", 1 }, [F_first] = { "first", 1 },
    [F_last] = { "last", 1 }, [F_next] = { "next", 1 }, [F_prev] = { "prev", 1 }, [F_put] = { "put", 3 }, [F_cut] = { "cut", 1 }, [F_get] = { "get", 2 }, [F_set] = { "set", 3 },
    [F_names] = { "names", 1 }, [F_html] = { "html", 2 }, [F_parse] = { "parse", 2 }, [F_find] = { "find", 3 }, [F_fits] = { "fits", 2 }, [F_box] = { "box", 1 }, [F_look] = { "look", 2 },
    [F_on] = { "on", 1 }, [F_clicks] = { "clicks", 1 }, [F_started] = { "started", 1 }, [F_copy] = { "copy", 2 }, [F_there] = { "there", 1 }, [F_host] = { "host", 1 }, [F_now] = { "now", 0 },
    [F_size] = { "size", 0 }, [F_root] = { "root", 0 }, [F_note] = { "note", 1 }, [F_script] = { "script", 2 },
};

static JSValue to_js(JSContext *ctx, mp_obj_t v) {
    if (v == mp_const_none) return JS_NULL;
    if (v == mp_const_true || v == mp_const_false) return JS_NewBool(ctx, v == mp_const_true);
    if (mp_obj_is_int(v)) return JS_NewInt32(ctx, mp_obj_get_int_truncated(v));
    mp_buffer_info_t b;
    if (mp_obj_is_str(v)) { size_t n; const char *s = mp_obj_str_get_data(v, &n); return JS_NewStringLen(ctx, s, n); }
    if (mp_get_buffer(v, &b, MP_BUFFER_READ)) return JS_NewArrayBufferCopy(ctx, b.buf, b.len);
    return JS_NULL;
}
static mp_obj_t to_python(JSContext *ctx, JSValueConst v) {     /* may raise */
    if (JS_IsBool(v)) return mp_obj_new_bool(JS_ToBool(ctx, v));
    if (JS_IsNumber(v)) { int32_t n = 0; JS_ToInt32(ctx, &n, v); return mp_obj_new_int(n); }
    if (JS_IsString(v)) {
        size_t n;
        const char *s = JS_ToCStringLen(ctx, &n, v);
        if (!s) return mp_const_none;
        /* half of a pair (\ud83d alone) isn't UTF-8 */
        char *clean = m_new(char, n + 1);
        memcpy(clean, s, n);
        JS_FreeCString(ctx, s);
        for (size_t i = 0; i + 2 < n; i++) if ((uint8_t)clean[i] == 0xED && (uint8_t)clean[i + 1] >= 0xA0) clean[i] = clean[i + 1] = clean[i + 2] = '?';
        mp_obj_t out = mp_obj_new_str(clean, n);
        m_del(char, clean, n + 1);
        return out;
    }
    if (JS_IsObject(v)) {                       /* an ArrayBuffer */
        size_t n;
        uint8_t *p = JS_GetArrayBuffer(ctx, &n, v);
        if (p) return mp_obj_new_bytes(p, n);
        JS_FreeValue(ctx, JS_GetException(ctx));
    }
    return mp_const_none;
}

/* Those that wait for the user or the net. */
static bool waits(mp_obj_t kind) {
    static const char *const all[] = { "alert", "confirm", "prompt", "fetchnow", "module" };
    if (!mp_obj_is_str(kind)) return false;
    for (size_t i = 0; i < sizeof all / sizeof *all; i++) if (!strcmp(mp_obj_str_get_str(kind), all[i])) return true;
    return false;
}

/* host(kind, ...): asks the browser */
static JSValue worker_asks(struct js *j, int argc, JSValueConst *argv);
enum { MOST = 8 };
static JSValue ask_host(JSContext *ctx, int argc, JSValueConst *argv) {
    struct js *j = js_of(ctx);
    if (j->worker) return worker_asks(j, argc, argv);
    mp_obj_t args[MOST], out = mp_const_none;
    if (argc > MOST) argc = MOST;
    if (j->deep > 3) return JS_NULL;
    uint32_t begun = uptime_ticks();
    j->deep++;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        for (int i = 0; i < argc; i++) args[i] = to_python(ctx, argv[i]);
        out = mp_call_function_n_kw(*j->host, argc, 0, args);
        nlr_pop();
        j->deep--;
        if (argc && waits(args[0])) j->until += uptime_ticks() - begun;     /* that isn't its fault */
        return to_js(ctx, out);
    }
    j->deep--;
    j->raised = nlr.ret_val;
    return stop(ctx);
}

static JSValue array_of(JSContext *ctx, struct node **found, int count) {
    JSValue a = JS_NewArray(ctx);
    for (int i = 0; i < count && !JS_IsException(a); i++)
        if (JS_SetPropertyUint32(ctx, a, i, number_of(found[i])) < 0) { JS_FreeValue(ctx, a); return JS_EXCEPTION; }
    return a;
}

/* These may raise; the strings are freed by the one who calls. */
static JSValue on_tree(JSContext *ctx, int f, struct node *e, struct node *other, struct node *third, struct arg *a, struct arg *b, int argc, JSValueConst *argv) {
    struct web *w = js_of(ctx)->w;
    switch (f) {
    case F_make: {
        if (w->node_count >= MAX_NODES) return JS_ThrowRangeError(ctx, "too many elements");
        if (!a->s.n) return number_of(web_make(w, T_template, N_FRAGMENT));
        if (a->s.n > 60) return JS_ThrowSyntaxError(ctx, "this is no name");
        int tag = web_name(w, a->s.p, a->s.n);
        return number_of(web_make(w, tag > 0xFFFF ? T_span : tag, N_NORMAL));
    }
    case F_text: {
        if (w->node_count >= MAX_NODES) return JS_ThrowRangeError(ctx, "too many elements");
        struct node *t = web_make(w, 0, JS_ToBool(ctx, argv[1]) ? N_COMMENT : N_NORMAL);
        web_set_text(w, t, a->s);
        return number_of(t);
    }
    case F_put: {
        const char *wrong = web_put(w, e, other, third);
        if (wrong) return JS_ThrowTypeError(ctx, "%s", wrong);
        return JS_UNDEFINED;
    }
    case F_cut: web_cut(w, e); return JS_UNDEFINED;
    case F_get: {
        int name = web_attribute_name(w, a->s.p, a->s.n);
        const struct str *v = name ? web_attr(e, name) : NULL;
        return v ? string(ctx, *v) : JS_NULL;
    }
    case F_set: {
        if (!a->s.n || a->s.n > 200 || !e->tag) return JS_ThrowSyntaxError(ctx, "this is no name");
        for (int i = 0; i < a->s.n; i++) if ((uint8_t)a->s.p[i] <= ' ' || strchr("\"'<>/=", a->s.p[i])) return JS_ThrowSyntaxError(ctx, "this is no name");
        web_name(w, a->s.p, a->s.n);
        web_set(w, e, web_attribute_name(w, a->s.p, a->s.n), b->held ? &b->s : NULL);
        return JS_UNDEFINED;
    }
    case F_data: if (a->held) { web_set_text(w, e, a->s); return JS_UNDEFINED; } return string(ctx, e->kind == N_COMMENT ? e->note : e->text);
    case F_html: {
        JSValue v = string(ctx, web_html(w, e, JS_ToBool(ctx, argv[1])));
        web_rewind(w);
        return v;
    }
    case F_note:
        if (e->tag != T_template) return JS_NULL;
        if (a->held) { char *to = web_alloc(w, a->s.n + 1); memcpy(to, a->s.p, a->s.n); e->note = (struct str){ to, a->s.n }; return JS_UNDEFINED; }
        return string(ctx, e->note);
    case F_parse: {                             /* it points into the text, so that stays */
        char *to = web_alloc(w, a->s.n + 1);
        memcpy(to, a->s.p, a->s.n);
        int deep = 0;
        for (const struct node *up = e; up; up = up->parent) deep++;
        return number_of(web_parse_part(w, to, a->s.n, deep));
    }
    case F_find: case F_fits: {
        bool all = f == F_find && JS_ToBool(ctx, argv[2]);
        struct js *j = js_of(ctx);
        struct node *one = NULL, **out = &one;
        if (all) out = j->found ? j->found : (j->found = web_alloc(w, MOST_FOUND * sizeof *out));
        int n = web_select(w, a->s, e, f == F_fits ? e : NULL, out, all ? MOST_FOUND : 1);
        JSValue v = n < 0 ? JS_ThrowSyntaxError(ctx, "this is no selector: %s", a->held) : f == F_fits ? JS_NewBool(ctx, n) : all ? array_of(ctx, out, n) : number_of(one);
        web_rewind(w);
        return v;
    }
    case F_box: case F_look: {
        struct js *j = js_of(ctx);
        if (j->placing <= TIMER_HZ) {               /* later ones get what was true a moment ago: some ask after each change */
            uint32_t now = uptime_ticks();
            web_lay_out(w);
            j->placing += uptime_ticks() - now;
        }
        if (f == F_look) {
            char buf[60];
            return string(ctx, web_look(w, e, a->s, buf, sizeof buf));
        }
        JSValue v = JS_NewArray(ctx);
        bool there = e->style && web_on_page(w, e);
        for (int i = 0; i < 5 && !JS_IsException(v); i++) JS_SetPropertyUint32(ctx, v, i, JS_NewInt32(ctx, i == 4 ? w->total : there ? e->box[i] : 0));
        return v;
    }
    case F_on: {
        if (argc < 2) return JS_NewBool(ctx, e->on);
        bool on = JS_ToBool(ctx, argv[1]);
        if (e->on != on) { e->on = on; web_touch(w, e); }
        return JS_UNDEFINED;
    }
    case F_copy: return number_of(web_copy(w, e, JS_ToBool(ctx, argv[1])));
    case F_size: {
        JSValue v = JS_NewArray(ctx);
        JS_SetPropertyUint32(ctx, v, 0, JS_NewInt32(ctx, w->width));
        JS_SetPropertyUint32(ctx, v, 1, JS_NewInt32(ctx, w->height));
        return v;
    }
    }
    return JS_UNDEFINED;
}

static JSValue function(JSContext *ctx, JSValueConst self, int argc, JSValueConst *argv, int f) {
    struct js *j = js_of(ctx);
    struct web *w = j->w;
    (void)self;
    if (argc < functions[f].args) return JS_ThrowTypeError(ctx, "something is missing");
    if (j->raised) return stop(ctx);
    if (f == F_host) return ask_host(ctx, argc, argv);
    if (f == F_now) return JS_NewInt32(ctx, (uint32_t)((uint64_t)uptime_ticks() * 1000 / TIMER_HZ) & 0x3FFFFFFF);
    if (f == F_script) {                        /* script(code, name): not as eval() does it, for what it declares stays */
        size_t n;
        const char *code = JS_ToCStringLen(ctx, &n, argv[0]), *name = code ? JS_ToCString(ctx, argv[1]) : NULL;
        JSValue v = name ? JS_Eval(ctx, code, n, name, JS_EVAL_TYPE_GLOBAL) : JS_EXCEPTION;
        if (name) JS_FreeCString(ctx, name);
        if (code) JS_FreeCString(ctx, code);
        return v;
    }
    if (j->worker) return JS_ThrowTypeError(ctx, "a worker has no page");     /* it isn't given these at all */
    struct node *e = NULL, *other = NULL, *third = NULL;
    if (f != F_make && f != F_text && f != F_size && f != F_root && !(e = node_arg(ctx, argv[0]))) return JS_EXCEPTION;
    switch (f) {                                /* the quick ones, which can't fail */
    case F_tag: return string(ctx, e->kind == N_FRAGMENT || !e->tag ? (struct str){ "", 0 } : w->names[e->tag].s);
    case F_kind: return JS_NewInt32(ctx, e->kind == N_FRAGMENT ? 11 : e->kind == N_COMMENT ? 8 : e->tag ? 1 : 3);
    case F_up: return number_of(e->parent);
    case F_first: return number_of(e->first);
    case F_last: return number_of(e->last);
    case F_next: return number_of(e->next);
    case F_prev: return number_of(e->prev);
    case F_there: return JS_NewBool(ctx, web_on_page(w, e));
    case F_clicks: e->clicks = true; return JS_UNDEFINED;
    case F_started: { bool was = e->started; if (argc > 1) e->started = JS_ToBool(ctx, argv[1]); return JS_NewBool(ctx, was); }
    case F_root: { struct node *all[3] = { w->root, w->head, w->body }; return array_of(ctx, all, 3); }
    case F_names: {
        JSValue v = JS_NewArray(ctx);
        for (int i = 0; i < e->attr_count && !JS_IsException(v); i++) JS_SetPropertyUint32(ctx, v, i, string(ctx, w->names[e->attrs[i].name].s));
        return v;
    }
    }
    if (f == F_put) {
        if (!(other = node_arg(ctx, argv[1]))) return JS_EXCEPTION;
        if (!JS_IsNull(argv[2]) && !(third = node_arg(ctx, argv[2]))) return JS_EXCEPTION;
    }
    struct arg a = { 0 }, b = { 0 };
    int first = f == F_make || f == F_text ? 0 : 1;
    bool wants = f == F_make || f == F_text || f == F_get || f == F_set || f == F_parse || f == F_find || f == F_fits || f == F_look || ((f == F_data || f == F_note) && argc > 1);
    if (wants && !text_arg(ctx, argv[first], &a)) return JS_EXCEPTION;
    if (f == F_set && !JS_IsNull(argv[2]) && !text_arg(ctx, argv[2], &b)) { JS_FreeCString(ctx, a.held); return JS_EXCEPTION; }
    volatile JSValue v = JS_UNDEFINED;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        v = on_tree(ctx, f, e, other, third, &a, &b, argc, argv);
        nlr_pop();
    } else v = failed(ctx, nlr.ret_val);
    if (a.held) JS_FreeCString(ctx, a.held);
    if (b.held) JS_FreeCString(ctx, b.held);
    return v;
}

/* ---- running ---- */
static mp_obj_t text_or_none(const char *p, size_t n) {        /* no memory for it: never mind */
    nlr_buf_t nlr;
    if (nlr_push(&nlr)) return mp_const_none;
    vstr_t v;
    vstr_init(&v, n + 1);
    for (size_t i = 0; i < n; i++) vstr_add_byte(&v, (uint8_t)p[i] < 128 ? p[i] : '?');
    mp_obj_t out = mp_obj_new_str_from_vstr(&v);
    nlr_pop();
    return out;
}
/* The exception of a script as text; -1: there is nothing to tell. */
enum { DESCRIBED = 400 };
static int describe(struct js *j, char buf[DESCRIBED]) {
    JSContext *ctx = j->ctx;
    JSValue e = JS_GetException(ctx);
    if (j->raised) { JS_FreeValue(ctx, e); return -1; }
    if (j->late) { JS_FreeValue(ctx, e); return snprintf(buf, DESCRIBED, "it took too long"); }
    if (JS_IsNull(e)) return snprintf(buf, DESCRIBED, "out of memory");        /* not even enough to say so */
    int n = 0;
    j->until = uptime_ticks() + TIMER_HZ;       /* its text may be a function of the script */
    const char *s = JS_ToCString(ctx, e);
    if (s) { n = snprintf(buf, DESCRIBED, "%s", s); JS_FreeCString(ctx, s); }
    else JS_FreeValue(ctx, JS_GetException(ctx));
    if (n > 250) n = 250;
    if (JS_IsError(ctx, e)) {
        JSValue stack = JS_GetPropertyStr(ctx, e, "stack");
        const char *at = JS_IsString(stack) ? JS_ToCString(ctx, stack) : NULL;
        if (at) { snprintf(buf + n, DESCRIBED - n, "\n%s", at); n = strlen(buf); JS_FreeCString(ctx, at); }
        JS_FreeValue(ctx, stack);
    }
    JS_FreeValue(ctx, e);
    while (n && buf[n - 1] == '\n') n--;
    return j->raised ? -1 : n;
}
static mp_obj_t what_went_wrong(struct js *j) {         /* as a str, or None */
    char buf[DESCRIBED];
    int n = describe(j, buf);
    return n < 0 ? mp_const_none : text_or_none(buf, n);
}

static void begin(struct js *j) {
    JS_UpdateStackTop(j->rt);
    j->late = false;
    j->raised = NULL;
    j->placing = 0;
    j->looked = uptime_ticks();
    j->until = j->looked + SECONDS * TIMER_HZ;
}
/* Promises, and what they have to say. */
static mp_obj_t finish(struct js *j, mp_obj_t out) {
    JSContext *of;
    while (!j->raised && !j->late) {
        int done = JS_ExecutePendingJob(j->rt, &of);
        if (!done) break;
        if (done < 0) { mp_obj_t wrong = what_went_wrong(j); if (out == mp_const_none) out = wrong; }
        if (too_long(j->rt, j)) break;
    }
    if (j->late) j->times++;
    if (j->late && (out == mp_const_none || j->times == 3)) out = j->times < 3 ? text_or_none("it took too long", 16) : text_or_none("it took too long again: no more scripts on this page", 53);
    return out;
}

static char *full_name(JSContext *ctx, const char *base, const char *name, void *opaque) {
    (void)opaque;
    JSValueConst args[3];
    JSValue kind = JS_NewString(ctx, "resolve"), from = JS_NewString(ctx, base), to = JS_NewString(ctx, name);
    args[0] = kind; args[1] = from; args[2] = to;
    JSValue v = ask_host(ctx, 3, args);
    JS_FreeValue(ctx, kind);
    JS_FreeValue(ctx, from);
    JS_FreeValue(ctx, to);
    if (JS_IsException(v)) return NULL;
    const char *s = JS_IsString(v) ? JS_ToCString(ctx, v) : NULL;
    JS_FreeValue(ctx, v);
    if (!s) { JS_ThrowReferenceError(ctx, "no address: %s", name); return NULL; }
    char *out = js_strdup(ctx, s);
    JS_FreeCString(ctx, s);
    return out;
}
static bool tell_address(JSContext *ctx, JSValueConst module, const char *name) {      /* import.meta.url */
    JSValue meta = JS_GetImportMeta(ctx, JS_VALUE_GET_PTR(module));
    if (JS_IsException(meta)) return false;
    JS_DefinePropertyValueStr(ctx, meta, "url", JS_NewString(ctx, name), JS_PROP_C_W_E);
    JS_FreeValue(ctx, meta);
    return true;
}
static JSModuleDef *load(JSContext *ctx, const char *name, void *opaque) {
    (void)opaque;
    JSValueConst args[2];
    JSValue kind = JS_NewString(ctx, "module"), of = JS_NewString(ctx, name);
    args[0] = kind; args[1] = of;
    JSValue v = ask_host(ctx, 2, args);
    JS_FreeValue(ctx, kind);
    JS_FreeValue(ctx, of);
    if (JS_IsException(v)) return NULL;
    size_t n;
    const char *s = JS_IsString(v) ? JS_ToCStringLen(ctx, &n, v) : NULL;
    JS_FreeValue(ctx, v);
    if (!s) { JS_ThrowReferenceError(ctx, "can't be loaded: %s", name); return NULL; }
    JSValue module = JS_Eval(ctx, s, n, name, JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    JS_FreeCString(ctx, s);
    if (JS_IsException(module)) return NULL;
    JSModuleDef *m = JS_VALUE_GET_PTR(module);
    tell_address(ctx, module, name);
    JS_FreeValue(ctx, module);                  /* the context keeps it */
    return m;
}

static void rejected(JSContext *ctx, JSValueConst promise, JSValueConst reason, JS_BOOL handled, void *opaque) {
    struct js *j = opaque;                      /* most are dealt with a moment later: page.js looks then */
    if (JS_IsUndefined(j->api) || j->raised || j->late) return;
    JSValue f = JS_GetPropertyStr(ctx, j->api, "rejected");
    JSValueConst args[3] = { promise, reason, handled ? JS_TRUE : JS_FALSE };
    if (JS_IsFunction(ctx, f)) JS_FreeValue(ctx, JS_Call(ctx, f, JS_UNDEFINED, 3, args));
    JS_FreeValue(ctx, f);
}

static struct js *make(struct web *w, mp_obj_t *host) {         /* NULL: no memory */
    struct js *j = program_heap_alloc(sizeof *j);
    if (!j) return NULL;
    memset(j, 0, sizeof *j);
    w->js = j;
    j->w = w;
    j->host = host;
    j->api = JS_UNDEFINED;
    j->rt = JS_NewRuntime2(&memory, j);
    if (j->rt) {
        JS_SetMemoryLimit(j->rt, most_of(j));
        JS_SetStripInfo(j->rt, JS_STRIP_SOURCE);        /* the text of each function: as much again as the scripts */
        JS_SetGCThreshold(j->rt, 1 << 20);
        JS_SetMaxStackSize(j->rt, JS_STACK);
        JS_SetInterruptHandler(j->rt, too_long, j);
        JS_SetModuleLoaderFunc(j->rt, full_name, load, NULL);
        JS_SetHostPromiseRejectionTracker(j->rt, rejected, j);
        j->ctx = JS_NewContext(j->rt);
    }
    if (!j->ctx) { web_js_close(w); return NULL; }
    JS_SetContextOpaque(j->ctx, j);
    return j;
}
/* Runs what makes a world for scripts, with the functions above; what it returns is api. */
static bool furnish(struct js *j, const char *code, size_t size) {
    JSContext *ctx = j->ctx;
    JSValue tools = JS_NewObject(ctx);
    for (int i = 0; i < F_count; i++) if (!j->worker || i == F_host || i == F_now || i == F_script) JS_SetPropertyStr(ctx, tools, functions[i].name, JS_NewCFunctionMagic(ctx, (JSCFunctionMagic *)function, functions[i].name, functions[i].args, JS_CFUNC_generic_magic, i));
    JSValue f = JS_Eval(ctx, code, size, j->worker ? "worker.js" : "page.js", JS_EVAL_TYPE_GLOBAL);
    bool good = !JS_IsException(f);
    if (good) {
        JSValueConst args[1] = { tools };
        j->api = JS_Call(ctx, f, JS_UNDEFINED, 1, args);
        JS_FreeValue(ctx, f);
        if (JS_IsException(j->api)) { j->api = JS_UNDEFINED; good = false; }
    }
    JS_FreeValue(ctx, tools);
    return good;
}

mp_obj_t web_js_open(struct web *w, mp_obj_t *host, const char *code, size_t size) {
    struct js *j = make(w, host);
    if (!j) return text_or_none("no memory for scripts", 21);
    begin(j);
    return finish(j, furnish(j, code, size) ? mp_const_none : what_went_wrong(j));
}

/* The text of a script, with a 0 after it. Returns its value, which may be an exception. */
static JSValue evaluate(JSContext *ctx, const char *code, size_t size, const char *name, bool module) {
    if (!module) return JS_Eval(ctx, code, size, name, JS_EVAL_TYPE_GLOBAL);
    JSValue v = JS_Eval(ctx, code, size, name, JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    if (JS_IsException(v)) return v;
    tell_address(ctx, v, name);
    return JS_EvalFunction(ctx, v);
}

mp_obj_t web_js_run(struct web *w, const char *code, size_t size, const char *name, int node, bool module) {
    struct js *j = w->js;
    JSContext *ctx = j->ctx;
    if (j->times > 2) return mp_const_none;
    begin(j);
    JSValue current = JS_NewInt32(ctx, node), global = JS_GetGlobalObject(ctx);
    if (!JS_IsUndefined(j->api)) JS_SetPropertyStr(ctx, j->api, "current", module ? JS_NULL : current);
    /* QuickJS wants a 0 after the text */
    char *copy = js_malloc(ctx, size + 1);
    mp_obj_t out = mp_const_none;
    JSValue v = JS_EXCEPTION;
    if (copy) {
        memcpy(copy, code, size);
        copy[size] = 0;
        v = evaluate(ctx, copy, size, name, module);
        js_free(ctx, copy);
    }
    if (JS_IsException(v)) out = what_went_wrong(j);
    else JS_FreeValue(ctx, v);
    JS_FreeValue(ctx, global);
    out = finish(j, out);
    if (!JS_IsUndefined(j->api)) JS_SetPropertyStr(ctx, j->api, "current", JS_NULL);
    return out;
}

/* A mistake of the page while the browser asked it for something else. */
static void tell(struct js *j, mp_obj_t wrong) {
    nlr_buf_t nlr;
    if (wrong == mp_const_none || j->raised) return;
    if (nlr_push(&nlr) == 0) { mp_obj_t say[3] = { mp_obj_new_str("console", 7), mp_obj_new_str("error", 5), wrong }; mp_call_function_n_kw(*j->host, 3, 0, say); nlr_pop(); }
    else j->raised = nlr.ret_val;
}

mp_obj_t web_js_call(struct web *w, const char *what, int count, const mp_obj_t *args) {
    struct js *j = w->js;
    JSContext *ctx = j->ctx;
    enum { MOST = 10 };
    JSValue in[MOST], v = JS_UNDEFINED;
    mp_obj_t out = mp_const_none;
    if (JS_IsUndefined(j->api) || j->times > 2) return out;
    begin(j);
    if (count > MOST) count = MOST;
    for (int i = 0; i < count; i++) in[i] = to_js(ctx, args[i]);
    JSValue f = JS_GetPropertyStr(ctx, j->api, what);
    if (JS_IsFunction(ctx, f)) v = JS_Call(ctx, f, j->api, count, (JSValueConst *)in);
    JS_FreeValue(ctx, f);
    for (int i = 0; i < count; i++) JS_FreeValue(ctx, in[i]);
    if (JS_IsException(v)) {
        tell(j, finish(j, what_went_wrong(j)));
        return mp_const_none;
    }
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) { out = to_python(ctx, v); nlr_pop(); }
    else j->raised = nlr.ret_val;
    JS_FreeValue(ctx, v);
    tell(j, finish(j, mp_const_none));
    return out;
}

/* ---- workers: scripts beside those of the page ----
 * A page goes on while its workers calculate, so they must be stopped in the middle of something and go on later. Each
 * has a stack of its own for that: go() changes to it, and it changes back when its time is over, when it wants
 * something from the browser, and when it is done. Only QuickJS ever runs there. What belongs to Python (its objects,
 * its exceptions, the browser itself) stays on the stack of the program, where its garbage collection looks. */
enum { NOTHING, RUNS, ASKS, WAITS };            /* what it is doing; it asks for something; that isn't there yet */
enum { W_BEGIN, W_SCRIPT, W_CALL };
struct worker {
    void *mine, *theirs;                        /* the stack pointers, of the one that isn't running */
    char *stack;
    int doing, work;
    uint32_t until, spent;                      /* the end of this turn; the ticks that this piece of work has had */
    char *code, *name;                          /* the work: a script, or a function of worker.js */
    size_t size;
    bool module;
    int count;
    JSValue args[10];
    int argc;                                   /* what it asks for */
    JSValueConst *argv;
    JSValue answer;
    int due;                                    /* ms until its next timer; -1: none */
#ifdef PLANPI_HOST
    void *fake;
    const void *bottom;
    size_t room;
#endif
};
#ifdef PLANPI_HOST
void __sanitizer_start_switch_fiber(void **fake, const void *bottom, size_t size);
void __sanitizer_finish_switch_fiber(void *fake, const void **bottom, size_t *size);
#endif

/* Keeps what a function has to leave as it was, and goes on where the other one stopped. */
void web_js_switch(void **from, void *to);
asm(".text\n.global web_js_switch\nweb_js_switch:\n"
#ifdef __x86_64__
    "    push %rbp\n    push %rbx\n    push %r12\n    push %r13\n    push %r14\n    push %r15\n"
    "    mov %rsp, (%rdi)\n    mov %rsi, %rsp\n"
    "    pop %r15\n    pop %r14\n    pop %r13\n    pop %r12\n    pop %rbx\n    pop %rbp\n    ret\n"
#else
    "    mov 4(%esp), %eax\n    mov 8(%esp), %edx\n"
    "    push %ebp\n    push %ebx\n    push %esi\n    push %edi\n"
    "    mov %esp, (%eax)\n    mov %edx, %esp\n"
    "    pop %edi\n    pop %esi\n    pop %ebx\n    pop %ebp\n    ret\n"
#endif
);

static void enter(struct worker *k) {           /* on the program's stack */
#ifdef PLANPI_HOST
    void *fake;
    __sanitizer_start_switch_fiber(&fake, k->stack, WORKER_STACK);
#endif
    web_js_switch(&k->theirs, k->mine);
#ifdef PLANPI_HOST
    __sanitizer_finish_switch_fiber(fake, NULL, NULL);
#endif
}
static void leave(struct worker *k) {           /* on the worker's */
#ifdef PLANPI_HOST
    __sanitizer_start_switch_fiber(&k->fake, k->bottom, k->room);
#endif
    web_js_switch(&k->mine, k->theirs);
#ifdef PLANPI_HOST
    __sanitizer_finish_switch_fiber(k->fake, &k->bottom, &k->room);
#endif
}

/* The engine calls this now and then, wherever it is. */
static int pause_worker(struct js *j) {
    struct worker *k = j->worker;
    if (k->doing != RUNS) return 0;             /* it is the browser that wants something of the engine */
    if (j->late) return 1;
    if ((int32_t)(uptime_ticks() - k->until) < 0) return 0;
    leave(k);
    if (k->spent < MOST_WORK * TIMER_HZ) return 0;
    j->late = true;
    return 1;
}
static JSValue worker_asks(struct js *j, int argc, JSValueConst *argv) {
    struct worker *k = j->worker;
    k->argc = argc;
    k->argv = argv;
    k->doing = ASKS;
    leave(k);
    JSValue out = k->answer;
    k->answer = JS_UNDEFINED;
    return out;
}

static void wrong(struct js *j) {               /* tells the browser about an exception */
    char buf[DESCRIBED];
    int n = describe(j, buf);
    if (n < 0) return;
    JSContext *ctx = j->ctx;
    for (int i = 0; i < n; i++) if ((uint8_t)buf[i] > 127) buf[i] = '?';
    JSValue args[2] = { JS_NewString(ctx, "wrong"), JS_NewStringLen(ctx, buf, n) };
    if (JS_IsException(args[1])) { JS_FreeValue(ctx, JS_GetException(ctx)); args[1] = JS_NULL; }
    JS_FreeValue(ctx, worker_asks(j, 2, (JSValueConst *)args));
    JS_FreeValue(ctx, args[0]);
    JS_FreeValue(ctx, args[1]);
}
static void do_work(struct js *j) {
    struct worker *k = j->worker;
    JSContext *ctx = j->ctx, *of;
    JSValue v = JS_UNDEFINED;
    j->late = false;
    if (k->work == W_BEGIN) { if (!furnish(j, k->code, k->size)) v = JS_EXCEPTION; }
    else if (k->work == W_SCRIPT) v = evaluate(ctx, k->code, k->size, k->name, k->module);
    else {
        JSValue f = JS_GetPropertyStr(ctx, j->api, k->name);
        if (JS_IsFunction(ctx, f)) v = JS_Call(ctx, f, j->api, k->count, (JSValueConst *)k->args);
        JS_FreeValue(ctx, f);
    }
    if (JS_IsException(v)) wrong(j);
    JS_FreeValue(ctx, v);
    for (int i = 0; i < k->count; i++) JS_FreeValue(ctx, k->args[i]);
    k->count = 0;
    js_free(ctx, k->code);
    js_free(ctx, k->name);
    k->code = k->name = NULL;
    while (!j->late) {
        int done = JS_ExecutePendingJob(j->rt, &of);
        if (!done) break;
        if (done < 0) wrong(j);
        if (pause_worker(j)) wrong(j);          /* they may go on without end */
    }
    k->due = -1;
    if (j->late || JS_IsUndefined(j->api)) return;
    JSValue f = JS_GetPropertyStr(ctx, j->api, "due");
    if (JS_IsFunction(ctx, f)) {
        v = JS_Call(ctx, f, j->api, 0, NULL);
        if (JS_IsException(v)) wrong(j); else JS_ToInt32(ctx, &k->due, v);
        JS_FreeValue(ctx, v);
    }
    JS_FreeValue(ctx, f);
}
static struct js *beginning;
static void live(void) {                        /* the first function on its stack */
    struct js *j = beginning;
#ifdef PLANPI_HOST
    __sanitizer_finish_switch_fiber(NULL, &j->worker->bottom, &j->worker->room);
#endif
    for (;;) {
        JS_UpdateStackTop(j->rt);
        do_work(j);
        j->worker->doing = NOTHING;
        leave(j->worker);
    }
}

static struct worker *idle(struct web *w) {     /* may raise, as all from here on */
    struct js *j = w->js;
    if (!j || !j->worker) mp_raise_ValueError(MP_ERROR_TEXT("this is no worker"));
    if (j->worker->doing) mp_raise_ValueError(MP_ERROR_TEXT("it isn't done yet"));
    return j->worker;
}
static void take_code(struct js *j, const char *code, size_t size, const char *name, bool module) {
    struct worker *k = j->worker;
    k->code = js_malloc(j->ctx, size + 1);
    k->name = js_strdup(j->ctx, name);
    if (!k->code || !k->name) {
        JS_FreeValue(j->ctx, JS_GetException(j->ctx));
        js_free(j->ctx, k->code);
        js_free(j->ctx, k->name);
        k->code = k->name = NULL;
        mp_raise_type(&mp_type_MemoryError);
    }
    memcpy(k->code, code, size);
    k->code[size] = 0;
    k->size = size;
    k->module = module;
    k->spent = 0;
    k->doing = RUNS;
}
void web_js_worker(struct web *w, mp_obj_t *host, const char *code, size_t size) {
    struct js *j = make(w, host);
    if (!j) mp_raise_type(&mp_type_MemoryError);
    struct worker *k = take_chunk(j, sizeof *k);
    char *stack = k ? take_chunk(j, WORKER_STACK) : NULL;
    if (!stack) { web_js_close(w); mp_raise_type(&mp_type_MemoryError); }
    memset(k, 0, sizeof *k);
    k->answer = JS_UNDEFINED;
    k->stack = stack;
    void **top = (void **)((uintptr_t)(stack + WORKER_STACK) & ~(uintptr_t)15);
    *--top = NULL;                              /* where live() would return to; and so the stack is as after a call */
    *--top = (void *)live;
    for (int i = 0; i < 6; i++) *--top = NULL;
#ifndef __x86_64__
    top += 2;                                   /* there it is four registers */
#endif
    k->mine = top;
    j->worker = k;
    JS_SetMaxStackSize(j->rt, WORKER_USES);
    k->work = W_BEGIN;
    take_code(j, code, size, "", false);
}
void web_js_begin(struct web *w, const char *code, size_t size, const char *name, bool module) {
    struct worker *k = idle(w);
    k->work = W_SCRIPT;
    take_code(w->js, code, size, name, module);
}
void web_js_begin_call(struct web *w, const char *what, int count, const mp_obj_t *args) {
    struct worker *k = idle(w);
    struct js *j = w->js;
    if (JS_IsUndefined(j->api)) mp_raise_ValueError(MP_ERROR_TEXT("it has no functions"));
    k->work = W_CALL;
    take_code(j, "", 0, what, false);
    for (k->count = 0; k->count < count && k->count < 10; k->count++) {
        JSValue v = to_js(j->ctx, args[k->count]);
        if (JS_IsException(v)) { JS_FreeValue(j->ctx, JS_GetException(j->ctx)); v = JS_NULL; }
        k->args[k->count] = v;
    }
}

/* It asks the browser for something, and here that is done. */
static void serve(struct js *j) {
    struct worker *k = j->worker;
    mp_obj_t args[MOST];
    int n = MIN(k->argc, MOST);
    k->answer = JS_NULL;
    nlr_buf_t nlr;
    if (nlr_push(&nlr)) {                       /* for the script it is as if there were nothing */
        k->doing = RUNS;
        nlr_jump(nlr.ret_val);
    }
    for (int i = 0; i < n; i++) args[i] = to_python(j->ctx, k->argv[i]);
    mp_obj_t out = mp_call_function_n_kw(*j->host, n, 0, args);
    if (out == MP_OBJ_FROM_PTR(&mp_const_ellipsis_obj)) k->doing = WAITS;
    else { k->answer = to_js(j->ctx, out); k->doing = RUNS; }
    nlr_pop();
}
int web_js_go(struct web *w, int ticks, int *due) {
    struct js *j = w->js;
    if (!j || !j->worker) mp_raise_ValueError(MP_ERROR_TEXT("this is no worker"));
    struct worker *k = j->worker;
    uint32_t begun = uptime_ticks();
    k->until = begun + MAX(1, ticks);
    while (k->doing == RUNS) {
        if ((int32_t)(uptime_ticks() - k->until) >= 0) break;
        uint32_t from = uptime_ticks();
        beginning = j;
        enter(k);
        k->spent += uptime_ticks() - from;
        if (k->doing == ASKS) serve(j);
    }
    *due = k->due;
    return k->doing == NOTHING ? 0 : k->doing == WAITS ? 2 : 1;
}
void web_js_answer(struct web *w, mp_obj_t answer) {
    struct js *j = w->js;
    if (!j || !j->worker || j->worker->doing != WAITS) mp_raise_ValueError(MP_ERROR_TEXT("it doesn't wait for anything"));
    j->worker->answer = to_js(j->ctx, answer);
    j->worker->doing = RUNS;
}

void *web_js_raised(struct web *w) {
    struct js *j = w->js;
    void *raised = j ? j->raised : NULL;
    if (j) j->raised = NULL;
    return raised;
}

void web_js_close(struct web *w) {              /* nothing in there needs to be asked: its memory just goes */
    struct js *j = w->js;
    if (!j) return;
    w->js = NULL;
    if (w->inner) inners -= j->used;
    while (j->chunks) { struct chunk *c = j->chunks; j->chunks = c->next; program_heap_free(c); }
    program_heap_free(j);
}
