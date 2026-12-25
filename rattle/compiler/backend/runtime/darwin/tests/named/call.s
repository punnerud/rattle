// long row_call(void *routine, long a, long b, long c, long d, long e, long f): calls a routine of the runtime's as
// MIR does. The arguments go to X7, X6, X2, X1, X8 and X9, and the return address is pushed on the stack at X4.
    .globl _row_call
    .p2align 2
_row_call:
    stp x29, x30, [sp, #-96]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    mov x16, x0
    mov x7, x1
    mov x10, x2
    mov x11, x3
    mov x1, x4
    mov x8, x5
    mov x9, x6
    mov x6, x10
    mov x2, x11
    adrp x4, _row_stack@PAGE
    add x4, x4, _row_stack@PAGEOFF
    add x4, x4, #65536
    // What a routine keeps for MIR.
    mov x3, #0x333
    mov x5, #0x555
    mov x12, #0x1212
    mov x14, #0x1414
    adr x17, 1f
    str x17, [x4, #-8]!
    br x16
1:  mov x10, #0x333
    cmp x3, x10
    b.ne 2f
    mov x10, #0x555
    cmp x5, x10
    b.ne 2f
    mov x10, #0x1212
    cmp x12, x10
    b.ne 2f
    mov x10, #0x1414
    cmp x14, x10
    b.ne 2f
    adrp x10, _row_stack@PAGE
    add x10, x10, _row_stack@PAGEOFF
    add x10, x10, #65536
    cmp x4, x10
    b.eq 3f
2:  bl _row_lost
3:  ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp x29, x30, [sp], #96
    ret

// Rattle's `main`, as the runtime's start calls it: runs the tests on C's stack and returns their status.
    .globl _harness_main
    .p2align 2
_harness_main:
    stp x29, x30, [sp, #-32]!
    str x4, [sp, #16]
    bl _run_tests
    ldr x4, [sp, #16]
    ldp x29, x30, [sp], #32
    ldr x16, [x4], #8
    ret x16
