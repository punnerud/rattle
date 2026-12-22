# SPDX-License-Identifier: Apache-2.0
"""Runs the loads and stores that the encoder gives on this processor, and compares registers, flags and memory with C.

    memory.py PROGRAM WORK
"""
import subprocess, sys
from pathlib import Path

program, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
refused, code, table = 0, [], []
for line in subprocess.run([program], check=True, text=True, capture_output=True).stdout.splitlines():
    name, bits, t, form, base, index, scale, by, *own = line.split()
    t, base, index, by = int(t), int(base), int(index), int(by)
    used = [t] + [base] * (form != "scaled") + [index] * (form != "base")
    fits = max(used) < 16 and (form == "base" or -65536 < by < 65536 or -256 <= by < 256)
    if (own == ["refused"]) == fits: raise SystemExit(f"{'refused' if fits else 'accepted'}: {line}")
    if not fits:
        refused += 1
        continue
    k = len(table)
    code += own + ["192", "3", "95", "214"] + ["0"] * (16 - len(own))  # with a RET after them
    forms = {"base": 0, "indexed": 1, "scaled": 2}
    table.append(f'{{"{line[:60]}", {int(name == "store")}, {int(bits) // 8}, {t}, {forms[form]}, {base}, {index}, {scale}, {by}ll}},\n')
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
static struct { const char *name; int stores, size, t, form, base, index, scale; int64_t by; } all[] = {
''' + "".join(table) + '''};
int main(void) {
  static unsigned char cell[64], was[64], hope[64];
  int count = sizeof all / sizeof *all; long runs = 0;
  srandom(1);
  for (int c = 0; c < count; c++) for (int k = 0; k < 40; k++) {
    W now[17], want[17], at = (W)&cell[16 + k % 9], value = 0;
    int a = all[c].base, i = all[c].index, s = all[c].scale;
    for (int j = 0; j < 16; j++) now[j] = (W)random() << 33 ^ (W)random() << 11 ^ random();
    for (int j = 0; j < 64; j++) cell[j] = random();
    now[16] = (W)(k & 15) << 28;
    /* The registers get what makes the address land in the cell. One register for both only comes near. */
    if (all[c].form == 0) now[a] = at - all[c].by;
    else if (all[c].form == 2) now[i] = (at - all[c].by) / s;
    else if (a == i) now[a] = (at - all[c].by) / (1 + s);
    else now[a] = at - all[c].by - now[i] * s;
    at = all[c].by + (all[c].form == 2 ? 0 : now[a]) + (all[c].form == 0 ? 0 : now[i] * s);
    memcpy(want, now, sizeof want); memcpy(hope, cell, 64);
    if (at < (W)cell || at + 8 > (W)cell + 64) { printf("the test is wrong: %s\\n", all[c].name); return 2; }
    if (all[c].stores) memcpy(hope + (at - (W)cell), &now[all[c].t], all[c].size);
    else { memcpy(&value, (void *)at, all[c].size); want[all[c].t] = value; }
    run(now, cases + 20 * c);
    if (memcmp(now, want, sizeof want) || memcmp(cell, hope, 64)) { printf("%s differs from C\\n", all[c].name); return 1; }
    runs++;
  }
  printf("%d cases, %ld runs agree with C in X0 to X15, the flags and the memory\\n", count, runs);
}
''')
subprocess.run(["clang", "-arch", "arm64", "-O1", "-w", source, "-o", work / "memory"], check=True)
code = subprocess.run([work / "memory"]).returncode
print(f"{refused} refused, each with a register from X16 on, or an index and an offset of more than 16 bits")
sys.exit(code)
