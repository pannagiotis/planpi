/* Paths. Also part of the program for user mode. */
#include "kernel.h"

/* Appends the parts of path to out, resolving "." and "..". */
static bool add_parts(char *out, const char *path) {
    size_t n = strlen(out);                     /* "" means the root while building */
    while (*path) {
        if (*path == '/') { path++; continue; }
        size_t len = 0;
        while (path[len] && path[len] != '/') if ((uint8_t)path[len++] < ' ') return false;
        if (len == 2 && path[0] == '.' && path[1] == '.') {
            while (n && out[--n] != '/') { }
        } else if (len != 1 || path[0] != '.') {
            if (len >= NAME_CAP || n + 1 + len >= PATH_CAP) return false;
            out[n++] = '/';
            memcpy(out + n, path, len);
            n += len;
        }
        out[n] = 0;
        path += len;
    }
    return true;
}

bool path_join(const char *cwd, const char *path, char out[PATH_CAP]) {
    out[0] = 0;
    if (*path != '/' && !add_parts(out, cwd)) return false;
    if (!add_parts(out, path)) return false;
    if (!out[0]) strlcpy(out, "/", PATH_CAP);
    return true;
}
