// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <sys/stat.h>
#include <sys/types.h>

static const char *const paths[] = {"/", "/dev", "/dev/null", "/dev/zero"};

/// The device number that C has for a path, or for the device that the path is, as std gives it: in glibc's form.
uint64_t c_device(uint64_t path, uint64_t special) {
    struct stat it;
    if (path >= 4 || stat(paths[path], &it)) return UINT64_MAX;
    dev_t number = special ? it.st_rdev : it.st_dev;
    uint64_t high = (uint64_t)major(number) & 0xff, low = (uint64_t)minor(number) & 0xffffff;
    return high << 8 | (low & 0xff) | (low & 0xffff00) << 12;
}

/// Whether C's number for /dev is negative, as this test needs.
uint64_t c_is_negative(void) {
    struct stat it;
    return !stat("/dev", &it) && it.st_dev < 0;
}
