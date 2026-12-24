// SPDX-License-Identifier: Apache-2.0
// A library for DYLD_INSERT_LIBRARIES: is SP ever in or near what the program has mapped? The proofs take of macOS that
// a thread's libSystem stack is apart from that (`GivesStacks` in arm64/darwin/specs/Threads.antt). This looks at each
// call of libSystem's, and at threads stopped anywhere. It counts, and proves nothing.
#include <dlfcn.h>
#include <mach/mach.h>
#include <os/lock.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

extern int __ulock_wait2(uint32_t, void *, uint64_t, uint64_t, uint64_t);
extern int __ulock_wake(uint32_t, void *, uint64_t);

#define INSTEAD_OF(name) \
  __attribute__((used, section("__DATA,__interpose"))) static const void *const instead_##name[] = { \
      (const void *)my_##name, (const void *)name}
#define BELOW 65536
#define MOST 100000

struct part { uint64_t low, high; };
static os_unfair_lock lock = OS_UNFAIR_LOCK_INIT;
static struct part parts[MOST];  // mapped by the program, closed pages too
static struct part born[MOST];   // around the first SP of each living thread; empty when it has ended
static int part_count, born_count, too_many;
static uint64_t code_low, code_high, above = 0;
static long calls, at_birth_sp, in_shim, moved, near_at_call, given_near, near_at_birth, ended, ended_moved;
static long stopped, stopped_in_code, stopped_near, stopped_moved;
static uint64_t least_below = ~0ull, least_above = ~0ull, most_above, least_end = ~0ull;
struct odd { uint64_t pc, sp, top, first, lr; int is_main; };
static struct odd odd[64];
static int odd_count;
static thread_act_t main_thread;
static uint64_t main_sp;
static __thread uint64_t first_sp;
static __thread int slot;
static int main_rose;

static int touches(uint64_t low, uint64_t high) {
  for (int i = 0; i < part_count; i++)
    if (parts[i].low < high && low < parts[i].high) return 1;
  return 0;
}

static void add(struct part it) { if (part_count < MOST) parts[part_count++] = it; else too_many++; }

static void drop(uint64_t low, uint64_t high) {
  int count = part_count;
  for (int i = 0; i < count; i++) {
    struct part it = parts[i];
    if (it.high <= low || high <= it.low) continue;
    parts[i].high = it.low < low ? low : it.low;  // what is left below, or nothing
    if (high < it.high) add((struct part){high, it.high});
  }
  int kept = 0;
  for (int i = 0; i < part_count; i++)
    if (parts[i].low < parts[i].high) parts[kept++] = parts[i];
  part_count = kept;
}

static uint64_t end_of_mapping(uint64_t at) {
  mach_vm_address_t start = at;
  vm_size_t size = 0;
  vm_region_basic_info_data_64_t info;
  mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
  mach_port_t object;
  vm_address_t from = at;
  if (vm_region_64(mach_task_self(), &from, &size, VM_REGION_BASIC_INFO_64, (vm_region_info_t)&info, &count, &object)) return 0;
  (void)start;
  return from <= at ? from + size : 0;
}

// Called with the lock, by the thread itself. `direct` calls come from Rattle's words, others from the C beside them.
static void look(uint64_t sp) {
  calls++;
  if (!first_sp) {
    first_sp = sp;
    uint64_t top = (uint64_t)pthread_get_stackaddr_np(pthread_self());
    uint64_t bottom = top - pthread_get_stacksize_np(pthread_self()), end = end_of_mapping(sp);
    if (!pthread_main_np()) {
      if (sp - bottom < least_below) least_below = sp - bottom;
      if (top - sp < least_above) least_above = top - sp;
      if (top - sp > most_above) most_above = top - sp;
      if (end - sp < least_end) least_end = end - sp;
    }
    slot = born_count < MOST ? born_count++ : (too_many++, MOST - 1);
    born[slot] = (struct part){sp - BELOW, sp + above};
    if (touches(sp - BELOW, sp + above)) near_at_birth++;
  }
  if (pthread_main_np() && sp > first_sp) {  // its first call is in the C that starts the program, which has frames of its own
    main_rose++;
    first_sp = main_sp = sp;
    born[slot] = (struct part){sp - BELOW, sp + above};
  }
  if (sp == first_sp) at_birth_sp++; else if (sp < first_sp && first_sp - sp < BELOW) in_shim++; else moved++;
  if (touches(sp - BELOW, sp + above)) near_at_call++;
}

