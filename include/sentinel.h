#ifndef SENTINEL_H
#define SENTINEL_H
#include <stddef.h>
#include <stdio.h>

typedef struct {
    char *path;
    char hash[65];
} Entry;

typedef struct {
    Entry *items;
    size_t count;
    size_t capacity;
} Snapshot;

int hash_file(const char *path, char hex[65]);
int snapshot_add(Snapshot *s, const char *path, const char *hash);
void snapshot_free(Snapshot *s);
int snapshot_sort(Snapshot *s);
int collect(const char *root, Snapshot *s);
int baseline_write(const char *path, const Snapshot *s);
int baseline_read(const char *path, Snapshot *s);
double monotonic_seconds(void);
int compare(const Snapshot *old, const Snapshot *now, int json, double elapsed);
#endif
