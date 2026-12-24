// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
// Whether d8 to d15 keep their values over a call: a bit for each that doesn't.
uint64_t keeps(uint64_t (*f)(uint64_t), uint64_t x);
__asm__(".globl _keeps\n.p2align 2\n_keeps:\nstp x29, x30, [sp, #-96]!\nmov x29, sp\n"
  "stp d8, d9, [sp, #16]\nstp d10, d11, [sp, #32]\nstp d12, d13, [sp, #48]\nstp d14, d15, [sp, #64]\nmov x9, x0\nmov x0, x1\n"
  ".irp n, 8, 9, 10, 11, 12, 13, 14, 15\nmov x10, #(\\n * 259)\nfmov d\\n, x10\n.endr\nblr x9\nmov x0, #0\nmov x11, #1\n"
  ".irp n, 8, 9, 10, 11, 12, 13, 14, 15\nmov x10, #(\\n * 259)\nfmov x12, d\\n\ncmp x12, x10\ncsel x13, xzr, x11, eq\norr x0, x0, x13\nlsl x11, x11, #1\n.endr\n"
  "ldp d8, d9, [sp, #16]\nldp d10, d11, [sp, #32]\nldp d12, d13, [sp, #48]\nldp d14, d15, [sp, #64]\nldp x29, x30, [sp], #96\nret\n");

uint64_t call(uint64_t (*f)(uint64_t), uint64_t x) { return f(x); }

struct pair { unsigned first; double second; };
struct order { struct pair pair; unsigned long (*function)(unsigned long); };
struct pair carry(struct order order, unsigned long x) {
    return (struct pair){ order.pair.first + (unsigned)order.function(x), order.pair.second * 2 };
}
