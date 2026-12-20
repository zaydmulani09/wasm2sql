typedef unsigned long long u64;
typedef long long i64;
typedef unsigned int u32;
typedef int i32;

#define EXPORT(name) __attribute__((export_name(#name)))

static u64 b64(double x) {
    union { double d; u64 u; } v;
    v.d = x;
    return v.u;
}

static double f64(u64 u) {
    union { double d; u64 u; } v;
    v.u = u;
    return v.d;
}

static u32 b32(float x) {
    union { float f; u32 u; } v;
    v.f = x;
    return v.u;
}

static float f32(u32 u) {
    union { float f; u32 u; } v;
    v.u = u;
    return v.f;
}

#define S64 0x8000000000000000ULL
#define INF64 0x7FF0000000000000ULL
#define QNAN64 0x7FF8000000000000ULL
#define S32 0x80000000U
#define INF32 0x7F800000U
#define QNAN32 0x7FC00000U

static int nan64(u64 b) { return (b & ~S64) > INF64; }
static int nan32(u32 b) { return (b & ~S32) > INF32; }

static int cmp64(u64 a, u64 b) {
    if (nan64(a) || nan64(b)) return 2;
    if (((a | b) & ~S64) == 0) return 0;
    if (a == b) return 0;
    i64 ka = (a & S64) ? -(i64)(a & ~S64) : (i64)a;
    i64 kb = (b & S64) ? -(i64)(b & ~S64) : (i64)b;
    return ka < kb ? -1 : 1;
}

static int cmp32(u32 a, u32 b) {
    if (nan32(a) || nan32(b)) return 2;
    if (((a | b) & ~S32) == 0) return 0;
    if (a == b) return 0;
    i64 ka = (a & S32) ? -(i64)(a & ~S32) : (i64)a;
    i64 kb = (b & S32) ? -(i64)(b & ~S32) : (i64)b;
    return ka < kb ? -1 : 1;
}

EXPORT(w2s_f64_eq) i32 f64_eq(double a, double b) { return cmp64(b64(a), b64(b)) == 0; }
EXPORT(w2s_f64_ne) i32 f64_ne(double a, double b) { return cmp64(b64(a), b64(b)) != 0; }
EXPORT(w2s_f64_lt) i32 f64_lt(double a, double b) { return cmp64(b64(a), b64(b)) == -1; }
EXPORT(w2s_f64_gt) i32 f64_gt(double a, double b) { return cmp64(b64(a), b64(b)) == 1; }
EXPORT(w2s_f64_le) i32 f64_le(double a, double b) { int c = cmp64(b64(a), b64(b)); return c == -1 || c == 0; }
EXPORT(w2s_f64_ge) i32 f64_ge(double a, double b) { int c = cmp64(b64(a), b64(b)); return c == 1 || c == 0; }
EXPORT(w2s_f32_eq) i32 f32_eq(float a, float b) { return cmp32(b32(a), b32(b)) == 0; }
EXPORT(w2s_f32_ne) i32 f32_ne(float a, float b) { return cmp32(b32(a), b32(b)) != 0; }
EXPORT(w2s_f32_lt) i32 f32_lt(float a, float b) { return cmp32(b32(a), b32(b)) == -1; }
EXPORT(w2s_f32_gt) i32 f32_gt(float a, float b) { return cmp32(b32(a), b32(b)) == 1; }
EXPORT(w2s_f32_le) i32 f32_le(float a, float b) { int c = cmp32(b32(a), b32(b)); return c == -1 || c == 0; }
EXPORT(w2s_f32_ge) i32 f32_ge(float a, float b) { int c = cmp32(b32(a), b32(b)); return c == 1 || c == 0; }

EXPORT(w2s_f64_min) double f64_min(double x, double y) {
    u64 a = b64(x), b = b64(y);
    if (nan64(a) || nan64(b)) return f64(QNAN64);
    int c = cmp64(a, b);
    if (c == 0) return f64(a | b);
    return c < 0 ? x : y;
}

EXPORT(w2s_f64_max) double f64_max(double x, double y) {
    u64 a = b64(x), b = b64(y);
    if (nan64(a) || nan64(b)) return f64(QNAN64);
    int c = cmp64(a, b);
    if (c == 0) return f64(a & b);
    return c > 0 ? x : y;
}

EXPORT(w2s_f32_min) float f32_min(float x, float y) {
    u32 a = b32(x), b = b32(y);
    if (nan32(a) || nan32(b)) return f32(QNAN32);
    int c = cmp32(a, b);
    if (c == 0) return f32(a | b);
    return c < 0 ? x : y;
}