#define SP ((uint64_t)__builtin_frame_address(0) + 16)
#define OURS ((uint64_t)__builtin_return_address(0) >= code_low && (uint64_t)__builtin_return_address(0) < code_high)

static void *my_mmap(void *at, size_t size, int rights, int flags, int file, off_t offset) {
  if (!OURS) return mmap(at, size, rights, flags, file, offset);
  os_unfair_lock_lock(&lock);
  look(SP);
  char *got = mmap(at, size, rights, flags, file, offset);
  if (got != MAP_FAILED) {
    struct part it = {(uint64_t)got, ((uint64_t)got + size + 16383) & ~16383ull};
    for (int i = 0; i < born_count; i++)
      if (born[i].low < it.high && it.low < born[i].high) given_near++;
    add(it);
  }
  os_unfair_lock_unlock(&lock);
  return got;
}

static int my_munmap(void *at, size_t size) {
  if (!OURS) return munmap(at, size);
  os_unfair_lock_lock(&lock);
  look(SP);
  int error = munmap(at, size);
  if (!error) drop((uint64_t)at, ((uint64_t)at + size + 16383) & ~16383ull);
  os_unfair_lock_unlock(&lock);
  return error;
}

static void look_alone(uint64_t sp) { os_unfair_lock_lock(&lock); look(sp); os_unfair_lock_unlock(&lock); }

static int my_mprotect(void *at, size_t size, int rights) { if (OURS) look_alone(SP); return mprotect(at, size, rights); }
static int my_pthread_create(pthread_t *thread, const pthread_attr_t *it, void *(*run)(void *), void *argument) {
  if (OURS) look_alone(SP);
  return pthread_create(thread, it, run, argument);
}
static pthread_t my_pthread_self(void) { if (OURS) look_alone(SP); return pthread_self(); }
static int my_pthread_detach(pthread_t it) { if (OURS) look_alone(SP); return pthread_detach(it); }
static int my_ulock_wait2(uint32_t a, void *b, uint64_t c, uint64_t d, uint64_t e) { if (OURS) look_alone(SP); return __ulock_wait2(a, b, c, d, e); }
static int my_ulock_wake(uint32_t a, void *b, uint64_t c) { if (OURS) look_alone(SP); return __ulock_wake(a, b, c); }
static ssize_t my_write(int a, const void *b, size_t c) { if (OURS) look_alone(SP); return write(a, b, c); }
static int my_sched_yield(void) { if (OURS) look_alone(SP); return sched_yield(); }

static void my_pthread_exit(void *with) {
  if (OURS) {
    uint64_t sp = SP;
    os_unfair_lock_lock(&lock);
    look(sp);
    ended++;
    if (sp != first_sp) ended_moved++;
    born[slot] = (struct part){0, 0};
    os_unfair_lock_unlock(&lock);
  }
  pthread_exit(with);
}

INSTEAD_OF(mmap);
INSTEAD_OF(munmap);
INSTEAD_OF(mprotect);
INSTEAD_OF(pthread_create);
INSTEAD_OF(pthread_self);
INSTEAD_OF(pthread_detach);
INSTEAD_OF(pthread_exit);
INSTEAD_OF(write);
INSTEAD_OF(sched_yield);
__attribute__((used, section("__DATA,__interpose"))) static const void *const instead_wait[] = {(const void *)my_ulock_wait2, (const void *)__ulock_wait2};
__attribute__((used, section("__DATA,__interpose"))) static const void *const instead_wake[] = {(const void *)my_ulock_wake, (const void *)__ulock_wake};

