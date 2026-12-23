// SPDX-License-Identifier: Apache-2.0
// library.sh --catch-panics: a panic in a call from outside goes back to that call's caller.
// No proof covers this file, catch.s or redirect.rs.
//
// Each export NAME gets a stub, rattle_catch_call_NAME, which takes the same arguments. If the export
// panics, the stub returns zeros. After every call, ask rattle_catch_outcome whether it did.
//
// What makes this defensible:
//  - The library is poisoned before the caller goes on. No stub enters it again, so no Rattle code
//    from outside sees what the panic left half done.
//  - The abandoned frames stay as they are. They lie on a stack that _enter borrowed for the call,
//    whose record still counts the call as open, so nothing unmaps or reuses it.
//  - A call that entered Rattle more than once, as through a callback, isn't recovered. Frames of
//    other code could lie between, so the process ends, as it does without this file. The same goes
//    for a call from one of Rattle's own threads, since it would return to Rattle's code.
//  - Only the runtime's panic routine comes here. An overflowed stack and a bad address end the
//    process as before. So does a panic on one of Rattle's own threads. std::process::abort() does
//    come here: the compiler makes the same call for it as for a `panic!` that prints nothing.
//
// No destructor runs. Locks stay held, and memory, files and threads stay. The memory isn't unmapped:
// threads of the library and pointers that it gave out may still use it, and since nobody can enter the
// library again, it is lost only once.

#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "library.h"
#include "threads.h"
#ifdef RATTLE_BESIDE_C
#include "foreign.h"
#endif

enum { NOTHING, PANICKED, REFUSED, GAVE_UP };
enum { MESSAGE = 4096, SLICE = 50000000 };

#define PUBLIC __attribute__((visibility("default")))

struct call {
  uint64_t saved[21];  // catch.s has the layout
  int active;          // between a stub's start and its end
  int entries;         // how often this call has entered Rattle
  int outcome;
  size_t length;
  char message[MESSAGE];
};

static _Thread_local struct call call;
// Not zero once a panic was caught. A caller may read it as an int, which is cheaper than a call.
PUBLIC atomic_int rattle_catch_poisoned;
static atomic_int inside;
#ifdef RATTLE_BESIDE_C
static void (*_Atomic end_thread)(void);
#else
static void (*end_thread)(void *);
#endif

HIDDEN _Noreturn void rattle_catch_resume(uint64_t *saved);

// Null: a call inside another one. 1: refused. Otherwise, where the caller's registers go.
HIDDEN uint64_t *rattle_catch_begin(void) {
  if (call.active) {
    // The outer call can't be recovered any more, since the caller may be code that it called.
    call.entries++;
    if (!atomic_load(&rattle_catch_poisoned)) return NULL;
    call.outcome = REFUSED;
    return (uint64_t *)1;
  }
  // The count goes up before the test, so whoever poisons sees each call that got in.
  atomic_fetch_add(&inside, 1);
  if (atomic_load(&rattle_catch_poisoned)) {
    atomic_fetch_sub(&inside, 1);
    call.outcome = REFUSED;
    return (uint64_t *)1;
  }
  call.active = 1;
  call.entries = 0;
  call.outcome = NOTHING;
  call.length = 0;
  return call.saved;
}

HIDDEN uint64_t rattle_catch_end(void) {
  call.active = 0;
  atomic_fetch_sub(&inside, 1);
  return call.saved[11];
}

// Whether this thread is in a call that it made from its own stack, with no other code in between.
static int can_leave(void) {
  if (!call.active || call.entries != 1) return 0;
#ifdef RATTLE_BESIDE_C
  if (rattle_foreign_is_own_thread()) return 0;
#endif
  pthread_t self = pthread_self();
  uint64_t top = (uint64_t)(uintptr_t)pthread_get_stackaddr_np(self), sp = call.saved[12];
  return sp <= top && top - sp <= pthread_get_stacksize_np(self);
}

static _Noreturn void leave(int outcome) {
  call.outcome = outcome;
  call.active = 0;
#ifdef RATTLE_BESIDE_C
  rattle_foreign_abandon();
#endif
  atomic_fetch_sub(&inside, 1);
  rattle_catch_resume(call.saved);
}

// The runtime's panic routine jumps here.
HIDDEN _Noreturn void rattle_catch_panic(void) {
  rattle_library_explain();
  if (!can_leave()) {
    for (;;) __asm__ volatile("udf #0");
  }
  atomic_store(&rattle_catch_poisoned, 1);
  leave(PANICKED);
}

