#pragma once
typedef float float_t;
typedef double double_t;
#define FLT_EVAL_METHOD 0
#define NAN __builtin_nan("")
#define INFINITY __builtin_inf()
#define HUGE_VAL __builtin_huge_val()
#define M_PI 3.14159265358979323846
#define M_E 2.7182818284590452354
#define M_PI_2 1.57079632679489661923
#define M_PI_4 0.78539816339744830962
#define M_LN2 0.69314718055994530942
enum { FP_NAN, FP_INFINITE, FP_ZERO, FP_SUBNORMAL, FP_NORMAL };
#define isnan(x) __builtin_isnan(x)
#define isinf(x) __builtin_isinf(x)
#define isfinite(x) __builtin_isfinite(x)
#define isnormal(x) __builtin_isnormal(x)
#define signbit(x) __builtin_signbit(x)
#define fpclassify(x) __builtin_fpclassify(FP_NAN, FP_INFINITE, FP_NORMAL, FP_SUBNORMAL, FP_ZERO, x)
#define fabs(x) __builtin_fabs(x)
#define fabsf(x) __builtin_fabsf(x)
#define nan(s) __builtin_nan(s)
int __signbitd(double);
int __fpclassifyd(double);
double acos(double), acosh(double), asin(double), asinh(double), atan(double), atan2(double, double), atanh(double);
double ceil(double), copysign(double, double), cos(double), cosh(double), erf(double), erfc(double), exp(double);
double expm1(double), floor(double), fmod(double, double), frexp(double, int *), ldexp(double, int), lgamma(double);
double log(double), log10(double), log1p(double), log2(double), modf(double, double *), nearbyint(double);
double pow(double, double), rint(double), round(double), scalbn(double, int), sin(double), sinh(double), sqrt(double);
double tan(double), tanh(double), tgamma(double), trunc(double), lgamma_r(double, int *);
