// SPDX-License-Identifier: Apache-2.0
// Calls init from a constructor.
#include <stdlib.h>
int rattle_library_init(void);
__attribute__((constructor)) static void early(void) {
    if (rattle_library_init()) abort();
}
