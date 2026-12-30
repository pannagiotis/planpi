/* Scripts of pages, run by QuickJS: webjs.c. Nothing here raises: what a script or a call of Python raised is told
 * by web_js_raised(), once nothing of QuickJS is on the stack any more. The kernel itself can't run scripts: only
 * programs in user mode can, so it has these functions from src/noscripts.c and no QuickJS in it. */
#pragma once
#include "py/obj.h"
#include "web.h"

mp_obj_t web_js_open(struct web *w, mp_obj_t *host, const char *code, size_t size);       /* None, or what is wrong as a str */
mp_obj_t web_js_run(struct web *w, const char *code, size_t size, const char *name, int node, bool module);
mp_obj_t web_js_call(struct web *w, const char *what, int count, const mp_obj_t *args);
/* Those of a worker, which can stop in the middle. These raise. */
void web_js_worker(struct web *w, mp_obj_t *host, const char *code, size_t size);
void web_js_begin(struct web *w, const char *code, size_t size, const char *name, bool module);
void web_js_begin_call(struct web *w, const char *what, int count, const mp_obj_t *args);
int web_js_go(struct web *w, int ticks, int *due);         /* 0: it is done, 1: there is more to do, 2: it waits for an answer */
void web_js_answer(struct web *w, mp_obj_t answer);
void *web_js_raised(struct web *w);     /* an exception of Python to raise now, or NULL */
void web_js_close(struct web *w);
void web_lay_out(struct web *w);        /* modweb.c: places everything, if it isn't. May raise. */
