#include <stdint.h>
#include <unistd.h>
#include "vendor/qrcodegen.h"

#define MAXV 10
#define QUIET 2

char BUF[512];
static uint8_t qr[qrcodegen_BUFFER_LEN_FOR_VERSION(MAXV)];
static uint8_t tmp[qrcodegen_BUFFER_LEN_FOR_VERSION(MAXV)];
static char line[512];

static int light(int size, int x, int y) {
    if (x < 0 || y < 0 || x >= size || y >= size)
        return 1;
    return !qrcodegen_getModule(qr, x, y);
}

static int put(int n, const char *s) {
    while (*s)
        line[n++] = *s++;
    return n;
}

int run(int len) {
    if (len >= (int)sizeof(BUF))
        return -1;
    BUF[len] = 0;
    if (!qrcodegen_encodeText(BUF, tmp, qr, qrcodegen_Ecc_MEDIUM, 1, MAXV, qrcodegen_Mask_AUTO, 1))
        return -1;
    int size = qrcodegen_getSize(qr);
    for (int y = -QUIET; y < size + QUIET; y += 2) {
        int n = 0;
        for (int x = -QUIET; x < size + QUIET; x++) {
            int top = light(size, x, y);
            int bottom = light(size, x, y + 1);
            if (top && bottom)
                n = put(n, "\xe2\x96\x88");
            else if (top)
                n = put(n, "\xe2\x96\x80");
            else if (bottom)
                n = put(n, "\xe2\x96\x84");
            else
                n = put(n, " ");
        }
        line[n++] = '\n';
        write(1, line, n);
    }
    return size;
}
