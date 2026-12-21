#include <stddef.h>
#include <string.h>

#define ARENA 1024

void *gc_alloc(size_t n, unsigned int flags);
void gc_free(void *p);
extern int w2s_gc_ready;

static unsigned char arena[ARENA] __attribute__((aligned(16)));
static size_t arena_used;

static int in_arena(void *p) {
    return (unsigned char *)p >= arena && (unsigned char *)p < arena + ARENA;
}

void *malloc(size_t n) {
    if (w2s_gc_ready) {
        return gc_alloc(n, 0);
    }
    size_t need = ((n + 15) & ~(size_t)15) + 16;
    if (arena_used + need > ARENA) {
        return NULL;
    }
    unsigned char *p = arena + arena_used + 16;
    *(size_t *)(p - 16) = need - 16;
    arena_used += need;
    return p;
}

void free(void *p) {
    if (p && !in_arena(p)) {
        gc_free(p);
    }
}

void *calloc(size_t a, size_t b) {
    void *p = malloc(a * b);
    if (p) {
        memset(p, 0, a * b);
    }
    return p;
}

void *realloc(void *p, size_t n) {
    if (!p) {
        return malloc(n);
    }
    void *q = malloc(n);
    if (q) {
        memcpy(q, p, n);
        free(p);
    }
    return q;
}
