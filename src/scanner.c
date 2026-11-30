#include "sentinel.h"
#include <dirent.h>
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

int snapshot_add(Snapshot *s, const char *path, const char *hash)
{
    if (s->count == s->capacity) {
        if (s->capacity > SIZE_MAX / 2 / sizeof(Entry)) return -1;
        size_t cap = s->capacity ? s->capacity * 2 : 32;
        Entry *p = realloc(s->items, cap * sizeof(*p));
        if (!p) return -1;
        s->items = p;
        s->capacity = cap;
    }
    char *copy = strdup(path);
    if (!copy) return -1;
    s->items[s->count].path = copy;
    memcpy(s->items[s->count].hash, hash, 65);
    ++s->count;
    return 0;
}

void snapshot_free(Snapshot *s)
{
    for (size_t i = 0; i < s->count; ++i) free(s->items[i].path);
    free(s->items);
    *s = (Snapshot){0};
}

static int entry_cmp(const void *a, const void *b)
{
    return strcmp(((const Entry *)a)->path, ((const Entry *)b)->path);
}

int snapshot_sort(Snapshot *s)
{
    if (s->count > 1) qsort(s->items, s->count, sizeof(Entry), entry_cmp);
    for (size_t i = 1; i < s->count; ++i)
        if (!strcmp(s->items[i-1].path, s->items[i].path)) return -1;
    return 0;
}

static char *join(const char *a, const char *b)
{
    size_t n = strlen(a) + strlen(b) + 2;
    char *out = malloc(n);
    if (out) snprintf(out, n, "%s%s%s", a, *a ? "/" : "", b);
    return out;
}

static int walk(const char *root, const char *rel, Snapshot *s)
{
    char *base = *rel ? join(root, rel) : strdup(root);
    if (!base) return -1;
    DIR *dir = opendir(base);
    if (!dir) { perror(base); free(base); return -1; }
    int rc = 0;
    for (;;) {
        errno = 0;
        struct dirent *ent = readdir(dir);
        if (!ent) { if (errno) { perror(base); rc = -1; } break; }
        if (!strcmp(ent->d_name, ".") || !strcmp(ent->d_name, "..")) continue;
        char *sub = join(rel, ent->d_name);
        char *full = join(base, ent->d_name);
        struct stat st;
        if (!sub || !full) rc = -1;
        else if (lstat(full, &st) < 0) { perror(full); rc = -1; }
        else if (S_ISDIR(st.st_mode)) rc = walk(root, sub, s);
        else if (S_ISREG(st.st_mode)) {
            char hash[65];
            if (hash_file(full, hash) < 0) { perror(full); rc = -1; }
            else rc = snapshot_add(s, sub, hash);
        }
        free(sub);
        free(full);
        if (rc) break;
    }
    closedir(dir);
    free(base);
    return rc;
}

int collect(const char *root, Snapshot *s)
{
    struct stat st;
    if (lstat(root, &st) < 0 || !S_ISDIR(st.st_mode)) {
        fprintf(stderr, "Invalid directory: %s\n", root);
        return -1;
    }
    return walk(root, "", s) || snapshot_sort(s) ? -1 : 0;
}
