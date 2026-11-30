#include "sentinel.h"
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

/* The baseline must live outside the monitored tree. */
static int outside(const char *root, const char *file)
{
    char *copy = strdup(file);
    if (!copy) return 0;
    char *slash = strrchr(copy, '/');
    const char *parent = ".";
    if (slash) { *slash = '\0'; parent = *copy ? copy : "/"; }
    char *r = realpath(root, NULL), *p = realpath(parent, NULL);
    size_t n = r ? strlen(r) : 0;
    int ok = r && p && strcmp(r, "/") && (strncmp(r, p, n) || (p[n] != '\0' && p[n] != '/'));
    free(r); free(p); free(copy);
    return ok;
}

int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        printf("N0X Sentinel — SHA-256 file integrity monitoring\n"
            "Usage: %s init DIRECTORY BASELINE\n"
            "       %s scan DIRECTORY BASELINE [--json]\n"
            "Exit codes: 0 success, 1 changes detected, 2 error.\n", argv[0], argv[0]);
        return 0;
    }
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts("N0X Sentinel 1.1.0");
        return 0;
    }
    int json = argc == 5 && !strcmp(argv[1], "scan") && !strcmp(argv[4], "--json");
    if ((argc != 4 && !json) || (strcmp(argv[1], "init") && strcmp(argv[1], "scan"))) {
        fprintf(stderr, "Usage: %s init|scan DIRECTORY BASELINE [--json]\n", argv[0]);
        return 2;
    }
    if (!outside(argv[2], argv[3])) {
        fprintf(stderr, "Baseline must be outside the monitored directory; its parent must exist.\n");
        return 2;
    }
    double start = monotonic_seconds();
    Snapshot old = {0}, now = {0};
    int rc = 2;
    if (!strcmp(argv[1], "scan") && baseline_read(argv[3], &old)) {
        fprintf(stderr, "Cannot read baseline: %s\n", argv[3]);
        goto done;
    }
    if (collect(argv[2], &now)) { fprintf(stderr, "Incomplete scan.\n"); goto done; }
    if (!strcmp(argv[1], "init")) {
        if (baseline_write(argv[3], &now)) fprintf(stderr, "Cannot create baseline (already exists or write failed).\n");
        else { printf("Baseline created: %zu files\n", now.count); rc = 0; }
    } else rc = compare(&old, &now, json, monotonic_seconds() - start);
done:
    snapshot_free(&old);
    snapshot_free(&now);
    return rc;
}
