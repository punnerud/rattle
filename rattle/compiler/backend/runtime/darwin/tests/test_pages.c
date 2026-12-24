// SPDX-License-Identifier: Apache-2.0
//
// One call that maps pages at a multiple of 2 MiB: `_kernelrpc_mach_vm_map_trap`, which `mach_vm_map` itself makes for
// plain memory. Its arguments are all in registers, while `mach_vm_map` has some at SP, which the runtime never moves.
//
// This compares it with `mmap`: the size and the place, what the pages hold and allow, `munmap` of a part, `fork`, and what
// is refused. With an argument it maps until that is refused, for a caller that has set a limit (`ulimit -v`).
#include <errno.h>
#include <mach/mach.h>
#include <mach/mach_traps.h>
#include <mach/mach_vm.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>
#define BIG (2ull << 20)
#define PG 16384ull
static int bad;
#define CHECK(c, ...) do { if (!(c)) { bad++; printf("  WRONG line %d: ", __LINE__); printf(__VA_ARGS__); puts(""); } } while (0)

static _Thread_local int last_error;
static char *trap_map(uint64_t size) {
  mach_vm_offset_t at = 0;
  last_error = _kernelrpc_mach_vm_map_trap(task_self_trap(), &at, size, size >= BIG ? BIG - 1 : PG - 1,
                                           VM_FLAGS_ANYWHERE, VM_PROT_READ | VM_PROT_WRITE);
  return last_error ? 0 : (char *)at;
}
static char *plain(uint64_t size) {
  void *p = mmap(0, size, 3, MAP_ANON | MAP_PRIVATE, -1, 0);
  return p == MAP_FAILED ? 0 : p;
}
struct region { mach_vm_address_t at; mach_vm_size_t size; vm_region_submap_info_data_64_t info; int ok; };
static struct region look(char *p) {
  struct region r = {(uint64_t)p, 0, {0}, 0};
  natural_t depth = 9;
  mach_msg_type_number_t n = VM_REGION_SUBMAP_INFO_COUNT_64;
  r.ok = !mach_vm_region_recurse(mach_task_self(), &r.at, &r.size, &depth, (void *)&r.info, &n) && r.at <= (uint64_t)p;
  return r;
}
static int mapped(char *p) { return look(p).ok; }

static uint64_t seed = 88172645463325252ull;
static uint64_t next(void) { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; return seed; }