EXPORT(w2s_f32_max) float f32_max(float x, float y) {
    u32 a = b32(x), b = b32(y);
    if (nan32(a) || nan32(b)) return f32(QNAN32);
    int c = cmp32(a, b);
    if (c == 0) return f32(a & b);
    return c > 0 ? x : y;
}

static u64 round64(u64 b, int mode) {
    u64 a = b & ~S64;
    if (a > INF64) return b | 0x0008000000000000ULL;
    int e = (int)(a >> 52);
    if (e >= 1075) return b;
    u64 sign = b & S64;
    if (e < 1023) {
        if (a == 0) return b;
        if (mode == 0) return sign;
        if (mode == 1) return sign ? (S64 | 0x3FF0000000000000ULL) : 0;
        if (mode == 2) return sign ? S64 : 0x3FF0000000000000ULL;
        return a > 0x3FE0000000000000ULL ? (sign | 0x3FF0000000000000ULL) : sign;
    }
    int fb = 1075 - e;
    u64 mask = (1ULL << fb) - 1;
    u64 rem = b & mask;
    if (!rem) return b;
    u64 tr = b & ~mask;
    u64 unit = 1ULL << fb;
    if (mode == 0) return tr;
    if (mode == 1) return sign ? tr + unit : tr;
    if (mode == 2) return sign ? tr : tr + unit;
    u64 half = unit >> 1;
    if (rem > half || (rem == half && (tr & unit))) return tr + unit;
    return tr;
}

static u32 round32(u32 b, int mode) {
    u32 a = b & ~S32;
    if (a > INF32) return b | 0x00400000U;
    int e = (int)(a >> 23);
    if (e >= 150) return b;
    u32 sign = b & S32;
    if (e < 127) {
        if (a == 0) return b;
        if (mode == 0) return sign;
        if (mode == 1) return sign ? (S32 | 0x3F800000U) : 0;
        if (mode == 2) return sign ? S32 : 0x3F800000U;
        return a > 0x3F000000U ? (sign | 0x3F800000U) : sign;
    }
    int fb = 150 - e;
    u32 mask = (1U << fb) - 1;
    u32 rem = b & mask;
    if (!rem) return b;
    u32 tr = b & ~mask;
    u32 unit = 1U << fb;
    if (mode == 0) return tr;
    if (mode == 1) return sign ? tr + unit : tr;
    if (mode == 2) return sign ? tr : tr + unit;
    u32 half = unit >> 1;
    if (rem > half || (rem == half && (tr & unit))) return tr + unit;
    return tr;
}

EXPORT(w2s_f64_trunc) double f64_trunc(double x) { return f64(round64(b64(x), 0)); }
EXPORT(w2s_f64_floor) double f64_floor(double x) { return f64(round64(b64(x), 1)); }
EXPORT(w2s_f64_ceil) double f64_ceil(double x) { return f64(round64(b64(x), 2)); }
EXPORT(w2s_f64_nearest) double f64_nearest(double x) { return f64(round64(b64(x), 3)); }
EXPORT(w2s_f32_trunc) float f32_trunc(float x) { return f32(round32(b32(x), 0)); }
EXPORT(w2s_f32_floor) float f32_floor(float x) { return f32(round32(b32(x), 1)); }
EXPORT(w2s_f32_ceil) float f32_ceil(float x) { return f32(round32(b32(x), 2)); }
EXPORT(w2s_f32_nearest) float f32_nearest(float x) { return f32(round32(b32(x), 3)); }

static inline __attribute__((always_inline)) u64 isqrt_bits(u64 m, int pairs, int shift, u64 *remout) {
    u64 root = 0, rem = 0;
    for (int j = pairs - 1; j >= 0; j--) {
        int hi = 2 * j + 1 - shift, lo = 2 * j - shift;
        u64 b1 = hi >= 0 ? (m >> hi) & 1 : 0;
        u64 b0 = lo >= 0 ? (m >> lo) & 1 : 0;
        rem = (rem << 2) | (b1 << 1) | b0;
        u64 trial = (root << 2) | 1;
        if (rem >= trial) {
            rem -= trial;
            root = (root << 1) | 1;
        } else {
            root <<= 1;
        }
    }
    *remout = rem;
    return root;
}

