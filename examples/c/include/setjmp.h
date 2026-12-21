#ifndef W2S_SETJMP_H
#define W2S_SETJMP_H
typedef unsigned int jmp_buf[1];
int setjmp(jmp_buf) __attribute__((returns_twice));
_Noreturn void longjmp(jmp_buf, int);
#endif