static void shape(void) {
  uint64_t sizes[] = {1, 4096, 16384, 16385, 100000, BIG - 16, BIG, BIG + 1, 3 * BIG - 16, 64 * BIG};
  for (int i = 0; i < 10; i++) {
    uint64_t size = sizes[i], whole = (size + PG - 1) / PG * PG;
    char *p = trap_map(size);
    CHECK(p, "size %llu refused: %d", size, last_error);
    if (!p) continue;
    CHECK((uint64_t)p % (size >= BIG ? BIG : PG) == 0, "start %p for %llu", p, size);
    // Zeros all through, writable all through.
    uint64_t sum = 0;
    for (uint64_t k = 0; k < whole; k += 4096) sum |= p[k];
    CHECK(sum == 0 && p[whole - 1] == 0, "not zeros");
    p[0] = p[whole - 1] = 7;
    struct region r = look(p), q; char *m = plain(size); m[0] = 1; q = look(m);
    CHECK(r.info.protection == q.info.protection && r.info.max_protection == q.info.max_protection &&
          r.info.inheritance == q.info.inheritance && r.info.share_mode == q.info.share_mode,
          "prot %d/%d max %d/%d inherit %d/%d share %d/%d", r.info.protection, q.info.protection,
          r.info.max_protection, q.info.max_protection, r.info.inheritance, q.info.inheritance,
          r.info.share_mode, q.info.share_mode);
    munmap(m, size);
    CHECK(munmap(p, size) == 0, "munmap %d", errno);
    CHECK(!mapped(p) && !mapped(p + whole - 1), "still mapped after munmap");
  }
}
// Exactly the size: a page past the end wasn't mapped before, so it isn't after, and nothing else changed.
static uint64_t total(void) {
  task_vm_info_data_t t; mach_msg_type_number_t n = TASK_VM_INFO_COUNT;
  task_info(mach_task_self(), TASK_VM_INFO, (void *)&t, &n); return t.virtual_size;
}
static void churn(void) {
  enum { N = 400 };
  static char *at[N]; static uint64_t size[N];
  uint64_t before = total(), sum = 0; long maps = 0, parts = 0;
  for (int step = 0; step < 20000; step++) {
    int i = next() % N;
    if (at[i]) {
      uint64_t whole = (size[i] + PG - 1) / PG * PG;
      CHECK(at[i][0] == (char)i && at[i][whole - 1] == (char)i, "overwritten");
      if (whole >= 3 * PG && next() % 3 == 0) {  // a part first, the middle page
        uint64_t cut = whole / PG / 2 * PG;
        CHECK(munmap(at[i] + cut, PG) == 0, "part");
        CHECK(!mapped(at[i] + cut) && mapped(at[i]) && mapped(at[i] + whole - 1), "part's edges");
        parts++; sum -= PG;
        CHECK(munmap(at[i], cut) == 0 && munmap(at[i] + cut + PG, whole - cut - PG) == 0, "rest");
        sum -= whole - PG;
      } else { CHECK(munmap(at[i], size[i]) == 0, "munmap"); sum -= whole; }
      at[i] = 0;
    } else {
      uint64_t s = next() % 3 == 0 ? 1 + next() % (4 * BIG) : next() % 2 ? BIG - 16 + next() % 32 : 1 + next() % 300000;
      uint64_t whole = (s + PG - 1) / PG * PG;
      char *p = trap_map(s); maps++;
      CHECK(p && (uint64_t)p % (s >= BIG ? BIG : PG) == 0, "map %llu gave %p", s, p);
      CHECK(p[0] == 0 && p[whole - 1] == 0, "old bytes");
      for (int j = 0; j < N; j++) if (at[j])
        if ((uint64_t)p < (uint64_t)at[j] + size[j] && (uint64_t)at[j] < (uint64_t)p + s) CHECK(0, "overlap");
      p[0] = p[whole - 1] = i; at[i] = p; size[i] = s; sum += whole;
    }
    if (step % 1000 == 999) CHECK(total() - before == sum, "virtual size off by %lld", (long long)(total() - before - sum));
  }
  for (int i = 0; i < N; i++) if (at[i]) { munmap(at[i], size[i]); at[i] = 0; }
  CHECK(total() == before, "leaves %lld bytes", (long long)(total() - before));
  printf("  churn: %ld maps, %ld in parts\n", maps, parts);
}
static void forks(void) {
  char *p = trap_map(BIG); p[5] = 1; int f[2]; pipe(f); fflush(stdout);
  if (!fork()) { char c = p[5]; p[5] = 9; write(f[1], &c, 1); _exit(p[5] == 9 ? 0 : 1); }
  int st; char c = 0; read(f[0], &c, 1); wait(&st);
  CHECK(c == 1 && st == 0 && p[5] == 1, "child saw %d, status %d, parent has %d", c, st, p[5]);
  munmap(p, BIG);
}
static void refusals(void) {
  uint64_t sizes[] = {1ull << 47, 1ull << 48, 1ull << 62, 1ull << 63, UINT64_MAX - 16383, UINT64_MAX, 0};
  for (int i = 0; i < 7; i++) {
    char *p = trap_map(sizes[i]);
    CHECK(!p && last_error && !plain(sizes[i]), "size %#llx gave %p", sizes[i], p);
  }
}
// `task_self_trap` gives a send right each time, so each call adds a user reference to the same name. The kernel counts
// them up to MACH_PORT_UREFS_MAX and leaves the count there. Mapping has to work before that, at it and past it.
static uint32_t references(void) {
  mach_port_urefs_t n = 0;
  CHECK(!mach_port_get_refs(mach_task_self(), mach_task_self(), MACH_PORT_RIGHT_SEND, &n), "no count");
  return n;
}
// The SDK's headers don't have the limit. It is XNU's MACH_PORT_UREFS_MAX.
enum { THREADS = 4, EACH = 60000, MOST = 65535 };
static void *maps_often(void *failures) {
  for (int i = 0; i < EACH; i++) {
    uint64_t size = i % 2 ? BIG : PG;
    char *p = trap_map(size);
    if (!p || (uint64_t)p % size || p[0] || task_self_trap() != mach_task_self()) { ++*(long *)failures; continue; }
    p[0] = 1;
    if (munmap(p, size)) ++*(long *)failures;
  }
  return 0;
}
static void often(void) {
  uint32_t first = references();
  for (int i = 0; i < 1000; i++) CHECK(task_self_trap() == mach_task_self(), "another name");
  uint32_t second = references();
  pthread_t threads[THREADS]; long failures[THREADS] = {0};
  for (int i = 0; i < THREADS; i++) CHECK(!pthread_create(&threads[i], 0, maps_often, &failures[i]), "no thread");
  for (int i = 0; i < THREADS; i++) { pthread_join(threads[i], 0); CHECK(!failures[i], "%ld failures", failures[i]); }
  uint32_t third = references();
  long alone = 0; maps_often(&alone);
  uint32_t last = references();
  CHECK(!alone, "%ld failures past the limit", alone);
  CHECK(third == MOST && last == third, "the count is %u and then %u", third, last);
  printf("  often: %d maps by %d threads, then %d; references %u, %u after 1000 calls, %u, %u\n", THREADS * EACH, THREADS,
         EACH, first, second, third, last);
}
// Under the address limit that the caller has set, until it is refused.
static void runs_out(void) {
  long counts[2] = {0, 0};
  for (int which = 0; which < 2; which++) {
    char *(*map)(uint64_t) = which ? plain : trap_map, *last = 0, *p;
    while (counts[which] < 1 << 20 && (p = map(1ull << 30))) { *(char **)p = last; last = p; counts[which]++; }
    while (last) { p = *(char **)last; munmap(last, 1ull << 30); last = p; }
  }
  CHECK(counts[0] == counts[1] && counts[0] < 1 << 20, "refused after %ld and %ld GiB", counts[0], counts[1]);
}
int main(int argc, char **argv) {
  if (argc > 1) runs_out();
  else { shape(); churn(); forks(); refusals(); often(); shape(); forks(); }
  printf("test_pages: %d wrong\n", bad);
  return bad != 0;
}
