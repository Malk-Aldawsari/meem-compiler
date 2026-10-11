#include <stdio.h>
#include <stdint.h>
int main(void) {
    int64_t sum = 0;
    for (int64_t i = 0; i < 300000000; i++) sum += i % 7 * 3 + i % 3;
    printf("%lld\n", (long long)sum);
    return 0;
}
