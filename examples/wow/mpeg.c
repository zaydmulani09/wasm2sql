#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>

#define ARENA (128 * 1024)
#define ROW_MAX 320
#define CHUNK 2048

static struct {
    size_t used;
    uint8_t chunk[CHUNK];
    uint8_t rows[2 * ROW_MAX * 3];
    uint8_t arena[ARENA];
} S;

static void *bump(size_t n) {
    n = (n + 7) & ~(size_t)7;
    if (S.used + n > ARENA)
        return 0;
    void *p = S.arena + S.used;
    S.used += n;
    return p;
}

static void *bump_realloc(void *p, size_t n) {
    void *q = bump(n);
    if (q && p)
        memcpy(q, p, n);
    return q;
}

#define PLM_MALLOC(n) bump(n)
#define PLM_REALLOC(p, n) bump_realloc(p, n)
#define PLM_FREE(p) ((void)(p))
#define PL_MPEG_IMPLEMENTATION
#define PLM_NO_STDIO
#include "vendor/pl_mpeg.h"

static uint8_t clamp8(int n) {
    if (n > 255)
        n = 255;
    else if (n < 0)
        n = 0;
    return (uint8_t)n;
}

static void load(plm_buffer_t *buf, void *user) {
    ssize_t n = read(0, S.chunk, CHUNK);
    if (n > 0)
        plm_buffer_write(buf, S.chunk, (size_t)n);
    else
        plm_buffer_signal_end(buf);
}

static void emit(plm_frame_t *f) {
    int w = f->width, h = f->height;
    int yw = f->y.width, cw = f->cb.width;
    for (int row = 0; row < h / 2; row++) {
        int n = 0;
        for (int half = 0; half < 2; half++) {
            int y_index = (row * 2 + half) * yw;
            int c_index = row * cw;
            for (int col = 0; col < w; col++) {
                int cr = f->cr.data[c_index + (col >> 1)] - 128;
                int cb = f->cb.data[c_index + (col >> 1)] - 128;
                int r = (cr * 104597) >> 16;
                int g = (cb * 25674 + cr * 53278) >> 16;
                int b = (cb * 132201) >> 16;
                int y = ((f->y.data[y_index + col] - 16) * 76309) >> 16;
                S.rows[n++] = clamp8(y + r);
                S.rows[n++] = clamp8(y - g);
                S.rows[n++] = clamp8(y + b);
            }
        }
        write(1, S.rows, n);
    }
}

int main(void) {
    plm_buffer_t *buf = plm_buffer_create_with_capacity(CHUNK * 2);
    plm_buffer_set_load_callback(buf, load, 0);
    plm_video_t *video = plm_video_create_with_buffer(buf, 1);
    if (!plm_video_has_header(video))
        return 1;
    if (plm_video_get_width(video) > ROW_MAX)
        return 2;
    plm_video_set_no_delay(video, 1);
    plm_frame_t *f;
    while ((f = plm_video_decode(video)))
        emit(f);
    return 0;
}
