// One row of each class through the runtime's routines that call by name, on a real Mac. A test, not a proof.
#include <errno.h>
#include <fcntl.h>
#include <libproc.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

long row_call(void *routine, long a, long b, long c, long d, long e, long f);
char row_stack[65536] __attribute__((aligned(16)));
static int failed, lost;
void row_lost(void) { lost = 1; }

// The symbols' names are filled in by the script that builds this, from `nm` of the object.
#include "rows.h"

static void is(const char *what, long got, long want) {
    int ok = got == want && !lost;
    printf("%-4s %-44s got %ld, want %ld%s\n", ok ? "ok" : "BAD", what, got, want, lost ? " (a register was lost)" : "");
    failed += !ok;
    lost = 0;
}

int run_tests(void) {
    char path[1024], buffer[8] = {0};
    struct stat status;
    snprintf(path, sizeof path, "%s/rows-file", TEST_DIR);
    unlink(path);
    // openat: C declares it with `...`; the mode goes in a register under its other name.
    long fd = row_call(openat_row, AT_FDCWD, (long)path, O_RDWR | O_CREAT, 0640, 0, 0);
    is("openat creates (__openat, int, 4 arguments)", fd >= 0, 1);
    is("its mode", stat(path, &status) == 0 ? status.st_mode & 0777 : -1, 0640);
    is("write (long)", row_call(write_row, fd, (long)"hello", 5, 0, 0, 0), 5);
    is("lseek to 3 (long)", row_call(lseek_row, fd, 3, SEEK_SET, 0, 0, 0), 3);
    is("lseek past 2^32 (long)", row_call(lseek_row, fd, 0x123456789, SEEK_SET, 0, 0, 0), 0x123456789);
    is("lseek back", row_call(lseek_row, fd, 0, SEEK_SET, 0, 0, 0), 0);
    is("read (long)", row_call(read_row, fd, (long)buffer, 5, 0, 0, 0), 5);
    is("the bytes read", memcmp(buffer, "hello", 5), 0);
    is("fstat (int)", row_call(fstat_row, fd, (long)&status, 0, 0, 0, 0), 0);
    is("its size", status.st_size, 5);
    is("fcntl getfd (__fcntl)", row_call(fcntl_getfd_row, fd, F_GETFD, 0, 0, 0, 0), 0);
    is("fcntl setfd (__fcntl, 3 arguments)", row_call(fcntl_setfd_row, fd, F_SETFD, FD_CLOEXEC, 0, 0, 0), 0);
    is("fcntl getfd after", row_call(fcntl_getfd_row, fd, F_GETFD, 0, 0, 0, 0), FD_CLOEXEC);
    is("close (int)", row_call(close_row, fd, 0, 0, 0, 0, 0), 0);
    is("close again fails with EBADF", row_call(close_row, fd, 0, 0, 0, 0, 0), -EBADF);
    is("read of it fails with EBADF (long)", row_call(read_row, fd, (long)buffer, 1, 0, 0, 0), -EBADF);
    is("openat of nothing fails with ENOENT", row_call(openat_row, AT_FDCWD, (long)"/nothing/here", O_RDONLY, 0, 0, 0), -ENOENT);
    is("getuid (never fails)", row_call(getuid_row, 0, 0, 0, 0, 0, 0), getuid());
    char own[PROC_PIDPATHINFO_MAXSIZE];
    is("proc_pidpath (0 is failure): a length", row_call(proc_pidpath_row, getpid(), (long)own, sizeof own, 0, 0, 0) > 0, 1);
    is("proc_pidpath of no process", row_call(proc_pidpath_row, 999999, (long)own, sizeof own, 0, 0, 0), -ESRCH);
    // Six arguments: a datagram to a named socket, and back with who sent it.
    int pair[2];
    socketpair(AF_UNIX, SOCK_DGRAM, 0, pair);
    is("sendto (6 arguments)", row_call(sendto_row, pair[0], (long)"abc", 3, 0, 0, 0), 3);
    struct sockaddr_storage from;
    socklen_t length = sizeof from;
    is("recvfrom (6 arguments)", row_call(recvfrom_row, pair[1], (long)buffer, 8, 0, (long)&from, (long)&length), 3);
    int one = 1;
    is("setsockopt (5 arguments)", row_call(setsockopt_reuse_row, pair[0], SOL_SOCKET, SO_REUSEADDR, (long)&one, 4, 0), 0);
    int on = 1;
    is("ioctl FIONBIO (__ioctl)", row_call(ioctl_fionbio_row, pair[1], FIONBIO, (long)&on, 0, 0, 0), 0);
    is("then recvfrom would block", row_call(recvfrom_row, pair[1], (long)buffer, 8, 0, 0, 0), -EAGAIN);
    printf("%s: %d failed\n", failed ? "FAILED" : "passed", failed);
    unlink(path);
    return failed != 0;
}
