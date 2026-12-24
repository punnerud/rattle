// SPDX-License-Identifier: Apache-2.0

#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef uint64_t (*Callback)(uint64_t);

uint64_t which_case(void) {
  const char *name = getenv("STACKS_CASE");
  return name ? strtoull(name, NULL, 10) : 0;
}

// It has values of its own in the registers that a callee keeps, and checks that sp is aligned.
uint64_t call_here(Callback callback, uint64_t argument) {
  register uint64_t a __asm__("x19") = argument + 1, b __asm__("x20") = argument + 2;
  register uint64_t c __asm__("x27") = argument + 3, d __asm__("x28") = argument + 4;
  uint64_t sp;
  __asm__ volatile("mov %0, sp" : "=r"(sp));
  if (sp % 16) abort();
  __asm__ volatile("" : "+r"(a), "+r"(b), "+r"(c), "+r"(d));
  uint64_t result = callback(argument);
  __asm__ volatile("" : "+r"(a), "+r"(b), "+r"(c), "+r"(d));
  if (a != argument + 1 || b != argument + 2 || c != argument + 3 || d != argument + 4) abort();
  return result;
}

static void *call_once(void *callback) { return (void *)call_here((Callback)callback, 0); }

uint64_t call_on_new_thread(Callback callback) {
  pthread_t thread;
  void *result;
  if (pthread_create(&thread, NULL, call_once, (void *)callback) || pthread_join(thread, &result))
    abort();
  return (uint64_t)result;
}

static void touch(volatile char *room) { room[0] = 1; }
static void (*volatile touches)(volatile char *) = touch;

// One frame far larger than a guard page. Its lowest byte is written first, but for clang's probe.
uint64_t use_one_frame(void) {
  volatile char room[64 << 20];
  touches(room);
  return room[0];
}

// Goes on until it is this far down the stack. Its frame is read after the next call, so it can't become a loop.
static __attribute__((noinline)) uint64_t descend_to(uint64_t end) {
  volatile char page[4096];
  touches(page);
  if ((uint64_t)page <= end) return page[0];
  uint64_t below = descend_to(end);
  touches(page);
  return below + page[0] - 1;
}

uint64_t use_bytes(uint64_t bytes) {
  return descend_to((uint64_t)__builtin_frame_address(0) - bytes);
}
