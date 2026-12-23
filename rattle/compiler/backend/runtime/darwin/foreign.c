// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// The C half of calls from C, for a compiler with the proved A64 encoder (`--proved-baseline`).
// Link it too into a program that calls C or that C calls: `cc prog.o shim.o threads.o foreign.o`.
//
// That compiler's code has a stack of its own beside C's, so a call from C always gets a stack
// here. It would not be safe to go on where the last call to C left off, since C may switch
// between coroutines. What the call calls in C stays on C's stack, unless that is small or unknown,
// as on a coroutine: then C gets one here too. A thread keeps a few stacks for its next calls.

#include "foreign.h"
#include "threads.h"

#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

// `_enter` reads the first four words. It writes its own sp in `c_top`, where C goes on.
struct rattle_foreign_lease {
  uint64_t top, limit, locals, c_top;
  char *map;
  uint64_t map_bytes;
  struct rattle_foreign_record *record;
  char *c_map;  // or NULL if C stays where it is
  uint64_t c_bytes;
  struct rattle_foreign_lease *below;  // the thread's next with a `c_map`
  uint64_t unused[2];
};

_Static_assert(sizeof(struct rattle_foreign_lease) == 96, "as pushed.rt has it");

#define RATTLE_FOREIGN_SPARES 4

struct rattle_foreign_record {
  uint64_t locals;
  // On a thread that Rattle started: where its locals' room begins, and C's part of its stack.
  uint64_t own_top, own_low, own_high;
  int has_locals, is_main;
  uint64_t first_local;  // in the image that they are of
  char *spares[RATTLE_FOREIGN_SPARES];  // all of `spare_bytes`, which never changes
  uint64_t spare_bytes;
  char *c_spare;  // of `c_bytes`
  uint64_t c_bytes;
  struct rattle_foreign_lease *with_c;  // the open calls whose C has a stack from here
  uint64_t open;  // calls that have not returned; a coroutine may suspend one
  char *mapped;   // the locals of a thread that C started
  uint64_t mapped_bytes;
  void (*drop_locals)(void);
};

// A call from C needs this much of C's stack: what follows may call C again.
#define RATTLE_FOREIGN_LEAST_BYTES (64 << 10)

#define RATTLE_FOREIGN_C_BYTES (8 << 20)

// What macOS gives a thread by default. On a smaller stack C may expect our code to have its own.
// `foreign_routines` in macos_arm64.rt gives C at least this much of a thread too.
#define RATTLE_FOREIGN_SMALL_BYTES (512 << 10)

static pthread_key_t rattle_foreign_key;
static pthread_once_t rattle_foreign_once = PTHREAD_ONCE_INIT;

// Ends the process as our code does: SIGILL is a panic, and SIGTRAP an overflow.
static _Noreturn void rattle_foreign_end_by(int number, const char *why) {
  fprintf(stderr, "rattle: %s\n", why);
  signal(number, SIG_DFL);
  raise(number);
  abort();
}

static _Noreturn void rattle_foreign_fail(const char *why) {
  rattle_foreign_end_by(SIGTRAP, why);
}

// A library has its own (tools/rattle-mac/library/panic.c), which names it.
__attribute__((weak, visibility("hidden"))) _Noreturn void rattle_foreign_early(void) {
  rattle_foreign_end_by(SIGILL, "C called a function before the program started");
}

// Whether C can go on where it is. Endless recursion through C ends the process, since it would
// otherwise take stack after stack.
static int rattle_foreign_has_room(const struct rattle_foreign_record *record) {
  uint64_t here = (uint64_t)(uintptr_t)__builtin_frame_address(0);
  uint64_t top = (uint64_t)(uintptr_t)pthread_get_stackaddr_np(pthread_self());
  uint64_t bytes = pthread_get_stacksize_np(pthread_self());
  uint64_t low = top - bytes;
  if (here > record->own_low && here <= record->own_high) {
    low = record->own_low;
  } else if (here <= low || here > top || bytes < RATTLE_FOREIGN_SMALL_BYTES) {
    const struct rattle_foreign_lease *lease = record->with_c;
    for (; lease; lease = lease->below) {
      low = (uint64_t)(uintptr_t)lease->c_map + RATTLE_DARWIN_GUARD;
      if (here > low && here - low <= lease->c_bytes - RATTLE_DARWIN_GUARD) break;
    }
    if (!lease) return 0;
  }
  if (here - low < RATTLE_FOREIGN_LEAST_BYTES)
    rattle_foreign_fail("calls to and from C are too deep");
  return 1;
}

