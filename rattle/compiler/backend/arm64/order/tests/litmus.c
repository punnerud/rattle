// SPDX-License-Identifier: Apache-2.0
// Runs two threads against each other on this Mac, for each rule of specs/Graph.antt that ../README.md's list of
// Arm's rules didn't have before. A forbidden result that never shows up agrees with the rule. It proves nothing: only
// Arm says what a processor may do. The controls lack the rule, and should show the result, or else the test sees
// too little to be worth anything.
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

// The words of two cells are STRIDE words apart: 256 bytes, and 4 KiB where one word is shared, which the second load of
// those tests gets ahead of the first thousands of times as often.
enum { CELLS = 1 << 12, STEP = 32, WIDE = 512 };
typedef uint64_t u64;
static _Alignas(128) u64 X[CELLS * WIDE], Y[CELLS * WIDE];
static u64 STRIDE;
static u64 R0[CELLS], R1[CELLS], R2[CELLS];
static uint32_t ORDER[CELLS];
static _Atomic int GATE, EACH;
static int ROUNDS;

static inline void casal(u64 *p, u64 old, u64 new) { __asm__ volatile("casal %0, %1, [%2]" : "+r"(old) : "r"(new), "r"(p) : "memory"); }
static inline void casl(u64 *p, u64 old, u64 new) { __asm__ volatile("casl %0, %1, [%2]" : "+r"(old) : "r"(new), "r"(p) : "memory"); }
static inline void swpal(u64 *p, u64 new) { u64 old; __asm__ volatile("swpal %1, %0, [%2]" : "=&r"(old) : "r"(new), "r"(p) : "memory"); }
static inline void ldaddal(u64 *p, u64 more) { u64 old; __asm__ volatile("ldaddal %1, %0, [%2]" : "=&r"(old) : "r"(more), "r"(p) : "memory"); }
static inline void str(u64 *p, u64 n) { __asm__ volatile("str %0, [%1]" : : "r"(n), "r"(p) : "memory"); }
static inline u64 ldr(u64 *p) { u64 n; __asm__ volatile("ldr %0, [%1]" : "=r"(n) : "r"(p) : "memory"); return n; }
static inline u64 ldar(u64 *p) { u64 n; __asm__ volatile("ldar %0, [%1]" : "=r"(n) : "r"(p) : "memory"); return n; }
static inline void stlr(u64 *p, u64 n) { __asm__ volatile("stlr %0, [%1]" : : "r"(n), "r"(p) : "memory"); }
static inline void dmb(void) { __asm__ volatile("dmb ish" : : : "memory"); }

typedef void Body(uint32_t i, int who);
#define AT(a) (&a[(u64)i * STRIDE])
// Each stores to its own word and then loads the other's. Both loads giving 0 is the result to look for.
#define CROSS(name, store) \
    static void name(uint32_t i, int who) { \
        if (who) { store(AT(Y)); R1[i] = ldr(AT(X)); } else { store(AT(X)); R0[i] = ldr(AT(Y)); } }
#define CASAL(p) casal(p, 0, 1)
#define CASL(p) casl(p, 0, 1)
#define SWPAL(p) swpal(p, 1)
#define LDADDAL(p) ldaddal(p, 1)
#define FENCED(p) (str(p, 1), dmb())
#define PLAIN(p) str(p, 1)
CROSS(cross_casal, CASAL) CROSS(cross_swpal, SWPAL) CROSS(cross_ldaddal, LDADDAL) CROSS(cross_dmb, FENCED)
// STLR and LDAR keep their order, though STLR and LDR needn't.
static void cross_stlr(uint32_t i, int who) {
    if (who) { stlr(AT(Y), 1); R1[i] = ldar(AT(X)); } else { stlr(AT(X), 1); R0[i] = ldar(AT(Y)); } }
CROSS(cross_casl, CASL) CROSS(cross_str, PLAIN)
// One fills a word and shares it, each with a CASAL. The other finds it and loads the word. The result to look for is
// that it's found and still empty. The two words are at different distances, so that the second may come first.
#define SHARE(name, find) \
    static void name(uint32_t i, int who) { \
        if (who) { casal(AT(X), 0, 1); casal(AT(Y), 0, 1); R0[i] = 1; } \
        else { find; R2[i] = ldr(AT(X)); R1[i] = found; } }
// The same with a plain store of the word and an STLR that shares it.
static void share_stlr(uint32_t i, int who) {
    if (who) { str(AT(X), 1); stlr(AT(Y), 1); R0[i] = 1; } else { u64 found = ldar(AT(Y)); R2[i] = ldr(AT(X)); R1[i] = found; } }
