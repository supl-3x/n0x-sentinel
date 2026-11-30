#include "sentinel.h"
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>

/* Encode paths as hex so tabs, spaces and newlines cannot corrupt records. */
static int nibble(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

int baseline_write(const char *path, const Snapshot *s)
{
    size_t n = strlen(path) + sizeof(".tmp.XXXXXX");
    char *tmp = malloc(n);
    if (!tmp) return -1;
    snprintf(tmp, n, "%s.tmp.XXXXXX", path);
    int fd = mkstemp(tmp);
    if (fd < 0) { free(tmp); return -1; }
    FILE *f = fdopen(fd, "w");
    if (!f) { close(fd); unlink(tmp); free(tmp); return -1; }
    int ok = fputs("N0X-SHA256-1\n", f) >= 0;
    for (size_t i = 0; ok && i < s->count; ++i) {
        ok = fprintf(f, "%s\t", s->items[i].hash) >= 0;
        for (const unsigned char *p = (const unsigned char *)s->items[i].path; ok && *p; ++p)
            ok = fprintf(f, "%02x", (unsigned int)*p) == 2;
        if (ok) ok = fputc('\n', f) != EOF;
    }
    if (fclose(f) != 0) ok = 0;
    /* Do not overwrite an existing reference, even if created concurrently. */
    if (ok) ok = link(tmp, path) == 0;
    unlink(tmp);
    free(tmp);
    return ok ? 0 : -1;
}

int baseline_read(const char *path, Snapshot *s)
{
    FILE *f = fopen(path, "r");
    if (!f) return -1;
    char *line = NULL;
    size_t cap = 0;
    ssize_t len = getline(&line, &cap, f);
    int ok = len == 13 && !memcmp(line, "N0X-SHA256-1\n", 13);
    while (ok && (len = getline(&line, &cap, f)) >= 0) {
        if (len < 68 || line[64] != '\t' || line[len-1] != '\n' || (len-66)%2) { ok = 0; break; }
        for (size_t i = 0; i < 64; ++i) if (nibble(line[i]) < 0) ok = 0;
        line[64] = '\0';
        size_t bytes = (size_t)(len-66)/2;
        char *decoded = malloc(bytes+1);
        if (!decoded) { ok = 0; break; }
        for (size_t i = 0; ok && i < bytes; ++i) {
            int a = nibble(line[65+2*i]), b = nibble(line[66+2*i]);
            if (a < 0 || b < 0 || (a == 0 && b == 0)) ok = 0;
            else decoded[i] = (char)(a*16+b);
        }
        decoded[bytes] = '\0';
        if (ok) ok = snapshot_add(s, decoded, line) == 0;
        free(decoded);
    }
    if (ferror(f)) ok = 0;
    free(line);
    fclose(f);
    return ok && snapshot_sort(s) == 0 ? 0 : -1;
}
