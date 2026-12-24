// SPDX-License-Identifier: Apache-2.0
// Sorts by a function of Rattle's, and writes down who called whom at one point below it.
#include <mach-o/ldsyms.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef int64_t (*Compare)(uint64_t, uint64_t);

// Rattle's code keeps x5 as a chain of frame records, which ends in 0. It calls C through the runtime's `_call_c`,
// whose own frame has x29 and x30, and then x3 and x5 as they were (compiler/backend/runtime/src/macos_arm64/pushed.rt).
// Only the baseline's code does that. In Quick's and O3's, x5 is a register like any other, so it must not be followed there:
// deep-calls.sh sets ONLY_C for those.
enum { KEPT_X5 = 3, COUNT = 500 };

static Compare compare;
static uint64_t *sorting;

static void say(char kind, uint64_t back) { printf("%c %llx\n", kind, back - (uint64_t)&_mh_execute_header); }

static int by_rattle(const void *a, const void *b) {
  int64_t order = compare(*(const uint64_t *)a, *(const uint64_t *)b);
  return (order > 0) - (order < 0);
}

// The caller of a C function that Rattle called is in the chain at x5. C's own chain goes on through `_enter`.
__attribute__((noinline)) uint64_t note(void) {
  uint64_t *frame = __builtin_frame_address(0), *here = frame;
  int has_chain = !getenv("ONLY_C");
  while (frame && frame[0]) {
    if (frame == here || frame == sorting) {
      frame = (uint64_t *)frame[0];
      for (uint64_t *ours = has_chain ? (uint64_t *)frame[KEPT_X5] : NULL; ours; ours = (uint64_t *)ours[0]) say('r', ours[1]);
      here = NULL;
    } else {
      say('c', frame[1]);
    }
    frame = (uint64_t *)frame[0];
  }
  return 1;
}

// How many are in their right place at last.
__attribute__((noinline)) uint64_t sort(Compare by) {
  static uint64_t values[COUNT];
  for (uint64_t i = 0; i < COUNT; i++) values[i] = i * 7919 % COUNT;
  compare = by;
  sorting = __builtin_frame_address(0);
  qsort(values, COUNT, sizeof *values, by_rattle);
  uint64_t right = 0;
  for (uint64_t i = 0; i < COUNT; i++) right += values[i] == i;
  return right;
}
