#pragma once
#include_next <math.h>
static inline long lrint(double x) { return (long)rint(x); }
static inline double fmin(double a, double b) { return a < b ? a : b; }     /* QuickJS has dealt with NaN and -0 */
static inline double fmax(double a, double b) { return a > b ? a : b; }
#undef fabs
static inline double fabs(double x) { return __builtin_fabs(x); }
static inline double hypot(double a, double b) {
    double x = fabs(a), y = fabs(b), m = x > y ? x : y;
    if (isinf(x) || isinf(y)) return INFINITY;
    if (m == 0 || isnan(m)) return x + y;
    x /= m; y /= m;
    return m * sqrt(x * x + y * y);
}
static inline double cbrt(double x) {
    if (x == 0 || !isfinite(x)) return x;
    double r = copysign(pow(fabs(x), 1 / 3.0), x);
    return r - (r * r * r - x) / (3 * r * r);
}