static char *rattle_foreign_map_stack(uint64_t bytes) {
  char *map = mmap(NULL, bytes, PROT_READ | PROT_WRITE, RATTLE_DARWIN_MAP_ANON_PRIVATE, -1, 0);
  if (map == MAP_FAILED || mprotect(map, RATTLE_DARWIN_GUARD, PROT_NONE))
    rattle_foreign_fail("no memory for a call from C");
  return map;
}

static void rattle_foreign_free(struct rattle_foreign_record *record) {
  for (int i = 0; i < RATTLE_FOREIGN_SPARES; i++)
    if (record->spares[i]) munmap(record->spares[i], record->spare_bytes);
  if (record->c_spare) munmap(record->c_spare, record->c_bytes);
  if (record->mapped) munmap(record->mapped, record->mapped_bytes);
  free(record);
}

// Runs as a thread ends that C started, or whose record is left for another reason. If a call is
// open the key stays set, so this runs again after the other destructors, a few times at most, and
// one of those may finish the call. Otherwise the record leaks.
static void rattle_foreign_end(void *it) {
  struct rattle_foreign_record *record = it;
  pthread_setspecific(rattle_foreign_key, record);
  if (record->open) return;
  if (record->mapped && record->drop_locals) record->drop_locals();
  if (record->open) return;
  pthread_setspecific(rattle_foreign_key, NULL);
  rattle_foreign_free(record);
}

static void rattle_foreign_make_key(void) {
  if (pthread_key_create(&rattle_foreign_key, rattle_foreign_end))
    rattle_foreign_fail("no more thread keys");
}

static struct rattle_foreign_record *rattle_foreign_record(void) {
  pthread_once(&rattle_foreign_once, rattle_foreign_make_key);
  struct rattle_foreign_record *record = pthread_getspecific(rattle_foreign_key);
  if (record) return record;
  record = calloc(1, sizeof *record);
  if (!record || pthread_setspecific(rattle_foreign_key, record))
    rattle_foreign_fail("no memory for a call from C");
  return record;
}

static uint64_t rattle_foreign_round_up(uint64_t size, uint64_t to) {
  return (size + to - 1) / to * to;
}

// The distance from a local's symbol to this thread's copy, as the start and `spawn` have it.
static uint64_t rattle_foreign_locals(struct rattle_foreign_record *record,
                                      const struct rattle_foreign_needs *needs) {
  // Two libraries that are linked into one image share this file, and so the thread's record.
  if (record->has_locals && record->first_local != needs->first_local)
    rattle_foreign_fail("C calls two Rattle libraries on one thread, which this compiler can't have");
  record->first_local = needs->first_local;
  if (record->has_locals) return record->locals;
  uint64_t start = record->own_top;
  if (record->is_main) {
    record->has_locals = 1;  // the image's, at distance 0
    return record->locals = 0;
  }
  if (!start) {
    record->mapped_bytes = rattle_foreign_round_up(needs->locals_bytes + needs->locals_align + 1,
                                                   RATTLE_DARWIN_PAGE);
    record->mapped = mmap(NULL, record->mapped_bytes, PROT_READ | PROT_WRITE,
                          RATTLE_DARWIN_MAP_ANON_PRIVATE, -1, 0);
    if (record->mapped == MAP_FAILED) rattle_foreign_fail("no memory for a thread's locals");
    record->drop_locals = needs->drop_locals;
    start = (uint64_t)(uintptr_t)record->mapped;
  }
  record->locals = rattle_foreign_round_up(start, needs->locals_align) - needs->first_local;
  record->has_locals = 1;
  return record->locals;
}

// The start calls this on the thread that runs `main`, which isn't the process's first in a library.
void rattle_foreign_main(void) { rattle_foreign_record()->is_main = 1; }

