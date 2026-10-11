#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#define SIZE 2097152
static int64_t *keys, *vals; static unsigned char *used;
static int64_t slot(int64_t key) {
    int64_t r = key * 40503 % SIZE;
    while (used[r] && keys[r] != key) r = (r + 1) % SIZE;
    return r;
}
int main(void) {
    keys = calloc(SIZE, 8); vals = calloc(SIZE, 8); used = calloc(SIZE, 1);
    int64_t count = 0, sum = 0, missing = 0;
    volatile int64_t nv = 1000000; int64_t n = nv;
    for (int64_t i = 0; i < n; i++) {
        int64_t k = i * 7919 % 10000019, r = slot(k);
        if (!used[r]) { used[r] = 1; keys[r] = k; count++; }
        vals[r] = i;
    }
    for (int64_t i = 0; i < n; i++) sum += vals[slot(i * 7919 % 10000019)];
    for (int64_t i = 0; i < n; i++) if (!used[slot(10000019 + i)]) missing++;
    printf("%lld %lld %lld\n", (long long)count, (long long)sum, (long long)missing);
    return 0;
}
