#include "sentinel.h"
#include <string.h>
#include <unistd.h>
#include <time.h>

/* Display paths safely, even when filenames contain terminal control bytes. */
static void text_path(const char *path)
{
    for (const unsigned char *p = (const unsigned char *)path; *p; ++p) {
        if (*p < 32 || *p >= 127 || *p == '\\')
            printf("\\x%02x", (unsigned int)*p);
        else putchar(*p);
    }
}

/* Bytewise encoding: every filename byte can be recovered, even invalid UTF-8. */
static void json_path(const char *path)
{
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)path; *p; ++p) {
        if (*p == '"' || *p == '\\') printf("\\%c", *p);
        else if (*p < 32 || *p >= 127) printf("\\u%04x", (unsigned int)*p);
        else putchar(*p);
    }
    putchar('"');
}

static void show(const char *status, const char *path, int json, int color,
    size_t index)
{
    if (json) {
        printf("%s{\"status\":\"%s\",\"path\":", index ? "," : "", status);
        json_path(path);
        putchar('}');
        return;
    }
    if (color) fputs(!strcmp(status, "NEW") ? "\033[33m" : "\033[31m", stdout);
    printf("[%-8s] ", status);
    if (color) fputs("\033[0m", stdout);
    text_path(path);
    putchar('\n');
}

double monotonic_seconds(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0) return 0;
    return (double)t.tv_sec + (double)t.tv_nsec / 1000000000.0;
}

int compare(const Snapshot *old, const Snapshot *now, int json, double elapsed)
{
    size_t i = 0, j = 0, modified = 0, added = 0, deleted = 0, unchanged = 0;
    int color = !json && isatty(STDOUT_FILENO);
    char timestamp[32] = "unknown";
    time_t wall = time(NULL);
    struct tm utc;
    if (gmtime_r(&wall, &utc))
        strftime(timestamp, sizeof(timestamp), "%Y-%m-%dT%H:%M:%SZ", &utc);
    if (json) printf("{\"timestamp\":\"%s\",\"events\":[", timestamp);
    else if (color) printf("\033[32mN0X SENTINEL | SHA-256 INTEGRITY SCAN\033[0m\nUTC: %s\n\n", timestamp);
    while (i < old->count || j < now->count) {
        int order = i == old->count ? 1 : j == now->count ? -1 : strcmp(old->items[i].path, now->items[j].path);
        size_t index = modified + added + deleted;
        if (order < 0) { show("DELETED", old->items[i++].path, json, color, index); ++deleted; }
        else if (order > 0) { show("NEW", now->items[j++].path, json, color, index); ++added; }
        else {
            if (strcmp(old->items[i].hash, now->items[j].hash)) {
                show("MODIFIED", now->items[j].path, json, color, index); ++modified;
            } else ++unchanged;
            ++i; ++j;
        }
    }
    size_t total = modified + added + deleted;
    if (json) {
        printf("],\"summary\":{\"unchanged\":%zu,\"modified\":%zu,\"new\":%zu,\"deleted\":%zu,\"anomalies\":%zu},\"scan_seconds\":%.6f}\n",
            unchanged, modified, added, deleted, total, elapsed);
    } else {
        printf("\nUnchanged: %zu | Modified: %zu | New: %zu | Deleted: %zu\n", unchanged, modified, added, deleted);
        if (color) printf("%s%s\033[0m | %zu anomalies | %.3f s\n", total ? "\033[31m" : "\033[32m", total ? "[ALERT] INTEGRITY CHANGES" : "[OK] INTEGRITY VERIFIED", total, elapsed);
    }
    if (fflush(stdout) == EOF || ferror(stdout)) return 2;
    return total ? 1 : 0;
}
