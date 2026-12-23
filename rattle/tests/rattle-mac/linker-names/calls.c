// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
uint64_t lists_twice(uint64_t);
uint64_t Large_twice(uint64_t);
uint64_t lists_calls(uint64_t n) { return lists_twice(n) + 1000 * Large_twice(n); }