// Stops each other thread for a moment, wherever it is. With the lock, so no stopped thread holds it.
static void *watches(void *unused) {
  (void)unused;
  thread_act_t self = pthread_mach_thread_np(pthread_self());
  for (;;) {
    thread_act_array_t all;
    mach_msg_type_number_t count;
    os_unfair_lock_lock(&lock);
    if (task_threads(mach_task_self(), &all, &count) == 0) {
      for (unsigned i = 0; i < count; i++) {
        if (all[i] != self && thread_suspend(all[i]) == 0) {
          arm_thread_state64_t state;
          mach_msg_type_number_t size = ARM_THREAD_STATE64_COUNT;
          if (thread_get_state(all[i], ARM_THREAD_STATE64, (thread_state_t)&state, &size) == 0) {
            uint64_t sp = arm_thread_state64_get_sp(state), pc = arm_thread_state64_get_pc(state);
            stopped++;
            if (pc >= code_low && pc < code_high) {
              stopped_in_code++;
              int known = 0;
              for (int k = 0; k < born_count; k++) known |= born[k].low + BELOW == sp;
              if (!known) {
                stopped_moved++;
                // Which thread is it, and has it made a call yet? Its first SP is known only from then on.
                pthread_t who = pthread_from_mach_thread_np(all[i]);
                uint64_t top = who ? (uint64_t)pthread_get_stackaddr_np(who) : 0;
                uint64_t bottom = who ? top - pthread_get_stacksize_np(who) : 0, had = 0;
                for (int k = 0; k < born_count; k++)
                  if (born[k].low + BELOW >= bottom && born[k].low + BELOW < top) had = born[k].low + BELOW;
                if (odd_count < 64)
                  odd[odd_count++] = (struct odd){pc - code_low, sp, top, had, arm_thread_state64_get_lr(state) - code_low, all[i] == main_thread};
              }
            }
            if (sp && touches(sp - BELOW, sp + above)) stopped_near++;
          }
          thread_resume(all[i]);
        }
        mach_port_deallocate(mach_task_self(), all[i]);
      }
      vm_deallocate(mach_task_self(), (vm_address_t)all, count * sizeof *all);
    }
    os_unfair_lock_unlock(&lock);
    usleep(50);
  }
}

__attribute__((constructor)) static void begin(void) {
  main_thread = pthread_mach_thread_np(pthread_self());
  const char *text = getenv("STACKS_ABOVE");
  above = text ? strtoull(text, 0, 0) : 0;
  Dl_info info;
  void *start = dlsym(RTLD_MAIN_ONLY, "_mh_execute_header");
  if (!start || !dladdr(start, &info)) abort();
  code_low = (uint64_t)info.dli_fbase;
  code_high = end_of_mapping(code_low);
  pthread_t thread;
  if (pthread_create(&thread, 0, watches, 0)) abort();
}

__attribute__((destructor)) static void report(void) {
  usleep(200000);
  os_unfair_lock_lock(&lock);
  fprintf(stderr,
          "threads %d ended %ld; calls %ld: at the first SP %ld, in the C beside %ld, elsewhere %ld\n"
          "near mapped memory: when born %ld, at a call %ld, given near a living stack %ld; ended with another SP %ld\n"
          "stopped %ld, in the program's code %ld: near mapped memory %ld, SP not a thread's first %ld\n"
          "first SP: at least %llu above its stack's lowest byte, %llu to %llu below its top, %llu to the mapping's end; "
          "lists full %d\n"
          "the main thread's highest SP rose %d times; other SPs are listed\n",
          born_count, ended, calls, at_birth_sp, in_shim, moved, near_at_birth, near_at_call, given_near, ended_moved,
          stopped, stopped_in_code, stopped_near, stopped_moved, least_below, least_above, most_above, least_end, too_many,
          main_rose);
  // The main thread was looked at before its own SP was known, in the C that starts the program.
  int start = 0;
  for (int i = 0; i < odd_count; i++) {
    if (odd[i].is_main && odd[i].sp == main_sp) { start++; continue; }
    fprintf(stderr, "other SP: %s pc %llx lr %llx, SP %llu below its stack's top, first SP %lld below it (-1: no call yet)\n",
            odd[i].is_main ? "main" : "a new thread", odd[i].pc, odd[i].lr, odd[i].top - odd[i].sp,
            odd[i].first ? (long long)(odd[i].top - odd[i].first) : -1);
  }
  fprintf(stderr, "of the other SPs, %d were the main thread's own, before that was known; its SP is %llu below the top\n", start,
          (uint64_t)pthread_get_stackaddr_np(pthread_self()) - main_sp);
}
