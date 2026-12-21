#include <setjmp.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static jmp_buf on_error;
static const char *msg;
static const char *p;
static int depth;

static void fail(const char *m) {
    msg = m;
    longjmp(on_error, 1);
}

static long expr(void);

static long atom(void) {
    while (*p == ' ') {
        p++;
    }
    if (*p == '(') {
        p++;
        depth++;
        if (depth > 200) {
            fail("nested too deep");
        }
        long v = expr();
        if (*p != ')') {
            fail("missing )");
        }
        p++;
        depth--;
        return v;
    }
    if (*p == '-') {
        p++;
        return -atom();
    }
    if (*p < '0' || *p > '9') {
        fail("expected a number");
    }
    long v = 0;
    while (*p >= '0' && *p <= '9') {
        v = v * 10 + (*p++ - '0');
    }
    return v;
}

static long term(void) {
    long v = atom();
    for (;;) {
        while (*p == ' ') {
            p++;
        }
        if (*p == '*') {
            p++;
            v *= atom();
        } else if (*p == '/') {
            p++;
            long d = atom();
            if (d == 0) {
                fail("division by zero");
            }
            v /= d;
        } else {
            return v;
        }
    }
}

static long expr(void) {
    long v = term();
    for (;;) {
        while (*p == ' ') {
            p++;
        }
        if (*p == '+') {
            p++;
            v += term();
        } else if (*p == '-') {
            p++;
            v -= term();
        } else {
            return v;
        }
    }
}

int main(void) {
    static char buf[4096];
    int n = 0, r;
    while (n < (int)sizeof(buf) - 1 && (r = read(0, buf + n, sizeof(buf) - 1 - n)) > 0) {
        n += r;
    }
    buf[n] = 0;
    char *line = buf;
    while (*line) {
        char *end = strchr(line, '\n');
        if (end) {
            *end = 0;
        }
        p = line;
        depth = 0;
        if (setjmp(on_error) == 0) {
            long v = expr();
            if (*p) {
                fail("unexpected character");
            }
            printf("%s = %ld\n", line, v);
        } else {
            printf("%s -> error: %s at column %d\n", line, msg, (int)(p - line) + 1);
        }
        if (!end) {
            break;
        }
        line = end + 1;
    }
    return 0;
}