EXPORT(w2s_f64_sqrt) double f64_sqrt(double x) {
    u64 b = b64(x);
    u64 a = b & ~S64;
    if (a > INF64) return f64(b | 0x0008000000000000ULL);
    if (a == 0) return x;
    if (b & S64) return f64(QNAN64);
    if (a == INF64) return x;
    int e = (int)(a >> 52);
    u64 m = a & ((1ULL << 52) - 1);
    if (e == 0) {
        e = 1;
        while (!(m & (1ULL << 52))) {
            m <<= 1;
            e--;
        }
    } else {
        m |= 1ULL << 52;
    }
    e -= 1023;
    if (e & 1) {
        m <<= 1;
        e -= 1;
    }
    u64 rem;
    u64 r = isqrt_bits(m, 54, 54, &rem);
    u64 mant = r >> 1;
    if ((r & 1) && (rem != 0 || (mant & 1))) mant++;
    int be = e / 2 + 1023;
    if (mant >> 53) {
        mant >>= 1;
        be++;
    }
    return f64(((u64)be << 52) | (mant & ((1ULL << 52) - 1)));
}

EXPORT(w2s_f32_sqrt) float f32_sqrt(float x) {
    u32 b = b32(x);
    u32 a = b & ~S32;
    if (a > INF32) return f32(b | 0x00400000U);
    if (a == 0) return x;
    if (b & S32) return f32(QNAN32);
    if (a == INF32) return x;
    int e = (int)(a >> 23);
    u64 m = a & ((1U << 23) - 1);
    if (e == 0) {
        e = 1;
        while (!(m & (1U << 23))) {
            m <<= 1;
            e--;
        }
    } else {
        m |= 1U << 23;
    }
    e -= 127;
    if (e & 1) {
        m <<= 1;
        e -= 1;
    }
    u64 rem;
    u64 r = isqrt_bits(m, 25, 25, &rem);
    u64 mant = r >> 1;
    if ((r & 1) && (rem != 0 || (mant & 1))) mant++;
    int be = e / 2 + 127;
    if (mant >> 24) {
        mant >>= 1;
        be++;
    }
    return f32(((u32)be << 23) | (u32)(mant & ((1U << 23) - 1)));
}

static u64 u64_to_f64(u64 x) {
    if (!x) return 0;
    int e = 63 - __builtin_clzll(x);
    if (e <= 52) return ((u64)(e + 1023) << 52) | ((x << (52 - e)) & ((1ULL << 52) - 1));
    int sh = e - 52;
    u64 mant = x >> sh;
    u64 rem = x & ((1ULL << sh) - 1);
    u64 half = 1ULL << (sh - 1);
    if (rem > half || (rem == half && (mant & 1))) mant++;
    if (mant >> 53) {
        mant >>= 1;
        e++;
    }
    return ((u64)(e + 1023) << 52) | (mant & ((1ULL << 52) - 1));
}

static u32 u64_to_f32(u64 x) {
    if (!x) return 0;
    int e = 63 - __builtin_clzll(x);
    if (e <= 23) return ((u32)(e + 127) << 23) | (u32)((x << (23 - e)) & ((1U << 23) - 1));
    int sh = e - 23;
    u64 mant = x >> sh;
    u64 rem = x & ((1ULL << sh) - 1);
    u64 half = 1ULL << (sh - 1);
    if (rem > half || (rem == half && (mant & 1))) mant++;
    if (mant >> 24) {
        mant >>= 1;
        e++;
    }
    return ((u32)(e + 127) << 23) | (u32)(mant & ((1U << 23) - 1));
}

EXPORT(w2s_f64_convert_i64_u) double cvt_d_ul(u64 x) { return f64(u64_to_f64(x)); }
EXPORT(w2s_f64_convert_i64_s) double cvt_d_l(i64 x) { return f64(x < 0 ? (S64 | u64_to_f64(-(u64)x)) : u64_to_f64((u64)x)); }
EXPORT(w2s_f64_convert_i32_u) double cvt_d_ui(u32 x) { return f64(u64_to_f64(x)); }
EXPORT(w2s_f64_convert_i32_s) double cvt_d_i(i32 x) { return f64(x < 0 ? (S64 | u64_to_f64(-(i64)x)) : u64_to_f64((u64)x)); }
EXPORT(w2s_f32_convert_i64_u) float cvt_f_ul(u64 x) { return f32(u64_to_f32(x)); }
EXPORT(w2s_f32_convert_i64_s) float cvt_f_l(i64 x) { return f32(x < 0 ? (S32 | u64_to_f32(-(u64)x)) : u64_to_f32((u64)x)); }
EXPORT(w2s_f32_convert_i32_u) float cvt_f_ui(u32 x) { return f32(u64_to_f32(x)); }
EXPORT(w2s_f32_convert_i32_s) float cvt_f_i(i32 x) { return f32(x < 0 ? (S32 | u64_to_f32(-(i64)x)) : u64_to_f32((u64)x)); }

