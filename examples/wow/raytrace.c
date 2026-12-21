#include <stdint.h>
#include <unistd.h>

#ifndef W
#define W 160
#endif
#ifndef H
#define H 90
#endif

#define ONE 65536
#define FX(v) ((int32_t)((v) * ONE))

typedef int32_t fx;
typedef struct { fx x, y, z; } vec;
typedef struct { vec c; fx r; vec col; fx refl; } sphere;

static const sphere spheres[] = {
    {{FX(-1.25), FX(0.75), FX(1.0)}, FX(0.75), {FX(0.95), FX(0.25), FX(0.2)}, FX(0.15)},
    {{FX(0.55), FX(1.0), FX(2.2)}, FX(1.0), {FX(0.85), FX(0.85), FX(0.9)}, FX(0.75)},
    {{FX(1.6), FX(0.45), FX(0.3)}, FX(0.45), {FX(0.2), FX(0.55), FX(0.95)}, FX(0.2)},
    {{FX(-0.2), FX(0.3), FX(-0.2)}, FX(0.3), {FX(0.95), FX(0.8), FX(0.2)}, FX(0.1)},
};
#define NS ((int)(sizeof(spheres) / sizeof(spheres[0])))

static const vec light = {FX(-3.0), FX(5.0), FX(-3.0)};
static uint8_t row[W * 3];

static fx mul(fx a, fx b) { return (fx)(((int64_t)a * b) >> 16); }
static fx dvd(fx a, fx b) { return (fx)(((int64_t)a << 16) / b); }
static vec v3(fx x, fx y, fx z) { vec v = {x, y, z}; return v; }
static vec add(vec a, vec b) { return v3(a.x + b.x, a.y + b.y, a.z + b.z); }
static vec sub(vec a, vec b) { return v3(a.x - b.x, a.y - b.y, a.z - b.z); }
static vec scale(vec a, fx s) { return v3(mul(a.x, s), mul(a.y, s), mul(a.z, s)); }
static vec vmul(vec a, vec b) { return v3(mul(a.x, b.x), mul(a.y, b.y), mul(a.z, b.z)); }

static fx dot(vec a, vec b) {
    return (fx)(((int64_t)a.x * b.x + (int64_t)a.y * b.y + (int64_t)a.z * b.z) >> 16);
}

