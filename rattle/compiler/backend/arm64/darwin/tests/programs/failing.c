// SPDX-License-Identifier: Apache-2.0

// Calls the routine for `write` as compiled code does, where the call fails. `routine.inc` has the routine's words, which
// programs.py takes from the objects that the theorems are about.

#include <errno.h>
#include <fcntl.h>
#include <libkern/OSAtomic.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

// The imports, in the order that the start code has them in: `_exit`, `sigaction`, `read`, `write` and the two for `errno`.
__attribute__((used)) void *imports[] = {0, 0, 0, (void *)write, (void *)__error, (void *)OSAtomicAdd32};

__asm__(".text\n.p2align 2\n_routine:\n"
#include "routine.inc"
        // X4 is the compiled code's own stack, and the return address is on it. X0 gets the answer.
        "_ask:\n stp x29, x30, [sp, #-80]!\n stp x19, x20, [sp, #16]\n stp x23, x24, [sp, #32]\n"
        " stp x25, x26, [sp, #48]\n str x27, [sp, #64]\n mov x4, x3\n mov x7, x0\n mov x6, x1\n"
        " adr x16, 1f\n str x16, [x4, #-8]!\n b _routine\n1:\n ldr x27, [sp, #64]\n ldp x25, x26, [sp, #48]\n"
        " ldp x23, x24, [sp, #32]\n ldp x19, x20, [sp, #16]\n ldp x29, x30, [sp], #80\n ret\n");

extern int64_t ask(uint64_t file, const void *bytes, uint64_t size, uint64_t *stack_top);

int main(void) {
  static uint64_t stack[64];
  static char bytes[65536];
  int ends[2], bad = 0;
  if (pipe(ends) || fcntl(ends[1], F_SETFL, O_NONBLOCK)) return 2;
  while (write(ends[1], bytes, sizeof bytes) > 0) {}
  while (write(ends[1], bytes, 1) > 0) {}
  if (errno != EAGAIN) return 2;
  struct { const char *what; uint64_t file; int own; int64_t linux_answer; } cases[] = {
      {"a file that isn't open", 1000, EBADF, -9}, {"a full pipe", (uint64_t)ends[1], EAGAIN, -11}};
  for (int i = 0; i < 2; i++) {
    errno = 0;
    int64_t answer = ask(cases[i].file, bytes, 1, stack + 64);
    int good = answer == cases[i].linux_answer && errno == cases[i].own;
    bad += !good;
    printf("%s %s: answers %lld, and errno is %d\n", good ? "ok " : "BAD", cases[i].what, (long long)answer, errno);
  }
  return bad;
}
