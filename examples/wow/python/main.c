#include <string.h>
#include <unistd.h>
#include "py/compile.h"
#include "py/gc.h"
#include "py/runtime.h"
#include "py/stackctrl.h"
#include "py/mphal.h"

#ifndef HEAP_SIZE
#define HEAP_SIZE (64 * 1024)
#endif
#ifndef STACK_SIZE
#define STACK_SIZE (16 * 1024)
#endif
#define SRC_MAX (16 * 1024)

extern unsigned char __heap_base;
int w2s_gc_ready;

static void out(int fd, const char *s, size_t n) {
    while (n > 0) {
        ssize_t k = write(fd, s, n);
        if (k <= 0) {
            return;
        }
        s += k;
        n -= k;
    }
}

void mp_hal_stdout_tx_strn_cooked(const char *str, size_t len) {
    out(1, str, len);
}

void gc_collect(void) {
}

void nlr_jump_fail(void *val) {
    out(1, "fatal: uncaught NLR\n", 20);
    _exit(1);
}

int main(void) {
    char *src = (char *)&__heap_base;
    size_t n = 0;
    ssize_t r;
    while (n < SRC_MAX && (r = read(0, src + n, SRC_MAX - n)) > 0) {
        n += r;
    }
    src[n] = 0;
    int top;
    mp_stack_set_top(&top);
    mp_stack_set_limit(STACK_SIZE - 2048);
    unsigned char *start = (unsigned char *)src + ((n + 16) & ~(size_t)15);
    gc_init(start, start + HEAP_SIZE);
    w2s_gc_ready = 1;
    mp_init();
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_lexer_t *lex = mp_lexer_new_from_str_len(MP_QSTR__lt_stdin_gt_, src, n, 0);
        qstr name = lex->source_name;
        mp_parse_tree_t tree = mp_parse(lex, MP_PARSE_FILE_INPUT);
        mp_obj_t fun = mp_compile(&tree, name, false);
        mp_call_function_0(fun);
        nlr_pop();
    } else {
        mp_obj_print_exception(&mp_plat_print, (mp_obj_t)nlr.ret_val);
    }
    mp_deinit();
    return 0;
}
