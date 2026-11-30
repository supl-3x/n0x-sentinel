#include "sentinel.h"
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

static void show(const char *status, const char *path)
{
    printf("[%-8s] ", status);
    /* Escape control characters so filenames cannot inject terminal commands. */
    for (const unsigned char *p = (const unsigned char *)path; *p; ++p) {
        if (*p < 32 || *p == 127 || *p == '\\') printf("\\x%02x", (unsigned int)*p);
        else putchar(*p);
    }
    putchar('\n');
}

int compare(const Snapshot *old, const Snapshot *now)
{
    size_t i = 0, j = 0, modified = 0, added = 0, deleted = 0, unchanged = 0;
    while (i < old->count || j < now->count) {
        int order = i == old->count ? 1 : j == now->count ? -1 : strcmp(old->items[i].path, now->items[j].path);
        if (order < 0) { show("DELETED", old->items[i++].path); ++deleted; }
        else if (order > 0) { show("NEW", now->items[j++].path); ++added; }
        else {
            if (strcmp(old->items[i].hash, now->items[j].hash)) {
                show("MODIFIED", now->items[j].path); ++modified;
            } else ++unchanged;
            ++i; ++j;
        }
    }
    printf("\nUnchanged: %zu | Modified: %zu | New: %zu | Deleted: %zu\n", unchanged, modified, added, deleted);
    return modified || added || deleted ? 1 : 0;
}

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
    if (argc != 4 || (strcmp(argv[1], "init") && strcmp(argv[1], "scan"))) {
        fprintf(stderr, "Usage: %s init|scan DIRECTORY BASELINE\n", argv[0]);
        return 2;
    }
    if (!outside(argv[2], argv[3])) {
        fprintf(stderr, "Baseline must be outside the monitored directory; its parent must exist.\n");
        return 2;
    }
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
    } else rc = compare(&old, &now);
done:
    snapshot_free(&old);
    snapshot_free(&now);
    return rc;
}
