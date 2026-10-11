#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
int main(void) {
    volatile int64_t limit_v = 20000000;
    int64_t limit = limit_v;
    unsigned char *composite = calloc(limit + 1, 1);
    for (int64_t a = 2; a * a <= limit; a++)
        if (!composite[a]) for (int64_t b = a * a; b <= limit; b += a) composite[b] = 1;
    int64_t primes = 0;
    for (int64_t i = 2; i <= limit; i++) if (!composite[i]) primes++;
    printf("%lld\n", (long long)primes);
    free(composite);
    return 0;
}