void rattle_foreign_borrow(struct rattle_foreign_lease *lease,
                           const struct rattle_foreign_needs *needs) {
  if (!needs->stack_bytes) rattle_foreign_early();
  struct rattle_foreign_record *record = rattle_foreign_record();
  uint64_t bytes = rattle_foreign_round_up(needs->stack_bytes + needs->reserve, RATTLE_DARWIN_PAGE);
  lease->map = NULL;
  lease->map_bytes = record->spare_bytes = bytes + RATTLE_DARWIN_GUARD;
  // Each is taken in one step, since a signal's handler may be a call from C too.
  for (int i = 0; i < RATTLE_FOREIGN_SPARES && !lease->map; i++)
    lease->map = __atomic_exchange_n(&record->spares[i], NULL, __ATOMIC_RELAXED);
  if (!lease->map) lease->map = rattle_foreign_map_stack(lease->map_bytes);

  lease->c_map = NULL;
  if (!rattle_foreign_has_room(record)) {
    lease->c_bytes = record->c_bytes = RATTLE_FOREIGN_C_BYTES;
    lease->c_map = __atomic_exchange_n(&record->c_spare, NULL, __ATOMIC_RELAXED);
    if (!lease->c_map) lease->c_map = rattle_foreign_map_stack(lease->c_bytes);
    lease->c_top = (uint64_t)(uintptr_t)lease->c_map + lease->c_bytes;
    lease->below = record->with_c;
    record->with_c = lease;
  }
  uint64_t low = (uint64_t)(uintptr_t)lease->map + RATTLE_DARWIN_GUARD;
  lease->top = low + bytes;
  lease->limit = low + needs->reserve;
  lease->locals = rattle_foreign_locals(record, needs);
  lease->record = record;
  record->open++;
}

// For library.sh --catch-panics: the thread goes on in C below its open calls, and none returns.
void rattle_foreign_abandon(void) { rattle_foreign_record()->with_c = NULL; }

void rattle_foreign_give_back(struct rattle_foreign_lease *lease) {
  struct rattle_foreign_record *record = lease->record;
  record->open--;
  if (lease->c_map) {
    struct rattle_foreign_lease **at = &record->with_c;
    while (*at != lease) at = &(*at)->below;
    *at = lease->below;
    lease->c_map = __atomic_exchange_n(&record->c_spare, lease->c_map, __ATOMIC_RELAXED);
    if (lease->c_map) munmap(lease->c_map, lease->c_bytes);
  }
  for (int i = 0; i < RATTLE_FOREIGN_SPARES && lease->map; i++)
    lease->map = __atomic_exchange_n(&record->spares[i], lease->map, __ATOMIC_RELAXED);
  if (lease->map) munmap(lease->map, lease->map_bytes);
}

// `rattle_darwin_spawn`, for a program that C may call: the thread's record names its own locals.
struct rattle_foreign_thread {
  rattle_darwin_enter *enter;
  uint64_t argument, reserve;
};

static void rattle_foreign_thread(uint64_t top, uint64_t limit, uint64_t entry, uint64_t argument) {
  struct rattle_foreign_thread start = *(struct rattle_foreign_thread *)(uintptr_t)argument;
  free((void *)(uintptr_t)argument);
  struct rattle_foreign_record *record = rattle_foreign_record();
  record->own_top = top;
  record->own_low = limit - start.reserve;
  record->own_high = limit;
  start.enter(top, limit, entry, start.argument);

  // A later call, as from one of C's destructors, gets new locals. A call that is still open uses
  // the old ones, so then the thread ends here, which leaves their region mapped.
  if (record->open) pthread_exit(NULL);
  pthread_setspecific(rattle_foreign_key, NULL);
  rattle_foreign_free(record);
}

uint64_t rattle_foreign_spawn(uint64_t entry, uint64_t argument, uint64_t size,
                              rattle_darwin_enter *enter, uint64_t reserve, uint64_t locals_size,
                              uint64_t default_size) {
  struct rattle_foreign_thread *start = malloc(sizeof *start);
  if (!start) return 0;
  start->enter = enter;
  start->argument = argument;

  // C has as much room as the thread asked for, below our code's. `reserve` has some of it.
  uint64_t room = size ? size : default_size;
  if (room > (uint64_t)1 << 47) room = (uint64_t)1 << 47;
  if (room > RATTLE_FOREIGN_SMALL_BYTES)
    reserve += rattle_foreign_round_up(room - RATTLE_FOREIGN_SMALL_BYTES, RATTLE_DARWIN_PAGE);
  start->reserve = reserve;
  uint64_t started = rattle_darwin_spawn(entry, (uint64_t)(uintptr_t)start, size,
                                         rattle_foreign_thread, reserve, locals_size, default_size);
  if (!started) free(start);
  return started;
}
