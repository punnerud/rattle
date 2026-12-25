// SPDX-License-Identifier: Apache-2.0

#include <mach-o/dyld.h>
#include <mach/mach.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#define _XOPEN_SOURCE_EXTENDED 1
#include <sys/ucontext.h>

typedef uint64_t (*Callback)(uint64_t);

uint64_t twice(uint64_t value) { return 2 * value; }
uint64_t is_twice(Callback function) { return function == twice; }
uint64_t is_llabs(long long (*function)(long long)) { return function == llabs; }

__attribute__((noinline)) uint64_t call_here(Callback callback, uint64_t argument) {
  uint64_t result = callback(argument);
  __asm__ volatile("" : "+r"(result));
  return result;
}

struct call {
  Callback callback;
  uint64_t argument, result;
};

static void *run_call(void *it) {
  struct call *call = it;
  call->result = call->callback(call->argument);
  return NULL;
}

uint64_t call_on_small_thread(Callback callback, uint64_t argument) {
  struct call call = {callback, argument, 0};
  pthread_attr_t small;
  pthread_t thread;
  if (pthread_attr_init(&small) || pthread_attr_setstacksize(&small, 32768) ||
      pthread_create(&thread, &small, run_call, &call) || pthread_join(thread, NULL))
    abort();
  return call.result;
}

// Coroutines without ucontext.h, which macOS calls obsolete: `turn` saves C's registers and changes sp.
void turn(void **from, void *to);
__asm__(".text\n.p2align 2\n_turn:\n"
        "stp x29, x30, [sp, #-160]!\nstp x19, x20, [sp, #16]\nstp x21, x22, [sp, #32]\n"
        "stp x23, x24, [sp, #48]\nstp x25, x26, [sp, #64]\nstp x27, x28, [sp, #80]\n"
        "stp d8, d9, [sp, #96]\nstp d10, d11, [sp, #112]\nstp d12, d13, [sp, #128]\nstp d14, d15, [sp, #144]\n"
        "mov x9, sp\nstr x9, [x0]\nmov sp, x1\n"
        "ldp x19, x20, [sp, #16]\nldp x21, x22, [sp, #32]\nldp x23, x24, [sp, #48]\n"
        "ldp x25, x26, [sp, #64]\nldp x27, x28, [sp, #80]\nldp d8, d9, [sp, #96]\n"
        "ldp d10, d11, [sp, #112]\nldp d12, d13, [sp, #128]\nldp d14, d15, [sp, #144]\n"
        "ldp x29, x30, [sp], #160\nret\n");

static _Thread_local void *scheduler, *waiting[2];
static _Thread_local Callback body;
static _Thread_local uint64_t total, current;

void suspend(uint64_t index) { turn(&waiting[index], scheduler); }

static void run_coroutine(void) {
  uint64_t index = current;
  total += body(index);
  turn(&waiting[index], scheduler);
  abort();
}

// Leaves the callback suspended on a stack within this frame, which README.md rules out. WITHIN asks for that.
uint64_t leave_suspended(Callback callback) {
  if (!getenv("WITHIN")) return 1;
  _Alignas(16) char stack[65536];
  body = callback;
  current = 0;
  void **frame = (void **)(stack + sizeof stack - 160);
  for (int word = 0; word < 20; word++) frame[word] = NULL;
  frame[1] = (void *)run_coroutine;
  turn(&scheduler, frame);
  return 0;
}

uint64_t call_on_two_coroutines(Callback callback) {
  enum { BYTES = 65536 };
  char *stacks[2];
  body = callback;
  total = 0;
  for (int i = 0; i < 2; i++) {
    if (posix_memalign((void **)&stacks[i], 16384, BYTES)) abort();
    void **frame = (void **)(stacks[i] + BYTES - 160);
    for (int word = 0; word < 20; word++) frame[word] = NULL;
    frame[1] = (void *)run_coroutine;
    waiting[i] = frame;
  }
  for (int step = 0; step < 4; step++) {
    current = step % 2;
    turn(&scheduler, waiting[current]);
  }
  free(stacks[0]);
  free(stacks[1]);
  return total;
}