static uint32_t isqrt(uint64_t x) {
    uint64_t r = 0, bit = (uint64_t)1 << 62;
    while (bit > x)
        bit >>= 2;
    while (bit) {
        if (x >= r + bit) {
            x -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
        bit >>= 2;
    }
    return (uint32_t)r;
}

static fx fsqrt(fx a) { return a <= 0 ? 0 : (fx)isqrt((uint64_t)a << 16); }

static fx len(vec a) {
    return (fx)isqrt((uint64_t)((int64_t)a.x * a.x + (int64_t)a.y * a.y + (int64_t)a.z * a.z));
}

static vec norm(vec a) {
    fx l = len(a);
    return l ? v3(dvd(a.x, l), dvd(a.y, l), dvd(a.z, l)) : a;
}

static fx hit_sphere(const sphere *s, vec o, vec d) {
    vec oc = sub(o, s->c);
    fx b = dot(oc, d);
    fx c = dot(oc, oc) - mul(s->r, s->r);
    fx disc = mul(b, b) - c;
    if (disc < 0)
        return -1;
    fx q = fsqrt(disc);
    fx t = -b - q;
    if (t > FX(0.002))
        return t;
    t = -b + q;
    return t > FX(0.002) ? t : -1;
}

static int closest(vec o, vec d, fx *tout) {
    int best = -1;
    fx bt = FX(1000);
    for (int i = 0; i < NS; i++) {
        fx t = hit_sphere(&spheres[i], o, d);
        if (t > 0 && t < bt) {
            bt = t;
            best = i;
        }
    }
    if (d.y < -FX(0.004)) {
        fx t = dvd(-o.y, d.y);
        if (t > FX(0.002) && t < bt) {
            bt = t;
            best = NS;
        }
    }
    *tout = bt;
    return best;
}

static int shadowed(vec p, vec l, fx dist) {
    for (int i = 0; i < NS; i++) {
        fx t = hit_sphere(&spheres[i], p, l);
        if (t > 0 && t < dist)
            return 1;
    }
    return 0;
}

static fx pw16(fx a) {
    a = mul(a, a);
    a = mul(a, a);
    a = mul(a, a);
    return mul(a, a);
}

static vec sky(vec d) {
    fx t = d.y > 0 ? d.y : 0;
    return add(scale(v3(FX(0.95), FX(0.85), FX(0.75)), ONE - t), scale(v3(FX(0.35), FX(0.55), FX(0.95)), t));
}

static vec trace(vec o, vec d, int depth) {
    fx t;
    int id = closest(o, d, &t);
    if (id < 0)
        return sky(d);
    vec p = add(o, scale(d, t));
    vec n, base;
    fx refl;
    if (id == NS) {
        n = v3(0, ONE, 0);
        int check = ((p.x >> 16) + (p.z >> 16)) & 1;
        base = check ? v3(FX(0.9), FX(0.9), FX(0.88)) : v3(FX(0.18), FX(0.2), FX(0.24));
        refl = FX(0.25);
    } else {
        n = norm(sub(p, spheres[id].c));
        base = spheres[id].col;
        refl = spheres[id].refl;
    }
    p = add(p, scale(n, FX(0.004)));
    vec tl = sub(light, p);
    fx ldist = len(tl);
    vec l = norm(tl);
    fx diff = dot(n, l);
    if (diff < 0)
        diff = 0;
    fx spec = 0;
    if (diff > 0 && shadowed(p, l, ldist)) {
        diff = 0;
    } else if (diff > 0) {
        vec h = norm(sub(l, d));
        fx s = dot(n, h);
        spec = s > 0 ? mul(pw16(s), pw16(s)) : 0;
    }
    fx amb = FX(0.12);
    vec col = add(scale(base, amb + mul(diff, FX(0.88))), v3(spec, spec, spec));
    if (id == NS) {
        fx fade = dvd(ONE, ONE + mul(t, FX(0.12)));
        col = add(scale(col, fade), scale(sky(d), ONE - fade));
    }
    if (depth < 2 && refl > 0) {
        vec r = sub(d, scale(n, 2 * dot(d, n)));
        vec rc = trace(p, norm(r), depth + 1);
        col = add(scale(col, ONE - refl), scale(id == NS ? rc : vmul(rc, base), refl));
    }
    return col;
}

static uint8_t to8(fx c) {
    if (c < 0)
        c = 0;
    if (c > ONE - 1)
        c = ONE - 1;
    return (uint8_t)((c * 255) >> 16);
}

static int put_num(char *s, int n, int v) {
    char t[12];
    int k = 0;
    do {
        t[k++] = (char)('0' + v % 10);
        v /= 10;
    } while (v);
    while (k)
        s[n++] = t[--k];
    return n;
}

int main(void) {
    char hdr[32];
    int n = 0;
    hdr[n++] = 'P';
    hdr[n++] = '6';
    hdr[n++] = '\n';
    n = put_num(hdr, n, W);
    hdr[n++] = ' ';
    n = put_num(hdr, n, H);
    hdr[n++] = '\n';
    n = put_num(hdr, n, 255);
    hdr[n++] = '\n';
    write(1, hdr, n);
    vec eye = v3(0, FX(1.35), FX(-4.2));
    fx sx = dvd(FX(2.0), H * ONE);
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            fx dx = mul((2 * x + 1 - W) * (ONE / 2), sx);
            fx dy = mul((H - 2 * y - 1) * (ONE / 2), sx) - FX(0.18);
            vec d = norm(v3(mul(dx, FX(0.62)), mul(dy, FX(0.62)), ONE));
            vec c = trace(eye, d, 0);
            row[3 * x] = to8(c.x);
            row[3 * x + 1] = to8(c.y);
            row[3 * x + 2] = to8(c.z);
        }
        write(1, row, sizeof(row));
    }
    return 0;
}
