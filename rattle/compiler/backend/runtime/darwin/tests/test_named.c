// SPDX-License-Identifier: Apache-2.0
// What the proofs' rows assume of libSystem functions that they call by name: close, __openat and fstat.
// `__openat` is exported by libSystem and listed in the SDK's libsystem_kernel.tbd, but no header or manual page documents
// it, so each version of macOS has to be tried. `openat` itself takes the mode after `...`, which Apple's calling
// convention puts on the stack. What each call does is what Apple's published kernel says of the call of that name.
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

// All four arguments in registers. The mode is a `mode_t`, 16 bits, passed with the upper bits clear.
int __openat(int directory, const char *path, int flags, int mode);

static int failed;
#define check(it) ((it) ? (void)0 : (void)(failed++, printf("FAIL line %d, errno %d: %s\n", __LINE__, errno, #it)))

_Static_assert(sizeof(struct stat) == 144, "the size that the fstat row writes");

int main(int argc, char **argv) {
    char path[1024];
    snprintf(path, sizeof path, "%s/named.tmp", argc > 1 ? argv[1] : ".");
    int directory = AT_FDCWD;
    umask(0);
    unlink(path);
    for (int mode = 0; mode <= 0777; mode += 0111) {
        int fd = __openat(directory, path, O_CREAT | O_EXCL | O_RDWR, mode);
        check(fd >= 0);
        struct {
            struct stat stat;
            unsigned char after[16];
        } out;
        memset(&out, 0xA5, sizeof out);
        check(fstat(fd, &out.stat) == 0);
        check((out.stat.st_mode & 07777) == mode && S_ISREG(out.stat.st_mode));
        for (unsigned i = 0; i < sizeof out.after; i++) check(out.after[i] == 0xA5);
        check(close(fd) == 0);
        check(unlink(path) == 0);
    }
    // A failure is -1 in 32 bits, and errno says why.
    errno = 0;
    check(__openat(directory, path, O_RDONLY, 0) == -1 && errno == ENOENT);
    errno = 0;
    check(close(-1) == -1 && errno == EBADF);
    struct stat stat;
    errno = 0;
    check(fstat(-1, &stat) == -1 && errno == EBADF);
    printf("named calls: %d failed\n", failed);
    return failed ? EXIT_FAILURE : EXIT_SUCCESS;
}