// Of a small number only the low 32 bits mean something, so these have others above them.
int8_t give_minus_128(void);
__asm__(".globl _give_minus_128\n.p2align 2\n_give_minus_128:\nmovz x0, #0xff80\nmovk x0, #0xffff, lsl #16\n"
        "movk x0, #0xbeef, lsl #32\nmovk x0, #0xdead, lsl #48\nret\n");

typedef uint64_t (*Narrow)(int8_t, uint16_t, _Bool, int32_t);
uint64_t call_with_noise(Narrow callback);
__asm__(".globl _call_with_noise\n.p2align 2\n_call_with_noise:\nmov x9, x0\n"
        "mov x10, #0xdead00000000\n"
        "mov w0, #-128\norr x0, x0, x10\nmov w1, #65535\norr x1, x1, x10\n"
        "mov w2, #1\norr x2, x2, x10\nmov w3, #-7\norr x3, x3, x10\nbr x9\n");

// Whether a call keeps x19 to x28, d8 to d15, sp and the rounding mode.
uint64_t keeps_registers(Callback callback);
__asm__(".globl _keeps_registers\n.p2align 2\n_keeps_registers:\n"
        "stp x29, x30, [sp, #-176]!\nmov x29, sp\n"
        "stp x19, x20, [sp, #16]\nstp x21, x22, [sp, #32]\nstp x23, x24, [sp, #48]\n"
        "stp x25, x26, [sp, #64]\nstp x27, x28, [sp, #80]\nstp d8, d9, [sp, #96]\n"
        "stp d10, d11, [sp, #112]\nstp d12, d13, [sp, #128]\nstp d14, d15, [sp, #144]\n"
        "mrs x9, fpcr\nstr x9, [sp, #160]\nmov x9, x0\n"
        ".irp n, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28\nmov x\\n, #(\\n * 257)\n.endr\n"
        ".irp n, 8, 9, 10, 11, 12, 13, 14, 15\nmov x10, #(\\n * 259)\nfmov d\\n, x10\n.endr\n"
        "mov x0, #40\nblr x9\nmov x11, #1\n"
        ".irp n, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28\nmov x10, #(\\n * 257)\ncmp x\\n, x10\ncsel x11, x11, xzr, eq\n.endr\n"
        ".irp n, 8, 9, 10, 11, 12, 13, 14, 15\nmov x10, #(\\n * 259)\nfmov x12, d\\n\ncmp x12, x10\n"
        "csel x11, x11, xzr, eq\n.endr\n"
        "mov x10, sp\ncmp x10, x29\ncsel x11, x11, xzr, eq\n"
        "mrs x12, fpcr\nldr x10, [sp, #160]\ncmp x12, x10\ncsel x11, x11, xzr, eq\n"
        "cmp x0, #40\ncsel x0, x11, xzr, eq\n"
        "ldp x19, x20, [sp, #16]\nldp x21, x22, [sp, #32]\nldp x23, x24, [sp, #48]\n"
        "ldp x25, x26, [sp, #64]\nldp x27, x28, [sp, #80]\nldp d8, d9, [sp, #96]\n"
        "ldp d10, d11, [sp, #112]\nldp d12, d13, [sp, #128]\nldp d14, d15, [sp, #144]\n"
        "ldp x29, x30, [sp], #176\nret\n");

// Another thread sends signals to this one, whose handler calls Rattle. WATCH has ranges of code, as
// START-END in hex, and the output has the count of signals at each instruction there.

enum { RANGES = 4, WORDS = 512 };
static uint64_t starts[RANGES], ends[RANGES];
static int range_count;
static uint64_t hits[RANGES][WORDS], signals, wrong;
static Callback on_signal;
static pthread_t receiver, sender;
static atomic_int stopping;

static void handle(int number, siginfo_t *info, void *context) {
  (void)number, (void)info;
  uint64_t pc = ((ucontext_t *)context)->uc_mcontext->__ss.__pc;
  for (int i = 0; i < range_count; i++)
    if (pc >= starts[i] && pc < ends[i]) hits[i][(pc - starts[i]) / 4]++;
  signals++;
  if (on_signal(signals) != 2 * signals) wrong++;
}

static void *send(void *unused) {
  while (!atomic_load(&stopping)) {
    pthread_kill(receiver, SIGUSR1);
    for (volatile int i = 0; i < 300; i++) {}
  }
  return unused;
}

