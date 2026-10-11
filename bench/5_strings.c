#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static size_t utf8_len(const char *s) { size_t n = 0; for (; *s; s++) if ((*s & 0xC0) != 0x80) n++; return n; }
int main(void) {
    size_t cap = 64, len = 0;
    char *text = malloc(cap);
    text[0] = '0'; text[1] = 0; len = 1;
    char piece[64];
    for (int i = 0; i < 400000; i++) {
        int n = snprintf(piece, sizeof piece, "كلمة%d ", i % 1000);
        if (len + n + 1 > cap) { while (len + n + 1 > cap) cap *= 2; text = realloc(text, cap); }
        memcpy(text + len, piece, n + 1); len += n;
    }
    printf("%zu\n", utf8_len(text));
    long count = 0;
    const char *needle = "كلمة77 "; size_t nl = strlen(needle);
    for (int round = 0; round < 20; round++)
        for (const char *p = text; (p = strstr(p, needle)); p += nl) count++;
    printf("%ld\n", count);
    const char *old = "كلمة5", *new_ = "ك"; size_t ol = strlen(old), nw = strlen(new_);
    char *out = malloc(len + 1); size_t o = 0;
    const char *p = text, *q;
    while ((q = strstr(p, old))) { memcpy(out + o, p, q - p); o += q - p; memcpy(out + o, new_, nw); o += nw; p = q + ol; }
    strcpy(out + o, p);
    printf("%zu\n", utf8_len(out));
    free(out); free(text);
    return 0;
}
