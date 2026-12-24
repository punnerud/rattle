// SPDX-License-Identifier: Apache-2.0
// Each gives a number that depends on every argument and its place.
#include <stdint.h>

uint64_t takes_none(void) { return 7; }

uint64_t takes_one(uint64_t a) { return 3 * a + 1; }

uint64_t takes_eight(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f, uint64_t g, uint64_t h) {
  return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g + 8 * h;
}

uint64_t takes_nine(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f, uint64_t g, uint64_t h,
                    uint64_t i) {
  return takes_eight(a, b, c, d, e, f, g, h) + 9 * i;
}

double takes_eight_floats(double a, double b, double c, double d, double e, double f, double g, double h) {
  return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g + 8 * h;
}

double takes_nine_floats(double a, double b, double c, double d, double e, double f, double g, double h, double i) {
  return takes_eight_floats(a, b, c, d, e, f, g, h) + 9 * i;
}

// Eight of each fit in registers.
double takes_mixed(uint64_t a, double b, uint32_t c, float d, uint8_t e, double f) {
  return (double)a + 2 * b + 3 * (double)c + 4 * (double)d + 5 * (double)e + 6 * f;
}

// The ninth number is on the stack, and the float after it in a register.
double takes_mixed_and_more(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f, uint64_t g,
                            uint64_t h, uint8_t i, double j, uint16_t k) {
  return (double)takes_eight(a, b, c, d, e, f, g, h) + 9 * (double)i + 10 * j + 11 * (double)k;
}
