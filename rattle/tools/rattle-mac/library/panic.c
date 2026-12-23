// SPDX-License-Identifier: Apache-2.0
// The runtime's panic routine jumps here (redirect.rs), and it ends the process as that routine would. A call into a
// library whose runtime hasn't started panics too, before it runs any code of the library's, and that gets a message.
#include "library.h"
#include <dlfcn.h>
#include <stdio.h>
#include <unistd.h>

HIDDEN _Atomic int rattle_library_state;

HIDDEN __attribute__((noinline)) void rattle_library_explain(void) {
    int state = rattle_library_state;
    if (state != NOT_STARTED && state != FAILED) return;
    Dl_info info;
    const char *path = dladdr((const void *)&rattle_library_explain, &info) ? info.dli_fname : "a Rattle library";
    char text[1280];
    int length = snprintf(text, sizeof text, state == FAILED
        ? "rattle: %.1024s was called, but its runtime failed to start: rattle_library_init() returned an error\n"
        : "rattle: %.1024s was called before its runtime was started: call rattle_library_init() first, and check that it returns 0\n",
        path);
    if (length > 0) write(STDERR_FILENO, text, (size_t)length);
}

HIDDEN _Noreturn void rattle_library_panic(void) {
    rattle_library_explain();
    for (;;) __asm__ volatile("udf #0");
}

// foreign.c's, for code of the proved encoder.
HIDDEN _Noreturn void rattle_foreign_early(void) { rattle_library_panic(); }
