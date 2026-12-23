// SPDX-License-Identifier: Apache-2.0
// What the C files of one Rattle library share. Nothing here is for the library's users.
#ifndef RATTLE_LIBRARY_H
#define RATTLE_LIBRARY_H

#define HIDDEN __attribute__((visibility("hidden")))

// UNKNOWN: this library's constructor hasn't run yet.
enum { UNKNOWN, STARTED, NOT_STARTED, FAILED };
extern HIDDEN _Atomic int rattle_library_state;

// Says on standard error why a call can't work, if that is because the library hasn't started.
HIDDEN void rattle_library_explain(void);
#endif