SHARE(share_ldar, u64 found = ldar(AT(Y))) SHARE(share_dmb, u64 found = ldr(AT(Y)); dmb()) SHARE(share_ldr, u64 found = ldr(AT(Y)))

// Each loads the other's sign and then stores its own, which is always 1. Both loads giving 1 is the result to look for:
// both stores came before the loads that they come after in their threads. A rule of `dob` or `pob` forbids it where the
// store depends on the load. Every dependency here is one that changes nothing, so that the store is the same without it.
#define LOOP(name, code) \
    static void name(uint32_t i, int who) { \
        u64 *from = who ? AT(Y) : AT(X), *to = who ? AT(X) : AT(Y), n, a, b, stack[2] = {0}; \
        __asm__ volatile("ldr %0, [%3]\n" code : "=&r"(n), "=&r"(a), "=&r"(b) \
            : "r"(from), "r"(to), "r"(1ull), "r"(stack), "r"(&IDLE) : "cc", "memory"); \
        *(who ? &R1[i] : &R0[i]) = n; }
static _Alignas(128) u64 IDLE[16];
LOOP(loop_none, "str %5, [%4]")
LOOP(loop_data, "eor %1, %0, %0\n orr %1, %1, #1\n str %1, [%4]")
LOOP(loop_address, "eor %1, %0, %0\n str %5, [%4, %1]")
LOOP(loop_branch, "cbnz %0, 1f\n1: str %5, [%4]")
LOOP(loop_flags, "cmp %0, #1\n b.eq 1f\n1: str %5, [%4]")
LOOP(loop_between, "eor %1, %0, %0\n ldr %2, [%7, %1]\n str %5, [%4]")
LOOP(loop_choice, "cmp %0, #1\n csel %1, %5, %5, eq\n str %1, [%4]")
LOOP(loop_choice_address, "cmp %0, #1\n csel %1, %4, %4, eq\n str %5, [%1]")
LOOP(loop_choice_between, "cmp %0, #1\n csel %1, %7, %7, eq\n ldr %2, [%1]\n str %5, [%4]")
LOOP(loop_choice_branch, "cmp %0, #1\n csel %1, %5, %5, eq\n cbnz %1, 1f\n1: str %5, [%4]")
LOOP(loop_stack, "str %0, [%6]\n ldr %1, [%6]\n eor %1, %1, %1\n orr %1, %1, #1\n str %1, [%4]")
// A CASAL of a word of its own that doesn't find what it expects, between a load and a store that has nothing to do with it.
#define FAILS "mov %1, #1\n casal %1, %5, [%6]\n cmp %1, #1\n b.eq 1f\n "
LOOP(loop_failed, FAILS "nop\n1: str %5, [%4]")
LOOP(loop_failed_fence, FAILS "dmb ishld\n1: str %5, [%4]")

