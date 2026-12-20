#include <stdio.h>
#include <string.h>

enum { NIL, INT, SYM, CONS, PRIM, LAMBDA };

typedef struct Cell {
    int type;
    union {
        long long num;
        struct {
            struct Cell *car, *cdr;
        };
        const char *name;
    };
} Cell;

#define NCELLS 12000

struct Heap {
    unsigned char buf[4096];
    char names[4096];
    Cell cells[NCELLS];
};

struct Heap BUF;
#define cells BUF.cells
#define names BUF.names
static int used;
static int names_used;
static Cell nil_cell = {NIL, {.name = "nil"}};
static Cell *nil = &nil_cell;
static Cell *symbols;
static Cell *global_env;
static Cell *s_quote, *s_if, *s_define, *s_lambda, *s_begin, *s_let, *s_t, *s_cond, *s_else;
static const char *src;
static int pos, len_src;
static int failed;

static Cell *alloc(int type) {
    if (used >= NCELLS) {
        failed = 1;
        return nil;
    }
    Cell *c = &cells[used++];
    c->type = type;
    c->car = c->cdr = nil;
    return c;
}

static Cell *cons(Cell *a, Cell *b) {
    Cell *c = alloc(CONS);
    c->car = a;
    c->cdr = b;
    return c;
}

static Cell *mkint(long long v) {
    Cell *c = alloc(INT);
    c->num = v;
    return c;
}

static Cell *intern(const char *s, int n) {
    for (Cell *p = symbols; p != nil; p = p->cdr)
        if ((int)strlen(p->car->name) == n && memcmp(p->car->name, s, n) == 0) return p->car;
    Cell *sym = alloc(SYM);
    char *dst = names + names_used;
    memcpy(dst, s, n);
    dst[n] = 0;
    names_used += n + 1;
    sym->name = dst;
    symbols = cons(sym, symbols);
    return sym;
}

static void skip(void) {
    while (pos < len_src) {
        char ch = src[pos];
        if (ch == ';') {
            while (pos < len_src && src[pos] != '\n') pos++;
        } else if (ch == ' ' || ch == '\n' || ch == '\t' || ch == '\r') {
            pos++;
        } else {
            break;
        }
    }
}

static Cell *read_expr(void);

static Cell *read_list(void) {
    skip();
    if (pos >= len_src) return nil;
    if (src[pos] == ')') {
        pos++;
        return nil;
    }
    Cell *head = read_expr();
    return cons(head, read_list());
}

static Cell *read_expr(void) {
    skip();
    if (pos >= len_src) return nil;
    char ch = src[pos];
    if (ch == '(') {
        pos++;
        return read_list();
    }
    if (ch == '\'') {
        pos++;
        return cons(s_quote, cons(read_expr(), nil));
    }
    int start = pos;
    while (pos < len_src && src[pos] != ' ' && src[pos] != '\n' && src[pos] != '\t' &&
           src[pos] != '(' && src[pos] != ')' && src[pos] != '\r')
        pos++;
    int n = pos - start;
    int i = 0, neg = 0;
    if (src[start] == '-' && n > 1) {
        neg = 1;
        i = 1;
    }
    long long v = 0;
    int digits = i < n;
    for (; i < n; i++) {
        if (src[start + i] < '0' || src[start + i] > '9') {
            digits = 0;
            break;
        }
        v = v * 10 + (src[start + i] - '0');
    }
    if (digits) return mkint(neg ? -v : v);
    return intern(src + start, n);
}

static void print(Cell *c) {
    switch (c->type) {
    case NIL: printf("()"); break;
    case INT: printf("%lld", c->num); break;
    case SYM: printf("%s", c->name); break;
    case PRIM: printf("#<primitive %s>", c->name); break;
    case LAMBDA: printf("#<lambda>"); break;
    case CONS:
        printf("(");
        for (;;) {
            print(c->car);
            c = c->cdr;
            if (c->type != CONS) break;
            printf(" ");
        }
        if (c != nil) {
            printf(" . ");
            print(c);
        }
        printf(")");
        break;
    }
}

static Cell *lookup(Cell *sym, Cell *env) {
    for (Cell *e = env; e != nil; e = e->cdr)
        for (Cell *b = e->car; b != nil; b = b->cdr)
            if (b->car->car == sym) return b->car;
    return 0;
}

static void define(Cell *sym, Cell *val, Cell *env) {
    env->car = cons(cons(sym, val), env->car);
}

static Cell *eval(Cell *x, Cell *env);

static Cell *evlist(Cell *l, Cell *env) {
    if (l == nil) return nil;
    Cell *h = eval(l->car, env);
    return cons(h, evlist(l->cdr, env));
}