static u64 mag64(u64 b) {
    u64 a = b & ~S64;
    int e = (int)(a >> 52);
    if (e < 1023) return 0;
    if (e >= 1023 + 64) return ~0ULL;
    u64 m = (a & ((1ULL << 52) - 1)) | (1ULL << 52);
    int sh = e - 1075;
    return sh >= 0 ? m << sh : m >> -sh;
}

static u64 to_bits64(u32 b) {
    u64 a = b & ~S32;
    u64 sign = (u64)(b & S32) << 32;
    if (a > INF32) return sign | QNAN64;
    if (a == INF32) return sign | INF64;
    if (a == 0) return sign;
    int e = (int)(a >> 23);
    u64 m = a & ((1U << 23) - 1);
    if (e == 0) {
        e = 1;
        while (!(m & (1U << 23))) {
            m <<= 1;
            e--;
        }
        m &= (1U << 23) - 1;
    }
    return sign | ((u64)(e - 127 + 1023) << 52) | (m << 29);
}

static i64 trunc_any(u64 b, int is_signed, int bits, int sat) {
    if (nan64(b)) {
        if (sat) return 0;
        __builtin_trap();
    }
    u64 mag = mag64(b);
    int neg = (b & S64) != 0;
    if (is_signed) {
        u64 lim = 1ULL << (bits - 1);
        if (neg) {
            if (mag > lim) {
                if (sat) return -(i64)(lim - 1) - 1;
                __builtin_trap();
            }
            return -(i64)mag;
        }
        if (mag >= lim) {
            if (sat) return (i64)(lim - 1);
            __builtin_trap();
        }
        return (i64)mag;
    }
    if (neg) {
        if (mag != 0) {
            if (sat) return 0;
            __builtin_trap();
        }
        return 0;
    }
    if (bits == 32 && mag > 0xFFFFFFFFULL) {
        if (sat) return 0xFFFFFFFFLL;
        __builtin_trap();
    }
    if (bits == 64 && (b & ~S64) >= 0x43F0000000000000ULL) {
        if (sat) return -1;
        __builtin_trap();
    }
    return (i64)mag;
}

EXPORT(w2s_i32_trunc_f64_s) i32 t1(double x) { return (i32)trunc_any(b64(x), 1, 32, 0); }
EXPORT(w2s_i32_trunc_f64_u) u32 t2(double x) { return (u32)trunc_any(b64(x), 0, 32, 0); }
EXPORT(w2s_i64_trunc_f64_s) i64 t3(double x) { return trunc_any(b64(x), 1, 64, 0); }
EXPORT(w2s_i64_trunc_f64_u) i64 t4(double x) { return trunc_any(b64(x), 0, 64, 0); }
EXPORT(w2s_i32_trunc_f32_s) i32 t5(float x) { return (i32)trunc_any(to_bits64(b32(x)), 1, 32, 0); }
EXPORT(w2s_i32_trunc_f32_u) u32 t6(float x) { return (u32)trunc_any(to_bits64(b32(x)), 0, 32, 0); }
EXPORT(w2s_i64_trunc_f32_s) i64 t7(float x) { return trunc_any(to_bits64(b32(x)), 1, 64, 0); }
EXPORT(w2s_i64_trunc_f32_u) i64 t8(float x) { return trunc_any(to_bits64(b32(x)), 0, 64, 0); }
EXPORT(w2s_i32_trunc_sat_f64_s) i32 s1(double x) { return (i32)trunc_any(b64(x), 1, 32, 1); }
EXPORT(w2s_i32_trunc_sat_f64_u) u32 s2(double x) { return (u32)trunc_any(b64(x), 0, 32, 1); }
EXPORT(w2s_i64_trunc_sat_f64_s) i64 s3(double x) { return trunc_any(b64(x), 1, 64, 1); }
EXPORT(w2s_i64_trunc_sat_f64_u) i64 s4(double x) { return trunc_any(b64(x), 0, 64, 1); }
EXPORT(w2s_i32_trunc_sat_f32_s) i32 s5(float x) { return (i32)trunc_any(to_bits64(b32(x)), 1, 32, 1); }
EXPORT(w2s_i32_trunc_sat_f32_u) u32 s6(float x) { return (u32)trunc_any(to_bits64(b32(x)), 0, 32, 1); }
EXPORT(w2s_i64_trunc_sat_f32_s) i64 s7(float x) { return trunc_any(to_bits64(b32(x)), 1, 64, 1); }
EXPORT(w2s_i64_trunc_sat_f32_u) i64 s8(float x) { return trunc_any(to_bits64(b32(x)), 0, 64, 1); }
