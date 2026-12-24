// SPDX-License-Identifier: Apache-2.0

// These stand in for libSystem's in the whole program: each sync fails with its number, unless that is 0.
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>

int __fcntl(int file, int command, long argument);

static int full_error, plain_error;

void set_errors(int full, int plain) {
    full_error = full;
    plain_error = plain;
}

int fsync(int file) {
    if (plain_error) return errno = plain_error, -1;
    return __fcntl(file, F_FULLFSYNC, 0);
}

int fcntl(int file, int command, ...) {
    va_list rest;
    va_start(rest, command);
    long argument = va_arg(rest, long);
    va_end(rest);
    if (command == F_FULLFSYNC && full_error) return errno = full_error, -1;
    return __fcntl(file, command, argument);
}
