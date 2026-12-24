# SPDX-License-Identifier: Apache-2.0
"""Runs the lines that name a symbol on this processor, each with its last word filled in, to a symbol before it and to one
after it, and compares where it went, every register, the flags and the stack with what x86-64 says.

    symbols.py PROGRAM WORK
"""
import subprocess, sys
from pathlib import Path

program, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
asm, table, refused = [], [], 0
for line in subprocess.run([program], check=True, text=True, capture_output=True).stdout.splitlines():
    name, number, *own = line.split()
    if name == "near":
        at, to, *own = map(str, own); by = int(to) - int(at)
        if (own == ["refused"]) != (int(number) > 15 or by == 0x100000): raise SystemExit(f"accepted or refused: {line}")
        if own == ["refused"]: refused += 1; continue
        k = len(table)
        asm.append(f'''__asm__(".text\\n.globl _there{k}\\n.p2align 2\\n_case{k}:\\n str x19, [sp, #-16]!\\n mov x19, x0\\n"
"{''.join(f" ldp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2))}_there{k}:\\n .byte {','.join(own)}\\n"
"{''.join(f" stp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2))} ldr x19, [sp], #16\\n ret\\n");
extern void case{k}(W *); extern char there{k}[];
''')
        table.append(f'{{"near", near_, {number}, 0, case{k}, there{k} + ({by}), 0}},\n')
        continue
    if own == ["refused"]:
        if name != "address" or int(number) < 16: raise SystemExit(f"refused: {line}")
        refused += 1
        continue
    if name == "address" and int(number) > 15: raise SystemExit(f"accepted: {line}")
    # `BL` of itself, or a distance of 0.
    if own[-4:] != (["0", "0", "0", "148"] if name == "call" else ["0"] * 4): raise SystemExit(f"another last word: {line}")
    for back in (0, 1):
        k = len(table)
        there = f"_there{k}:\\n mov x17, #1\\n b _end{k}\\n"
        # X19 holds the state. X17 says at the end whether the symbol was reached.
        asm.append(f'''__asm__(".text\\n.globl _there{k}, _next{k}\\n.p2align 2\\n{there if back else ""}_case{k}:\\n stp x29, x30, [sp, #-32]!\\n str x19, [sp, #16]\\n mov x19, x0\\n"
" ldr x16, [x19, #128]\\n msr nzcv, x16\\n"
"{''.join(f" ldp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2))}"
" .byte {','.join(own[:-4])}\\n {f"bl _there{k}" if name == "call" else f".long _there{k} - _next{k}"}\\n_next{k}:\\n mov x17, #0\\n b _end{k}\\n{"" if back else there}_end{k}:\\n"
"{''.join(f" stp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2))}"
" mrs x16, nzcv\\n str x16, [x19, #128]\\n str x17, [x19, #136]\\n ldr x19, [sp, #16]\\n ldp x29, x30, [sp], #32\\n ret\\n");
extern void case{k}(W *); extern char there{k}[], next{k}[];
''')
        table.append(f'{{"{name}", {name}_, {number}, {back}, case{k}, there{k}, next{k}}},\n')
source = work / "symbols.c"
source.write_text('''#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t W;
enum { call_, jump_, address_, branch_, near_ };
''' + "".join(asm) + "static struct { const char *name; int op, n, back; void (*run)(W *); char *there, *next; } all[] = {\n" + "".join(table) + '''};
static int taken(int code, int v) {
  int n = v >> 3 & 1, z = v >> 2 & 1, c = v >> 1 & 1, o = v & 1, it = 0;
  switch (code / 2) {
    case 0: it = z; break; case 1: it = c; break; case 2: it = n; break; case 3: it = o; break;
    case 4: it = c && !z; break; case 5: it = n == o; break; case 6: it = n == o && !z; break;
  }
  return it ^ (code & 1);
}
int main(void) {
  static W stack[64]; W seed = 88172645463325252ull; long ran = 0;
  for (unsigned k = 0; k < sizeof all / sizeof *all; k++) for (int round = 0; round < 64; round++) {
    W before[18], after[18], want[18];
    for (int i = 0; i < 18; i++) { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; before[i] = seed; }
    before[4] = (W)&stack[32]; before[16] = (W)(round % 16) << 28;
    memset(stack, 0x55, sizeof stack); memcpy(after, before, sizeof after); memcpy(want, before, sizeof want);
    W top = stack[31];
    if (all[k].op != near_) want[17] = all[k].op != address_;
    if (all[k].op == call_) { want[4] -= 8; top = (W)all[k].next; }
    if (all[k].op == address_ || all[k].op == near_) want[all[k].n] = (W)all[k].there;
    if (all[k].op == branch_) want[17] = taken(all[k].n, round % 16);
    all[k].run(after); ran++;
    int bad = stack[31] != top;
    for (int i = 0; i < 64; i++) bad |= i != 31 && stack[i] != 0x5555555555555555ull;
    for (int i = 0; i < 18; i++) bad |= after[i] != want[i];
    if (bad) { printf("DIFFERS: %s %d back=%d flags=%x\\n", all[k].name, all[k].n, all[k].back, round % 16); return 1; }
  }
  printf("%zu cases, %ld runs agree\\n", sizeof all / sizeof *all, ran);
}
''')
subprocess.run(["clang", "-arch", "arm64", "-O1", "-o", str(work / "symbols"), str(source)], check=True)
code = subprocess.run([str(work / "symbols")]).returncode
print(f"{refused} refused")
sys.exit(code)
