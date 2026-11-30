#include "sentinel.h"
#include <openssl/evp.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <errno.h>
#include <string.h>

int hash_file(const char *path, char hex[65])
{
    unsigned char buf[16384], digest[EVP_MAX_MD_SIZE];
    unsigned int len = 0;
    struct stat st;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return -1;
    if (fstat(fd, &st) < 0 || !S_ISREG(st.st_mode)) {
        close(fd);
        errno = EINVAL;
        return -1;
    }
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    int ok = ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1;
    while (ok) {
        ssize_t n = read(fd, buf, sizeof(buf));
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) { ok = 0; break; }
        if (!n) break;
        ok = EVP_DigestUpdate(ctx, buf, (size_t)n) == 1;
    }
    if (ok) ok = EVP_DigestFinal_ex(ctx, digest, &len) == 1 && len == 32;
    EVP_MD_CTX_free(ctx);
    close(fd);
    if (!ok) { errno = EIO; return -1; }
    for (unsigned int i = 0; i < len; ++i)
        snprintf(hex + i * 2, 3, "%02x", (unsigned int)digest[i]);
    return 0;
}
