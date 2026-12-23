// SPDX-License-Identifier: Apache-2.0

// These stand in for libSystem's in the whole program: a sync fails while SYNC_FAILS is set.
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>

int __fcntl(int file, int command, long argument);

static int sync_fails;

void fail_syncs(int fails) { sync_fails = fails; }

int fsync(int file) {
    if (sync_fails) return errno = EIO, -1;
    return __fcntl(file, F_FULLFSYNC, 0);
}

int fcntl(int file, int command, ...) {
    va_list rest;
    va_start(rest, command);
    long argument = va_arg(rest, long);
    va_end(rest);
    if (command == F_FULLFSYNC && sync_fails) return errno = ENOTSUP, -1;
    return __fcntl(file, command, argument);
}
