# SPDX-License-Identifier: Apache-2.0
"""Runs the loads, stores, addresses and arithmetic with memory that the encoder gives on this processor, and compares registers, flags and memory with C.

    memory.py PROGRAM WORK
"""
import subprocess, sys
from pathlib import Path

program, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
refused, code, table = 0, [], []
for line in subprocess.run([program], check=True, text=True, capture_output=True).stdout.splitlines():
    words = line.split()
    side, sets, value = "none", "0", "0"
    if words[0] == "int": _, side, sets, value, *words = words
    name, bits, t, form, base, index, scale, by, *own = words
    t, base, index, by = int(t), int(base), int(index), int(by)
    used = [t] * (side not in ("by", "back") or name == "imul") + [base] * (form != "scaled") + [index] * (form != "base")
    fits = max(used) < 16 and (form == "base" or -65536 < by < 65536 or -256 <= by < 256 or by > 0 and by % 65536 < 256)
    if name in ("shl", "shr", "rol", "sar"): fits = fits and name in ("shl", "shr") and int(value) % int(bits) != 0
    elif side != "none":
        writes = name in ("add", "or", "and", "sub", "xor") and side in ("to", "by") and sets == "0"
        fits = fits and name != "adc" and (int(bits) > 16 or writes or name in ("cmp", "test", "put", "imul"))
    if name in ("swap", "fetch", "exchange"): fits = fits and int(bits) > 16
    if (own == ["refused"]) == fits: raise SystemExit(f"{'refused' if fits else 'accepted'}: {line}")
    if not fits:
        refused += 1
        continue
    k = len(table)
    code += own + ["192", "3", "95", "214"] + ["0"] * (64 - len(own))  # with a RET after them
    forms = {"base": 0, "indexed": 1, "scaled": 2}
    table.append(f'{{"{line[:60]}", {name}_, {side}_, {sets}, {value}ull, {int(bits) // 8}, {t}, {forms[form]}, {base}, {index}, {scale}, {by}ll}},\n')
