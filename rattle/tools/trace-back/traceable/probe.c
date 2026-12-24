// SPDX-License-Identifier: Apache-2.0
// Only in the two executables that `compare` runs, and never in the program that the user has.
// probe.py replaces the first instruction of each chosen function, which has to be
// `stur x5, [x4, #-8]`, by a branch to a slot here. The slot records the call, does that
// instruction and goes on. The return passes here too.
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

enum { SLOTS = 4096, DEPTH = 4096 };
struct call { uint32_t slot, is_return, depth, unused; uint64_t values[4]; };
struct log { uint64_t count, capacity; struct call calls[]; };

static struct log *shared;
static _Thread_local uint64_t returns[DEPTH];
static _Thread_local uint32_t slots[DEPTH], depth;
extern uint32_t trace_back_slots[];

__attribute__((constructor)) static void start(void) {
    const char *file = getenv("TRACE_BACK_CALLS");
    if (!file) return;
    int fd = atoi(file);
    off_t size = lseek(fd, 0, SEEK_END);
    void *at = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (at != MAP_FAILED) shared = at;
    close(fd);
}

static void add(uint32_t slot, uint32_t is_return, uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    if (!shared) return;
    if (shared->count < shared->capacity)
        shared->calls[shared->count] = (struct call){slot, is_return, depth, 0, {a, b, c, d}};
    shared->count++;
}

// Gives the address of the function's second instruction. The arguments are in x7, x6, x2 and x1.
uint64_t trace_back_enter(uint64_t *x, uint64_t slot, uint64_t back) {
    if (depth == DEPTH) abort();
    add((uint32_t)slot, 0, x[7], x[6], x[2], x[1]);
    slots[depth] = (uint32_t)slot;
    returns[depth++] = back;
    uint32_t *at = trace_back_slots + 4 * slot;
    return (uint64_t)at + (int64_t)(int32_t)at[2];
}

// A result of one or two words is in x0 and x2.
uint64_t trace_back_leave(uint64_t *x) {
    depth--;
    add(slots[depth], 1, x[0], x[2], 0, 0);
    return returns[depth];
}

// Our code has its stack at x4, with the return address there, and C's at sp. It may use x16, x17 and x30 between calls.
#define SAVE "sub sp, sp, #256\n stp x0, x1, [sp]\n stp x2, x3, [sp, #16]\n stp x4, x5, [sp, #32]\n" \
    " stp x6, x7, [sp, #48]\n stp x8, x9, [sp, #64]\n stp x10, x11, [sp, #80]\n stp x12, x13, [sp, #96]\n" \
    " stp x14, x15, [sp, #112]\n stp q0, q1, [sp, #128]\n stp q2, q3, [sp, #160]\n stp q4, q5, [sp, #192]\n" \
    " stp q6, q7, [sp, #224]\n mov x0, sp\n"
#define RESTORE " ldp x0, x1, [sp]\n ldp x2, x3, [sp, #16]\n ldp x4, x5, [sp, #32]\n" \
    " ldp x6, x7, [sp, #48]\n ldp x8, x9, [sp, #64]\n ldp x10, x11, [sp, #80]\n ldp x12, x13, [sp, #96]\n" \
    " ldp x14, x15, [sp, #112]\n ldp q0, q1, [sp, #128]\n ldp q2, q3, [sp, #160]\n ldp q4, q5, [sp, #192]\n" \
    " ldp q6, q7, [sp, #224]\n add sp, sp, #256\n"

__asm__(".text\n.p2align 4\n.globl _trace_back_slots\n_trace_back_slots:\n .space 16 * 4096\n"
        ".globl _trace_back_entry\n_trace_back_entry:\n" SAVE
        " mov x1, x16\n ldr x2, [x4]\n bl _trace_back_enter\n mov x17, x0\n" RESTORE
        " adr x16, 1f\n str x16, [x4]\n stur x5, [x4, #-8]\n br x17\n"
        "1:\n" SAVE " bl _trace_back_leave\n mov x16, x0\n" RESTORE " br x16\n");
