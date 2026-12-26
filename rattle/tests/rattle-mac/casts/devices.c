// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <sys/stat.h>
#include <sys/types.h>

static const char *const paths[] = {"/", "/dev", "/dev/null", "/dev/zero"};

/// The device number that C has for a path, or for the device that the path is: macOS's own, as std gives it.
uint64_t c_device(uint64_t path, uint64_t special) {
    struct stat it;
    if (path >= 4 || stat(paths[path], &it)) return UINT64_MAX;
    return (uint64_t)(uint32_t)(special ? it.st_rdev : it.st_dev);
}

/// Whether C's number for /dev is negative.
uint64_t c_is_negative(void) {
    struct stat it;
    return !stat("/dev", &it) && it.st_dev < 0;
}