static Cell *apply_prim(const char *op, Cell *a) {
    Cell *x = a->car, *y = a->cdr->car;
    long long r;
    switch (op[0]) {
    case '+': r = 0; for (; a != nil; a = a->cdr) r += a->car->num; return mkint(r);
    case '*': r = 1; for (; a != nil; a = a->cdr) r *= a->car->num; return mkint(r);
    case '-':
        if (a->cdr == nil) return mkint(-x->num);
        r = x->num;
        for (a = a->cdr; a != nil; a = a->cdr) r -= a->car->num;
        return mkint(r);
    case '/': return mkint(y->num ? x->num / y->num : 0);
    case '%': return mkint(y->num ? x->num % y->num : 0);
    case '<': return x->num < y->num ? s_t : nil;
    case '>': return x->num > y->num ? s_t : nil;
    case '=': return (x->type == INT ? x->num == y->num : x == y) ? s_t : nil;
    }
    if (!strcmp(op, "car")) return x->type == CONS ? x->car : nil;
    if (!strcmp(op, "cdr")) return x->type == CONS ? x->cdr : nil;
    if (!strcmp(op, "cons")) return cons(x, y);
    if (!strcmp(op, "list")) return a;
    if (!strcmp(op, "null?")) return x == nil ? s_t : nil;
    if (!strcmp(op, "pair?")) return x->type == CONS ? s_t : nil;
    if (!strcmp(op, "print")) {
        print(x);
        printf("\n");
        return x;
    }
    return nil;
}

static Cell *eval(Cell *x, Cell *env) {
    for (;;) {
        if (failed) return nil;
        if (x->type == INT || x->type == NIL) return x;
        if (x->type == SYM) {
            if (x == s_t) return x;
            Cell *b = lookup(x, env);
            return b ? b->cdr : nil;
        }
        if (x->type != CONS) return x;
        Cell *op = x->car;
        Cell *args = x->cdr;
        if (op == s_quote) return args->car;
        if (op == s_if) {
            x = eval(args->car, env) != nil ? args->cdr->car : args->cdr->cdr->car;
            continue;
        }
        if (op == s_cond) {
            Cell *chosen = 0;
            for (Cell *c = args; c != nil; c = c->cdr)
                if (c->car->car == s_else || eval(c->car->car, env) != nil) {
                    chosen = c->car->cdr->car;
                    break;
                }
            if (!chosen) return nil;
            x = chosen;
            continue;
        }
        if (op == s_define) {
            if (args->car->type == CONS) {
                Cell *lam = alloc(LAMBDA);
                lam->car = cons(args->car->cdr, args->cdr);
                lam->cdr = env;
                define(args->car->car, lam, env);
                return args->car->car;
            }
            define(args->car, eval(args->cdr->car, env), env);
            return args->car;
        }
        if (op == s_lambda) {
            Cell *lam = alloc(LAMBDA);
            lam->car = args;
            lam->cdr = env;
            return lam;
        }
        if (op == s_begin) {
            if (args == nil) return nil;
            for (; args->cdr != nil; args = args->cdr) eval(args->car, env);
            x = args->car;
            continue;
        }
        if (op == s_let) {
            Cell *frame = nil;
            for (Cell *b = args->car; b != nil; b = b->cdr)
                frame = cons(cons(b->car->car, eval(b->car->cdr->car, env)), frame);
            env = cons(frame, env);
            for (args = args->cdr; args->cdr != nil; args = args->cdr) eval(args->car, env);
            x = args->car;
            continue;
        }
        Cell *f = eval(op, env);
        Cell *vals = evlist(args, env);
        if (f->type == PRIM) return apply_prim(f->name, vals);
        if (f->type != LAMBDA) return nil;
        Cell *params = f->car->car;
        Cell *body = f->car->cdr;
        Cell *frame = nil;
        for (; params != nil && vals != nil; params = params->cdr, vals = vals->cdr)
            frame = cons(cons(params->car, vals->car), frame);
        env = cons(frame, f->cdr);
        for (; body->cdr != nil; body = body->cdr) eval(body->car, env);
        x = body->car;
    }
}

static void prim(const char *name) {
    Cell *p = alloc(PRIM);
    p->name = name;
    define(intern(name, strlen(name)), p, global_env);
}

int run(int len) {
    used = 0;
    names_used = 0;
    failed = 0;
    symbols = nil;
    global_env = cons(nil, nil);
    s_quote = intern("quote", 5);
    s_if = intern("if", 2);
    s_define = intern("define", 6);
    s_lambda = intern("lambda", 6);
    s_begin = intern("begin", 5);
    s_let = intern("let", 3);
    s_cond = intern("cond", 4);
    s_else = intern("else", 4);
    s_t = intern("t", 1);
    const char *prims[] = {"+", "-", "*", "/", "%", "<", ">", "=", "car", "cdr", "cons", "list", "null?", "pair?", "print"};
    for (unsigned i = 0; i < sizeof(prims) / sizeof(prims[0]); i++) prim(prims[i]);
    src = (const char *)BUF.buf;
    len_src = len;
    pos = 0;
    int count = 0;
    for (;;) {
        skip();
        if (pos >= len_src) break;
        Cell *e = read_expr();
        Cell *v = eval(e, global_env);
        if (failed) {
            printf("error: out of cells\n");
            break;
        }
        if (!(e->type == CONS && e->car == s_define)) {
            printf("=> ");
            print(v);
            printf("\n");
        }
        count++;
    }
    fflush(stdout);
    return used;
}
