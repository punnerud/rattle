// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
uint64_t combine(uint64_t x, uint64_t y) { return x + y * FACTOR; }
unsigned char byte(uint64_t x) { return x; }
uint64_t calls(uint64_t (*function)(uint64_t), uint64_t x) { return function(x); }
