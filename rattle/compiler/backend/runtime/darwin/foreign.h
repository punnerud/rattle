// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// What foreign.c shares with tools/rattle-mac/library/catch.c.
#ifndef RATTLE_FOREIGN_H
#define RATTLE_FOREIGN_H

#include <stdint.h>

// What a call from C needs, as `_enter` in macos_arm64/pushed.rt passes it.
struct rattle_foreign_needs {
  uint64_t reserve;       // bytes below the limit
  uint64_t locals_bytes;  // of a thread's locals
  uint64_t locals_align;
  uint64_t first_local;   // the address that the thread pointer counts from
  uint64_t stack_bytes;   // the default size, or 0 if the program hasn't started
  void (*drop_locals)(void);
};

struct rattle_foreign_lease;

// Readies the lease, a stack for the call. `_enter` calls this first, and `give_back` at the end.
void rattle_foreign_borrow(struct rattle_foreign_lease *lease,
                           const struct rattle_foreign_needs *needs);
void rattle_foreign_give_back(struct rattle_foreign_lease *lease);

void rattle_foreign_abandon(void);

// Whether Rattle started this thread. Its C runs on the pthread's own stack, as on any other, so sp doesn't tell.
int rattle_foreign_is_own_thread(void);

#endif
