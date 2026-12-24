// SPDX-License-Identifier: Apache-2.0

#include <stdint.h>
#include <stdlib.h>

enum { COUNT = 1000 };
struct point { double at[8]; };
typedef int (*Compare)(const struct point *, const struct point *);

static struct point points[COUNT];

// These tell the compiler where the numbers are, before and after the call. It has no reason to move them between,
// since a call keeps d8 to d15.
#define EACH(does) does(a, "d8") does(b, "d9") does(c, "d10") does(d, "d11") does(e, "d12") does(f, "d13") does(g, "d14") does(h, "d15")
#define PLACE(name, place) register double name __asm__(place) = kept[__COUNTER__ % 8];
#define ALL "+w"(a), "+w"(b), "+w"(c), "+w"(d), "+w"(e), "+w"(f), "+w"(g), "+w"(h)

// Sorts 1000 points by the comparison. Gives 0, or 1 if a number of ours changed, or 2 if the order is wrong.
uint64_t sort_points(Compare compare) {
  static const double kept[8] = {1.5, -2.25, 3.125, 1e300, -1e-300, 0.1, 7.0, 1.0 / 3};
  uint64_t state = 1;
  for (int i = 0; i < COUNT; i++)
    for (int k = 0; k < 8; k++) {
      state = state * 6364136223846793005u + 1442695040888963407u;
      points[i].at[k] = (double)(state >> 40) / 256 - 32768;
    }
  EACH(PLACE)
  __asm__ volatile("" : ALL);
  qsort(points, COUNT, sizeof *points, (int (*)(const void *, const void *))compare);
  __asm__ volatile("" : ALL);
  if (a != kept[0] || b != kept[1] || c != kept[2] || d != kept[3] || e != kept[4] || f != kept[5] || g != kept[6] || h != kept[7])
    return 1;
  for (int i = 1; i < COUNT; i++) {
    double sums[2] = {0, 0};
    for (int j = 0; j < 2; j++)
      for (int k = 0; k < 8; k++) sums[j] += points[i - 1 + j].at[k] * points[i - 1 + j].at[k];
    if (sums[0] > sums[1]) return 2;
  }
  return 0;
}
