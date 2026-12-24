// SPDX-License-Identifier: Apache-2.0
//
// A `pthread_attr_t` as the proofs take it (`arm64/darwin/specs/Chip.antt`): 64 bytes at a multiple of 8, and what
// `pthread_attr_init`, `_setstacksize` and `_destroy` do to them, each time with the bytes around them looked at too.
#include <errno.h>
#include <limits.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/sysctl.h>
_Static_assert(sizeof(pthread_attr_t) == 64, "size");
_Static_assert(_Alignof(pthread_attr_t) == 8, "alignment");
_Static_assert(PTHREAD_STACK_MIN == 16384, "least stack");

static int bad;
#define CHECK(c) do { if (!(c)) { bad++; printf("  WRONG line %d: %s\n", __LINE__, #c); } } while (0)

static struct { unsigned char before[64]; pthread_attr_t it; unsigned char after[64]; } own;
static void around(void) {
  for (int i = 0; i < 64; i++) CHECK(own.before[i] == 0xA5 && own.after[i] == 0xA5);
}
static size_t asked(void) { size_t n = 1; CHECK(!pthread_attr_getstacksize(&own.it, &n)); return n; }

static void *measure(void *to) { *(size_t *)to = pthread_get_stacksize_np(pthread_self()); return 0; }

int main(void) {
  char version[64] = "?"; size_t length = sizeof version;
  sysctlbyname("kern.osproductversion", version, &length, 0, 0);
  printf("macOS %s: pthread_attr_t has %zu bytes, at a multiple of %zu\n", version, sizeof(pthread_attr_t),
         _Alignof(pthread_attr_t));
  memset(&own, 0xA5, sizeof own);
  CHECK(pthread_attr_init(&own.it) == 0);
  around();
  // Whole pages are kept as they are.
  size_t good[] = {16384, 81920, 557056, 2097152 + 524288, (size_t)1 << 32};
  for (int i = 0; i < 5; i++) {
    CHECK(pthread_attr_setstacksize(&own.it, good[i]) == 0);
    CHECK(asked() == good[i]);
    around();
  }
  // A refusal leaves all 64 bytes.
  size_t wrong[] = {0, 1, 16383, 16385, 557057, SIZE_MAX};
  for (int i = 0; i < 6; i++) {
    pthread_attr_t was;
    memcpy(&was, &own.it, sizeof was);
    CHECK(pthread_attr_setstacksize(&own.it, wrong[i]) == EINVAL);
    CHECK(!memcmp(&was, &own.it, sizeof was));
    around();
  }
  // 4 KiB pages are rounded up, so the model says nothing of such a size.
  CHECK(pthread_attr_setstacksize(&own.it, 20480) == 0 && asked() == 32768);

  size_t has = 0;
  pthread_t thread;
  CHECK(pthread_attr_setstacksize(&own.it, 2097152 + 524288) == 0);
  pthread_attr_t was;
  memcpy(&was, &own.it, sizeof was);
  CHECK(pthread_create(&thread, &own.it, measure, &has) == 0 && pthread_join(thread, 0) == 0);
  CHECK(has >= 2097152 + 524288);
  CHECK(!memcmp(&was, &own.it, sizeof was));
  around();

  CHECK(pthread_attr_destroy(&own.it) == 0);
  around();
  // They are no longer set up: each that needs them refuses.
  CHECK(pthread_attr_setstacksize(&own.it, 32768) == EINVAL);
  CHECK(pthread_attr_destroy(&own.it) == EINVAL);
  CHECK(pthread_create(&thread, &own.it, measure, &has) == EINVAL);
  puts(bad ? "test_attributes: FAILED" : "test_attributes: ok");
  return bad != 0;
}
