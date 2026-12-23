/* SPDX-License-Identifier: Apache-2.0 */
/* 16 MB of data of C's own, and pointers into it. */
#define LENGTH 4000000
static int numbers[LENGTH] = {[0] = 1, [1 ... LENGTH - 2] = 2, [LENGTH - 1] = 39};
static int *volatile places[3] = {&numbers[0], &numbers[LENGTH / 2], &numbers[LENGTH - 1]};

int large_data_c(void) { return *places[0] + *places[1] + *places[2]; }