static Body *BODY;
static void meet(int round) {
    atomic_fetch_add(&GATE, 1);
    while (atomic_load(&GATE) < 2 * round) {}
}
static u64 SEEN;
enum { CROSSED, SHARED, LOOPED };  // what result to look for
static int LOOK;
static void *run(void *arg) {
    int who = (int)(intptr_t)arg, at = 0;
    for (int r = 0; r < ROUNDS; r++) {
        meet(++at);
        for (int k = 0; k < CELLS; k++) {
            uint32_t i = ORDER[k];
            // Where one word is shared, the threads meet at each cell, the one that looks has the word at hand, and the
            // one that shares it starts a little later, by a different time for each cell. Without this they are seldom
            // at the same words at the same time.
            if (LOOK == SHARED) {
                if (!who) (void)ldr(AT(X));
                atomic_fetch_add(&EACH, 1);
                while (atomic_load(&EACH) < 2 * (r * CELLS + k + 1)) {}
                for (int d = who ? (k + r) & 63 : 0; d; d--) __asm__ volatile("nop");
            }
            BODY(i, who);
        }
        meet(++at);
        if (!who) for (uint32_t i = 0; i < CELLS; i++) {
            SEEN += LOOK == SHARED ? R1[i] == 1 && R2[i] == 0 : LOOK == LOOPED ? R0[i] == 1 && R1[i] == 1 : R0[i] == 0 && R1[i] == 0;
            *AT(X) = *AT(Y) = 0;
        }
        meet(++at);
        // Each word goes to the thread that loads it early in the way to look for: the link to the one that shares it,
        // so that finding it takes long, and the word to the other, which can then load it at once.
        // In a loop each has the word that it stores to, so that its load takes long and its store doesn't.
        for (uint32_t i = 0; i < CELLS; i++) str((LOOK == LOOPED) != who ? AT(Y) : AT(X), 0);
    }
    return 0;
}
static const struct { const char *name; Body *body; int look, may; } TESTS[] = {
    {"CASAL, then LDR", cross_casal, 0, 0}, {"SWPAL, then LDR", cross_swpal, 0, 0},
    {"LDADDAL, then LDR", cross_ldaddal, 0, 0}, {"STR, DMB ISH, then LDR", cross_dmb, 0, 0},
    {"STLR, then LDAR", cross_stlr, 0, 0},
    {"control: CASL, then LDR", cross_casl, 0, 1}, {"control: STR, then LDR", cross_str, 0, 1},
    {"STR, STLR, LDAR, then LDR", share_stlr, 1, 0},
    {"share, LDAR, then LDR", share_ldar, 1, 0}, {"share, LDR, DMB ISH, then LDR", share_dmb, 1, 0},
    {"control: share, LDR, then LDR", share_ldr, 1, 1},
    {"LDR, data, STR", loop_data, 2, 0}, {"LDR, address, STR", loop_address, 2, 0}, {"LDR, CBNZ, STR", loop_branch, 2, 0},
    {"LDR, CMP, B.EQ, STR", loop_flags, 2, 0}, {"LDR, address of LDR, STR", loop_between, 2, 0},
    {"LDR, CSEL of data, STR", loop_choice, 2, 0}, {"LDR, CSEL of address, STR", loop_choice_address, 2, 0},
    {"LDR, CSEL, address of LDR, STR", loop_choice_between, 2, 0}, {"LDR, CSEL, CBNZ, STR", loop_choice_branch, 2, 0},
    {"LDR, STR and LDR of stack, STR", loop_stack, 2, 0},
    {"LDR, failed CASAL, DMB, STR", loop_failed_fence, 2, 0},
    // Arm allows these two, but few processors do it. If they aren't seen, the eleven before them say little.
    {"control: LDR, failed CASAL, STR", loop_failed, 2, 2},
    {"control: LDR, STR", loop_none, 2, 2}};
enum { COUNT = sizeof TESTS / sizeof *TESTS, CEILING = 300 };  // seconds for a control that hasn't been seen
// Runs one test once more, and says how often its result was seen. Without a second thread it ends the program.
static u64 once(int t) {
    BODY = TESTS[t].body; LOOK = TESTS[t].look; SEEN = 0; atomic_store(&GATE, 0); atomic_store(&EACH, 0);
    STRIDE = LOOK == SHARED ? WIDE : STEP;
    pthread_t other;
    if (pthread_create(&other, 0, run, (void *)1)) exit(2);
    run(0); pthread_join(other, 0);
    return SEEN;
}
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
int main(int count, char **args) {
    ROUNDS = count > 1 ? atoi(args[1]) : 2000;
    uint32_t seed = 1;
    for (uint32_t i = 0; i < CELLS; i++) ORDER[i] = i;
    for (uint32_t i = CELLS - 1; i; i--) {
        seed = seed * 1664525 + 1013904223;
        uint32_t j = (seed >> 8) % (i + 1), t = ORDER[i];
        ORDER[i] = ORDER[j]; ORDER[j] = t;
    }
    // A result that the rules forbid fails at once. Whether a control shows its result depends on the cores that the
    // threads get and on the chip, so those that haven't are run until they do, for CEILING seconds at most.
    u64 seen[COUNT] = {0}, runs[COUNT] = {0};
    double start = now();
    for (int waiting = 1, first = 1; waiting && (first || now() - start < CEILING); first = 0) {
        waiting = 0;
        for (int t = 0; t < COUNT; t++) {
            if (!first && !(TESTS[t].may == 1 && !seen[t])) continue;
            seen[t] += once(t); runs[t]++;
            if (!TESTS[t].may && seen[t]) {
                printf("%-31s %9llu of %llu  SEEN: THE RULE IS WRONG\n", TESTS[t].name, seen[t], runs[t] * ROUNDS * CELLS);
                return 1;
            }
            waiting |= TESTS[t].may == 1 && !seen[t];
        }
    }
    int unseen = 0;
    for (int t = 0; t < COUNT; t++) {
        int may = TESTS[t].may;
        unseen |= may == 1 && !seen[t];
        printf("%-31s %9llu of %llu  %s\n", TESTS[t].name, seen[t], runs[t] * ROUNDS * CELLS,
               !may ? "never seen" : seen[t] ? "seen, as it may be"
               : may == 1 ? "not seen on this chip, so the row beside it shows nothing here" : "never seen, though Arm allows it");
    }
    return unseen ? 3 : 0;
}
