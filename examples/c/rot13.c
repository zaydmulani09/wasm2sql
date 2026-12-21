#include <ctype.h>
#include <stdio.h>

int main(void) {
    int c;
    long n = 0;
    while ((c = getchar()) != EOF) {
        if (isalpha(c)) {
            int base = isupper(c) ? 'A' : 'a';
            c = base + (c - base + 13) % 26;
        }
        putchar(c);
        n++;
    }
    printf("[%ld bytes]\n", n);
    return 0;
}