source = work / "memory.c"
source.write_text('''#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t W;
/* X19 holds the state and X20 the case's words. X0 to X15 and the flags come from the state and go back. */
__asm__(".text\\n.p2align 2\\n_run:\\n stp x29, x30, [sp, #-32]!\\n stp x19, x20, [sp, #16]\\n mov x19, x0\\n mov x20, x1\\n"
" ldr x16, [x19, #128]\\n msr nzcv, x16\\n"
"''' + "".join(f" ldp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2)) + ''' blr x20\\n"
"''' + "".join(f" stp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2)) + ''' mrs x16, nzcv\\n str x16, [x19, #128]\\n"
" ldp x19, x20, [sp, #16]\\n ldp x29, x30, [sp], #32\\n ret\\n"
".p2align 2\\n_cases:\\n"
''' + "\n".join(f'" .byte {",".join(code[i:i + 20])}\\n"' for i in range(0, len(code), 20)) + ''');
extern void run(W *, const void *);
extern const char cases[];
enum { load_, store_, signed_, lea_, put_, cmov_, lower_, upper_, halves_, acquire_, release_, swap_, fetch_, exchange_, tzcnt_, lzcnt_, shlx_, shrx_, inc_, dec_, add_, or_, and_, sub_, xor_, cmp_, test_, imul_, shl_, shr_ };
enum { none_, into_, to_, by_, back_ };
static struct { const char *name; int op, side, sets; W number; int size, t, form, base, index, scale; int64_t by; } all[] = {
''' + "".join(table) + '''};
/* x86-64's flags: n z !cf of, as NZCV has them. */
static W flags(W r, int bits, int cf, int of) { return (W)(r >> (bits - 1)) << 31 | (W)(r == 0) << 30 | (W)!cf << 29 | (W)of << 28; }
/* What x86-64 says of its condition, by its number. PF is V, as after floats are compared. */
static int taken(int code, W nzcv) {
  int sf = nzcv >> 31 & 1, zf = nzcv >> 30 & 1, cf = !(nzcv >> 29 & 1), of = nzcv >> 28 & 1, pf = of, it = 0;
  switch (code / 2) {
  case 0: it = of; break; case 1: it = cf; break; case 2: it = zf; break; case 3: it = cf | zf; break;
  case 4: it = sf; break; case 5: it = pf; break; case 6: it = sf != of; break; case 7: it = zf | (sf != of); break;
  }
  return it ^ (code & 1);
}
int main(void) {
  static _Alignas(64) unsigned char cell[64]; static unsigned char was[64], hope[64];
  int count = sizeof all / sizeof *all; long made = 0, skipped = 0, runs = 0, carries = 0, overflows = 0;
  srandom(1);
  for (int c = 0; c < count; c++) for (int k = 0; k < 60; k++) {
    W now[17], want[17], at = (W)&cell[16 + k % 9], value = 0;
    int a = all[c].base, i = all[c].index, s = all[c].scale;
    for (int j = 0; j < 16; j++) now[j] = (W)random() << 33 ^ (W)random() << 11 ^ random();
    for (int j = 0; j < 64; j++) cell[j] = random();
    now[16] = (W)(k & 15) << 28;
    /* The registers get what makes the address land in the cell. One register for both only comes near. */
    int free = all[c].op == lea_ && k % 2;  /* An address alone may be any. */
    if (free) ;
    else if (all[c].form == 0) now[a] = at - all[c].by;
    else if (all[c].form == 2) now[i] = (at - all[c].by) / s;
    else if (a == i) now[a] = (at - all[c].by) / (1 + s);
    else now[a] = at - all[c].by - now[i] * s;
    at = all[c].by + (all[c].form == 2 ? 0 : now[a]) + (all[c].form == 0 ? 0 : now[i] * s);
    if (all[c].op >= acquire_ && all[c].op <= exchange_ && at % all[c].size) { skipped++; continue; }  /* `exec` gives these no result. */
    memcpy(want, now, sizeof want); memcpy(hope, cell, 64);
    if (!free && (at < (W)cell || at + 8 > (W)cell + 64)) { printf("the test is wrong: %s\\n", all[c].name); return 2; }
    int op = all[c].op, bits = 8 * all[c].size, up = 64 - bits, cf = 0, of = 0; W low = ~(W)0 >> up;
    if (op >= add_ && k % 5 == 0) {  /* The two are equal, or one apart. */
      W same = (all[c].side == by_ ? all[c].number : now[all[c].t]) + k % 3 - 1;
      memcpy((void *)at, &same, all[c].size); memcpy(hope, cell, 64);
    }
    if ((op == shl_ || op == shr_) && k % 6 == 1) {  /* The edges. */
      W edge[] = {0, 1, (W)1 << 63, (W)1 << 31, (W)1 << 32, ~(W)0}; memcpy((void *)at, &edge[k / 6 % 6], all[c].size); memcpy(hope, cell, 64);
    }
    if (op >= add_) {
      W other = (all[c].side == by_ ? all[c].number : now[all[c].t]) & low, r = 0;
      memcpy(&value, (void *)at, all[c].size);
      W a = all[c].side == into_ ? other : value, b = all[c].side == into_ ? value : other;
      __int128 s = 0, sa = (int64_t)(a << up) >> up, sb = (int64_t)(b << up) >> up;
      switch (op) {
      case add_: r = (a + b) & low; cf = r < a; s = sa + sb; of = s != (int64_t)(r << up) >> up; break;
      case sub_: case cmp_: r = (a - b) & low; cf = a < b; s = sa - sb; of = s != (int64_t)(r << up) >> up; break;
      case or_: r = a | b; break;
      case and_: case test_: r = a & b; break;
      case xor_: r = a ^ b; break;
      case shl_: r = value << all[c].number % bits & low; break;
      case shr_: r = value >> all[c].number % bits; break;
      case imul_: s = sa * sb; r = (W)s & low; cf = of = s != (int64_t)(r << up) >> up; break;
      }
      if (op == imul_ || all[c].side == into_ && op != cmp_ && op != test_) want[all[c].t] = r;
      else if (op != cmp_ && op != test_) memcpy(hope + (at - (W)cell), &r, all[c].size);
      if (op == imul_) want[16] = (W)!cf << 29 | (W)of << 28, carries += cf, overflows += of;  /* N and Z are undefined on x86. */
      else if (all[c].sets || op == cmp_ || op == test_) { want[16] = flags(r, bits, cf, of); carries += cf; overflows += of; }
    }
    else if (op == inc_ || op == dec_) {  /* CF isn't kept, so it is left out. */
      if (k % 5 == 0) { W edge = (op == inc_ ? (W)-1 : 1) + (k % 3 == 0 ? 0 : k % 3 == 1 ? (W)1 << (bits - 1) : 1); memcpy((void *)at, &edge, all[c].size); memcpy(hope, cell, 64); }
      memcpy(&value, (void *)at, all[c].size);
      W r = (op == inc_ ? value + 1 : value - 1) & low;
      of = op == inc_ ? r == (W)1 << (bits - 1) : value == (W)1 << (bits - 1); overflows += of;
      memcpy(hope + (at - (W)cell), &r, all[c].size);
      if (all[c].sets) want[16] = flags(r, bits, 0, of);
    }
    else if (op == shlx_ || op == shrx_) {
      memcpy(&value, (void *)at, all[c].size); int by = now[all[c].number] % bits;
      want[all[c].t] = op == shlx_ ? value << by & low : value >> by;
    }
    else if (op == tzcnt_ || op == lzcnt_) {  /* One time in five there are few bits, or none. */
      if (k % 5 == 0) { W few = k % 3 ? (W)1 << k % bits : 0; memcpy((void *)at, &few, all[c].size); memcpy(hope, cell, 64); }
      memcpy(&value, (void *)at, all[c].size); W r = 0;
      while (r < bits && !(value >> (op == tzcnt_ ? r : bits - 1 - r) & 1)) r++;
      want[all[c].t] = r;
      if (all[c].sets) want[16] = (W)(r == 0) << 30 | (W)(value != 0) << 29;
    }
    else if (op == lea_) want[all[c].t] = at & low;
    else if (op == put_) memcpy(hope + (at - (W)cell), &all[c].number, all[c].size);
    else if (op == swap_ || op == fetch_) {
      memcpy(&value, (void *)at, all[c].size);
      W r = op == swap_ ? now[all[c].t] : value + now[all[c].t];
      memcpy(hope + (at - (W)cell), &r, all[c].size); want[all[c].t] = value;
      if (op == fetch_) want[16] = 1;
    }
    else if (op == exchange_) {
      if (k % 2) memcpy((void *)at, &now[0], all[c].size), memcpy(hope, cell, 64);  /* Then the exchange is made. */
      memcpy(&value, (void *)at, all[c].size);
      W a = now[0] & low, r = (a - value) & low;
      __int128 s = (__int128)((int64_t)(a << up) >> up) - ((int64_t)(value << up) >> up);
      want[16] = flags(r, bits, a < value, s != (int64_t)(r << up) >> up);
      if (r == 0) memcpy(hope + (at - (W)cell), &now[all[c].t], all[c].size), made++; else want[0] = value;
    }
    else if (op == upper_) memcpy(&want[all[c].t], (void *)(at + 8), 8);
    else if (op == halves_) memcpy(hope + (at - (W)cell), &now[all[c].t], 8), memcpy(hope + (at + 8 - (W)cell), &now[all[c].t], 8);
    else if (op == store_ || op == release_) memcpy(hope + (at - (W)cell), &now[all[c].t], all[c].size);
    else {
      memcpy(&value, (void *)at, all[c].size); W old = now[all[c].t] & low;
      want[all[c].t] = op == signed_ ? (W)((int64_t)(value << up) >> up) : op == cmov_ ? taken(all[c].number, now[16]) ? value : old : value;
    }
    if (!(op < add_ || all[c].sets || op == cmp_ || op == test_ || op == imul_)) want[16] = 1;  /* Nobody reads them. */
    run(now, cases + 68 * c);
    if (op == imul_) now[16] &= (W)3 << 28;
    if ((op == shl_ || op == shr_) && all[c].sets) { now[16] &= (W)3 << 30; want[16] &= (W)3 << 30; }  /* ZF and SF only. */
    if ((op == tzcnt_ || op == lzcnt_) && all[c].sets) now[16] &= (W)6 << 28;  /* SF and OF are undefined. */
    if (want[16] == 1) now[16] = 1;
    if (op == inc_ || op == dec_) { now[16] |= (W)1 << 29; want[16] |= (W)1 << 29; if (!all[c].sets) now[16] = want[16]; }
    if (memcmp(now, want, sizeof want) || memcmp(cell, hope, 64)) { printf("%s differs from C\\n", all[c].name); return 1; }
    runs++;
  }
  printf("%d cases, %ld runs agree with C in X0 to X15, the flags and the memory, and %ld atomic ones were skipped as unaligned; %ld exchanges were made (%ld with a carry, %ld with an overflow)\\n", count, runs, skipped, made, carries, overflows);
}
''')
subprocess.run(["clang", "-arch", "arm64", "-O1", "-w", source, "-o", work / "memory"], check=True)
code = subprocess.run([work / "memory"]).returncode
print(f"{refused} refused, each narrow, a turn, or an arithmetic shift whose flags are read, without a form, with a register from X16 on, or with an index and an offset of more than 16 bits")
sys.exit(code)
