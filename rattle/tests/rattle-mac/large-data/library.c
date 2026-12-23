/* SPDX-License-Identifier: Apache-2.0 */
int rattle_library_init(void);
unsigned large_data(void);

int main(void) { return rattle_library_init() == 0 ? (int)large_data() : 100; }
