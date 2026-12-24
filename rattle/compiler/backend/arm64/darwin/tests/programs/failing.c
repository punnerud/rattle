// SPDX-License-Identifier: Apache-2.0

// Calls the routines for `write` and `read` as compiled code does, where the call fails, and `read` with no room. `write.inc` and
// `read.inc` have the routines' words, which programs.py takes from the objects that the theorems are about.

#include <errno.h>
#include <fcntl.h>
#include <libkern/OSAtomic.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/socket.h>
#include <unistd.h>
#include <util.h>

// The imports, in the order that the start code has them in: `_exit`, `sigaction`, `read`, `write`, the two for `errno`, and `pread`.
__attribute__((used)) void *imports[] = {0, 0, (void *)read, (void *)write, (void *)__error, (void *)OSAtomicAdd32, (void *)pread};

__asm__(".text\n.p2align 2\n.globl _write_routine\n_write_routine:\n"
#include "write.inc"
        ".globl _read_routine\n_read_routine:\n"
#include "read.inc"
        // X4 is the compiled code's own stack, and the return address is on it. X0 gets the answer.
        "_ask:\n stp x29, x30, [sp, #-80]!\n stp x19, x20, [sp, #16]\n stp x23, x24, [sp, #32]\n"
        " stp x25, x26, [sp, #48]\n str x27, [sp, #64]\n mov x9, x4\n mov x4, x3\n mov x7, x0\n mov x6, x1\n"
        // X3 is the program's, so the routine has to give it back. It's no offset that `pread` would take.
        " mov x3, #-7\n adr x16, 1f\n str x16, [x4, #-8]!\n br x9\n1:\n cmn x3, #7\n b.eq 2f\n brk #1\n2:\n"
        " ldr x27, [sp, #64]\n ldp x25, x26, [sp, #48]\n"
        " ldp x23, x24, [sp, #32]\n ldp x19, x20, [sp, #16]\n ldp x29, x30, [sp], #80\n ret\n");

extern void write_routine(void), read_routine(void);
extern int64_t ask(uint64_t file, const void *bytes, uint64_t size, uint64_t *stack_top, void (*routine)(void));

int main(void) {
  static uint64_t stack[64];
  static char bytes[65536];
  int full[2], empty[2], sockets[2], streams[2], main_end, terminal, bad = 0;
  if (pipe(full) || fcntl(full[1], F_SETFL, O_NONBLOCK) || pipe(empty) || fcntl(empty[0], F_SETFL, O_NONBLOCK)) return 2;
  while (write(full[1], bytes, sizeof bytes) > 0) {}
  while (write(full[1], bytes, 1) > 0) {}
  if (errno != EAGAIN) return 2;
  if (socketpair(AF_UNIX, SOCK_DGRAM, 0, sockets) || fcntl(sockets[0], F_SETFL, O_NONBLOCK) || write(sockets[1], "abc", 3) != 3) return 2;
  if (socketpair(AF_UNIX, SOCK_STREAM, 0, streams) || openpty(&main_end, &terminal, 0, 0, 0)) return 2;
  int folder = open("/", O_RDONLY), ordinary = open(__FILE__, O_RDONLY), only_write = open("/dev/null", O_WRONLY);
  if (folder < 0 || ordinary < 0 || only_write < 0) return 2;
  // `own` is macOS's number, or 0 where there is none or it is told as no failure.
  struct { const char *what; void (*routine)(void); uint64_t file, size; int own; int64_t linux_answer; } cases[] = {
      {"write to a file that isn't open", write_routine, 1000, 1, EBADF, -9},
      {"write to a full pipe", write_routine, full[1], 1, EAGAIN, -11},
      {"read from a file that isn't open", read_routine, 1000, 1, EBADF, -9},
      {"read from an empty pipe", read_routine, empty[0], 1, EAGAIN, -11},
      {"read from a folder", read_routine, folder, 1, EISDIR, -21},
      {"read nothing from a file that isn't open", read_routine, 1000, 0, EBADF, -9},
      {"read nothing from a file that is only for writing", read_routine, only_write, 0, EBADF, -9},
      {"read nothing from a folder", read_routine, folder, 0, EISDIR, -21},
      {"read nothing from an ordinary file", read_routine, ordinary, 0, 0, 0},
      {"read nothing from an empty pipe", read_routine, empty[0], 0, ESPIPE, 0},
      {"read nothing from a terminal", read_routine, terminal, 0, ENXIO, 0},
      {"read nothing from a stream", read_routine, streams[0], 0, ESPIPE, 0},
      {"read nothing where a datagram waits", read_routine, sockets[0], 0, ESPIPE, 0},
      {"read the datagram, which is still there", read_routine, sockets[0], 9, 0, 3}};
  for (unsigned i = 0; i < sizeof cases / sizeof *cases; i++) {
    errno = 0;
    int64_t answer = ask(cases[i].file, bytes, cases[i].size, stack + 64, cases[i].routine);
    int good = answer == cases[i].linux_answer && errno == cases[i].own;
    bad += !good;
    printf("%s %s: answers %lld, and errno is %d\n", good ? "ok " : "BAD", cases[i].what, (long long)answer, errno);
  }
  return bad;
}
