// SPDX-License-Identifier: Apache-2.0

// This stands in for libSystem's __fcntl, which std calls, in the whole program: F_FULLFSYNC fails with its number,
// unless that is 0.
#include <errno.h>
#include <fcntl.h>
#include <sys/syscall.h>
#include <unistd.h>

#pragma clang diagnostic ignored "-Wdeprecated-declarations"

static int full_error;

void set_error(int full) {
    full_error = full;
}

int __fcntl(int file, int command, long argument) {
    if (command == F_FULLFSYNC && full_error) return errno = full_error, -1;
    return syscall(SYS_fcntl, file, command, argument);
}