// 0: the last call through a stub on this thread was normal. 1: it panicked, and `text` gets the
// message, cut to `size` bytes with a zero at the end. It is empty if the panic printed none. 2: it was refused, since an earlier panic
// poisoned the library. 3: it had begun, and gave up waiting when another call panicked. After 1 and 3,
// threads of the library may still use what the arguments point to, so keep it. Asking again gives 0.
PUBLIC int rattle_catch_outcome(char *text, size_t size) {
  int outcome = call.outcome;
  call.outcome = NOTHING;
  if (size) {
    size_t length = outcome == PANICKED ? call.length : 0;
    if (length > size - 1) length = size - 1;
    memcpy(text, call.message, length);
    text[length] = 0;
  }
  return outcome;
}

// ------------------------------------------------------------ what the Rattle object calls instead

static void heard(const void *text, size_t size) {
  static const char start[] = "panicked";
  if (!call.active) return;
  call.length = 0;
  if (size < sizeof start - 1 || memcmp(text, start, sizeof start - 1)) return;
  call.length = size < MESSAGE ? size : MESSAGE;
  memcpy(call.message, text, call.length);
}

HIDDEN int64_t rattle_catch_report(uint64_t text, uint64_t size) {
  heard((const void *)(uintptr_t)text, size);
  return rattle_darwin_report(text, size);
}

HIDDEN ssize_t rattle_catch_write(int file, const void *bytes, size_t size) {
  if (file == 2) heard(bytes, size);
  return write(file, bytes, size);
}

#ifdef RATTLE_BESIDE_C
// The proved encoder's code: foreign.c does what _enter does elsewhere.

static void thread_ends(void) {
  atomic_fetch_add(&inside, 1);
  if (!atomic_load(&rattle_catch_poisoned)) atomic_load(&end_thread)();
  atomic_fetch_sub(&inside, 1);
}

// _enter calls this once each time that foreign code calls Rattle.
HIDDEN void rattle_catch_borrow(struct rattle_foreign_lease *lease,
                                const struct rattle_foreign_needs *needs) {
  if (call.active) call.entries++;
  if (!needs->stack_bytes) rattle_catch_panic();
  struct rattle_foreign_needs own = *needs;
  atomic_store(&end_thread, own.drop_locals);
  own.drop_locals = thread_ends;
  rattle_foreign_borrow(lease, &own);
}
#else
// _enter asks for the thread's record once each time that foreign code calls Rattle.
HIDDEN void *rattle_catch_getspecific(pthread_key_t key) {
  if (call.active) call.entries++;
  return pthread_getspecific(key);
}

// The end of a thread that has called Rattle drops its thread locals, which is Rattle code too.
static void thread_ends(void *record) {
  atomic_fetch_add(&inside, 1);
  if (!atomic_load(&rattle_catch_poisoned)) end_thread(record);
  atomic_fetch_sub(&inside, 1);
}

HIDDEN int rattle_catch_key_create(pthread_key_t *key, void (*end)(void *)) {
  if (end_thread) return pthread_key_create(key, end);
  end_thread = end;
  return pthread_key_create(key, thread_ends);
}
#endif

// A panic may leave a lock held for good. So a call that waits looks at times whether the library is
// poisoned, and then gives up, on the same terms as a panic.
HIDDEN int64_t rattle_catch_wait(uint64_t word, uint64_t expected, uint64_t has_timeout,
                                 uint64_t nanoseconds) {
  if (!can_leave()) {
    return rattle_darwin_wait(word, expected, has_timeout, nanoseconds);
  }
  int limited = (has_timeout & 0xff) != 0;
  uint64_t end = limited ? clock_gettime_nsec_np(CLOCK_UPTIME_RAW) + nanoseconds : 0;
  if (limited && (!nanoseconds || end < nanoseconds)) {
    return rattle_darwin_wait(word, expected, has_timeout, nanoseconds);
  }
  for (;;) {
    if (atomic_load(&rattle_catch_poisoned)) leave(GAVE_UP);
    uint64_t slice = SLICE;
    if (limited) {
      uint64_t now = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
      if (now >= end) return -110;  // ETIMEDOUT, in Linux's numbers
      if (end - now < slice) slice = end - now;
    }
    int64_t answer = rattle_darwin_wait(word, expected, 1, slice);
    if (answer != -110) return answer;
  }
}

// The same for code of the proved encoder, whose wait calls `__ulock_wait2` itself and ignores its answer.
HIDDEN int rattle_catch_ulock_wait2(uint32_t operation, void *address, uint64_t value, uint64_t timeout,
                                    uint64_t value2) {
  (void)operation;
  (void)value2;
  return (int)rattle_catch_wait((uint64_t)(uintptr_t)address, value, timeout != 0, timeout);
}
