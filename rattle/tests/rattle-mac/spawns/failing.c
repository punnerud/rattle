// SPDX-License-Identifier: Apache-2.0
// A library for DYLD_INSERT_LIBRARIES: what the program's spawns ask of libSystem goes through here. (A program that is
// linked with C has other routines.) SPAWNS_FAIL names the call that fails, once a spawn has asked for the region of
// 3 MiB. At the end it says how many of those were mapped, and how many went back whole.
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

// dyld gives every other image `my_NAME` for `NAME`; this one's own calls stay as they are.
#define INSTEAD_OF(name) \
  __attribute__((used, section("__DATA,__interpose"))) static const void *const instead_##name[] = { \
      (const void *)my_##name, (const void *)name}

static _Atomic(char *) start;
static _Atomic size_t bytes;
static atomic_int mapped, given_back, closed, created, detached, wrong;

static int fails(const char *call) {
  const char *which = getenv("SPAWNS_FAIL");
  return which && start && strcmp(which, call) == 0;
}

static int is_region(size_t size) { return size > (3u << 20) && size < (3u << 20) + (1u << 19); }

static void *my_mmap(void *at, size_t size, int rights, int flags, int file, off_t offset) {
  if (is_region(size)) {
    const char *which = getenv("SPAWNS_FAIL");
    if (which && strcmp(which, "mmap") == 0) { errno = ENOMEM; return MAP_FAILED; }
  }
  char *got = mmap(at, size, rights, flags, file, offset);
  if (is_region(size) && got != MAP_FAILED) { bytes = size; start = got; mapped++; }
  return got;
}

static int my_mprotect(void *at, size_t size, int rights) {
  if (start && at == start) {
    if (fails("mprotect")) { errno = EACCES; return -1; }
    if (size == 16384 && rights == PROT_NONE) closed++; else wrong++;
  }
  return mprotect(at, size, rights);
}

static int my_munmap(void *at, size_t size) {
  char *low = start;
  if (low && (char *)at < low + bytes && (char *)at + size > low) {
    if (at == low && size == bytes) { given_back++; start = NULL; } else wrong++;
  }
  return munmap(at, size);
}

static int my_pthread_create(pthread_t *thread, const pthread_attr_t *it, void *(*run)(void *), void *argument) {
  int error = fails("create") ? EAGAIN : pthread_create(thread, it, run, argument);
  if (!error) created++;
  return error;
}

// Each thread detaches itself, or its stack stays after it.
static int my_pthread_detach(pthread_t thread) {
  int error = pthread_detach(thread);
  if (error || !pthread_equal(thread, pthread_self())) wrong++; else detached++;
  return error;
}

INSTEAD_OF(mmap);
INSTEAD_OF(mprotect);
INSTEAD_OF(munmap);
INSTEAD_OF(pthread_create);
INSTEAD_OF(pthread_detach);

__attribute__((destructor)) static void report(void) {
  // A thread gives its region back after it has been joined.
  for (int i = 0; i < 200 && given_back < mapped; i++) usleep(10000);
  fprintf(stderr, "mapped %d closed %d given back %d threads %d detached %d wrong %d\n", mapped, closed, given_back,
          created, detached, wrong);
}