static void read_watch(const char *watch) {
  range_count = 0;
  uint64_t slide = (uint64_t)_dyld_get_image_vmaddr_slide(0);
  unsigned long long start, end;
  for (int used; range_count < RANGES && sscanf(watch, "%llx-%llx%n", &start, &end, &used) == 2; watch += used) {
    starts[range_count] = start + slide;
    ends[range_count] = end + slide;
    if (end - start > 4 * WORDS) abort();
    range_count++;
  }
}

enum { SECONDS = 90 };  // of rounds with signals, on the clock that only goes forward
static struct timespec began;

static void read_clock(struct timespec *now) {
  if (clock_gettime(CLOCK_MONOTONIC, now)) abort();
}

uint64_t is_time_up(void) {
  struct timespec now;
  read_clock(&now);
  return now.tv_sec - began.tv_sec >= SECONDS;
}

// Gives 0, and does nothing, without WATCH: upstream allows no call from a signal's handler.
uint64_t start_signals(Callback handler) {
  const char *watch = getenv("WATCH");
  if (!watch || getenv("AIM")) return 0;
  read_watch(watch);
  on_signal = handler;
  receiver = pthread_self();
  read_clock(&began);
  struct sigaction action = {.sa_sigaction = handle, .sa_flags = SA_SIGINFO | SA_RESTART};
  if (sigaction(SIGUSR1, &action, NULL) || pthread_create(&sender, NULL, send, NULL)) abort();
  return 1;
}

// The first line says how many signals came, and after it what `more` says.
static void print_hits(const char *more) {
  printf("signals %llu%s\n", (unsigned long long)signals, more);
  for (int i = 0; i < range_count; i++)
    for (uint64_t at = starts[i]; at < ends[i]; at += 4)
      printf("%d %llu %llu\n", i, (unsigned long long)(at - starts[i]),
             (unsigned long long)hits[i][(at - starts[i]) / 4]);
  fflush(stdout);
}

uint64_t stop_signals(uint64_t rounds) {
  atomic_store(&stopping, 1);
  pthread_join(sender, NULL);
  signal(SIGUSR1, SIG_IGN);
  char more[40];
  snprintf(more, sizeof more, " rounds %llu", (unsigned long long)rounds);
  print_hits(more);
  return wrong;
}

// The same with AIM, but a signal comes right before each instruction in turn: SIGTRAP, from a breakpoint in the
// processor's debug registers. A thread may set its own.

static uint64_t aimed_at;
static int aimed_range;

static void set_breakpoint(uint64_t address) {
  arm_debug_state64_t state = {0};
  state.__bvr[0] = address;
  state.__bcr[0] = address ? 0x1e5 : 0;  // all four bytes, in user mode, on
  mach_port_t self = mach_thread_self();
  if (thread_set_state(self, ARM_DEBUG_STATE64, (thread_state_t)&state, ARM_DEBUG_STATE64_COUNT)) abort();
  mach_port_deallocate(mach_task_self(), self);
}

static void handle_aimed(int number, siginfo_t *info, void *context) {
  if (((ucontext_t *)context)->uc_mcontext->__ss.__pc != aimed_at) {
    signal(SIGTRAP, SIG_DFL);  // not ours, so it ends the process as it returns
    return;
  }
  set_breakpoint(0);
  handle(number, info, context);
}

// Aims at the next instruction. Gives 0 if there is none, or without AIM.
uint64_t aim_at_next(Callback handler) {
  const char *watch = getenv("WATCH");
  if (!watch || !getenv("AIM")) return 0;
  if (!on_signal) {
    read_watch(watch);
    on_signal = handler;
    struct sigaction action = {.sa_sigaction = handle_aimed, .sa_flags = SA_SIGINFO};
    if (sigaction(SIGTRAP, &action, NULL)) abort();
    aimed_at = starts[0] - 4;
  }
  aimed_at += 4;
  if (aimed_at >= ends[aimed_range]) {
    if (++aimed_range >= range_count) {
      set_breakpoint(0);
      print_hits("");
      return 0;
    }
    aimed_at = starts[aimed_range];
  }
  set_breakpoint(aimed_at);
  return 1;
}

uint64_t wrong_signals(void) { return wrong; }

// The last two arguments go on the stack.
uint64_t weigh(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f, uint64_t g, uint64_t h, uint64_t i,
               uint64_t j) {
  return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g + 8 * h + 9 * i + 10 * j;
}
