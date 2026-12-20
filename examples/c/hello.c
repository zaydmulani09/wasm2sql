#include <stdio.h>

static int is_prime(int n) {
    if (n < 2) return 0;
    for (int d = 2; d * d <= n; d++)
        if (n % d == 0) return 0;
    return 1;
}

int main(void) {
    printf("Hello from C, compiled to WebAssembly, running as one SQL query.\n");
    printf("Primes below 60:");
    for (int i = 0; i < 60; i++)
        if (is_prime(i)) printf(" %d", i);
    printf("\n");
    for (int n = 1; n <= 5; n++) {
        long long f = 1;
        for (int k = 2; k <= n * 4; k++) f *= k;
        printf("%2d! = %lld\n", n * 4, f);
    }
    printf("%-8s|%8s|%#x|%c%c\n", "left", "right", 48879, 'o', 'k');
    return 0;
}
