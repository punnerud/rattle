# SPDX-License-Identifier: Apache-2.0
"""Runs the words that the encoder gives on this processor, and compares every register and flag with C.

    compare.py PROGRAM WORK
"""
import subprocess, sys
from pathlib import Path

program, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
rows, refused, asm, table = [], 0, [], []
for line in subprocess.run([program], check=True, text=True, capture_output=True).stdout.splitlines():
    words = line.split()
    value, bits, by = "0", 64, 0
    if words[0] == "int":
        _, form, bits, value, *words = words
        bits, by = int(bits), int(form == "by")
    elif words[1] == "const": value = words.pop(0)
    name, d, n, sets, *own = words
    if name == "ud2":  # It ends the process, so it isn't run.
        if own != ["0"] * 4: raise SystemExit(f"not UDF #0: {line}")
        continue
    narrow = bits < 32 and name not in ("cmp", "test", "sext", "mov")
    formless = name == "sext32" or name == "sar" and sets == "1" or name in ("shl", "shr", "sar", "rol") and int(value) % bits == 0
    formless |= name == "rol" and sets == "1" and int(value) % bits == 1
    formless |= name == "rorx" and int(value) % bits == 0 or name == "mulx" and bits == 32
    formless |= name == "andn" and sets == "1"
    if own == ["refused"]:
        if not formless and not narrow and (name, d) != ("callto", "4") and max(int(d), int(n)) < 16: raise SystemExit(f"refused: {line}")
        refused += 1
        continue
    if formless or narrow or (name, d) == ("callto", "4") or max(int(d), int(n)) > 15 and (name != "const" or int(d) > 15):
        raise SystemExit(f"accepted: {line}")
    k = len(table)
    body = f" .byte {','.join(own)}\\n"
    if name in ("jcc", "jmp"):  # X17 says whether it was taken, and goes in the state's last word.
        other, taken = " mov x17, #0\\n", " mov x17, #1\\n"
        body = f" b 5f\\n{taken} b 6f\\n5:\\n{body}{other}6:\\n" if sets == "1" else f"{body}{other} b 6f\\n{taken}6:\\n"
        body += " str x17, [x19, #136]\\n"
    # X19 holds the state. X0 to X15 and the flags come from it and go back.
    asm.append(f'''__asm__(".text\\n.p2align 2\\n_case{k}:\\n stp x29, x30, [sp, #-32]!\\n str x19, [sp, #16]\\n mov x19, x0\\n"
" ldr x16, [x19, #128]\\n msr nzcv, x16\\n adr x17, 1f\\n ldr x16, [x19, #136]\\n cbz x16, 2f\\n str x17, [x16]\\n2:\\n"
"{''.join(f" ldp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2))}"
"{body}1:\\n"
"{''.join(f" stp x{i}, x{i+1}, [x19, #{8*i}]\\n" for i in range(0, 16, 2))}"
" mrs x16, nzcv\\n str x16, [x19, #128]\\n ldr x19, [sp, #16]\\n ldp x29, x30, [sp], #32\\n ret\\n");
extern void case{k}(W *);
''')
    table.append(f'{{"{name}", {name}_, {d}, {n}, {sets}, {bits}, {by}, {value}ull, case{k}}},\n')
source = work / "check.c"
source.write_text('''#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t W;
enum { add_, or_, and_, sub_, xor_, cmp_, test_, inc_, dec_, adc_, sbb_, shl_, shr_, neg_, not_, mov_, const_, ret_, jcc_, jmp_, jmpto_, callto_, cmov_, setcc_, sext_, push_, pop_, imul_, imulby_, mul_, div_, shlx_, shrx_, rol_, tzcnt_, lzcnt_, blsi_, blsr_, andn_, bt_, rorx_, mulx_, bswap_, sar_ };
''' + "".join(asm) + "static struct { const char *name; int op, d, n, sets, bits, by; W value; void (*run)(W *); } all[] = {\n"
    + "".join(table) + '''};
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
  W edge[] = {0, 1, 2, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, 0xFFFFFFFFFFFFFFFF, 0xFFFFFFFF, 0x100000000, 0x80000000};
  int cases = sizeof all / sizeof *all; long runs = 0, carries = 0, overflows = 0, quotients = 0, long_ones = 0, carried_in = 0;
  srandom(1);
  for (int c = 0; c < cases; c++) for (int k = 0; k < 2000; k++) {
    W before[18], now[18], want[17], cell = 0;
    for (int i = 0; i < 16; i++) before[i] = (W)random() << 33 ^ (W)random() << 11 ^ random();
    if (k < 81) { before[all[c].d] = edge[k / 9]; before[all[c].n] = edge[k % 9]; }
    if (k % 7 == 0) before[all[c].n] = before[all[c].d];
    before[16] = (W)(k & 15) << 28; before[17] = 0;
    if (all[c].op == jmpto_ || all[c].op == callto_) before[17] = (W)&now[all[c].d];
    if (all[c].op == callto_) before[4] = (W)(&cell + 1);
    if (all[c].op == ret_) { before[4] = (W)&cell; before[17] = (W)&cell; }
    if (all[c].op == push_) before[4] = (W)(&cell + 1);
    if (all[c].op == pop_) { before[4] = (W)&cell; cell = before[5] ^ before[6] << 7; }
    if (all[c].op == div_) {  // x86 faults unless the quotient has room.
      W by = all[c].bits == 64 ? before[all[c].n] : before[all[c].n] & 0xFFFFFFFF;
      if (!by) continue;
      if (all[c].bits == 64) before[2] = k % 3 ? before[2] % by : 0;
      else before[2] = before[2] >> 32 << 32 | (before[2] & 0xFFFFFFFF) % by;
    }
    memcpy(want, before, sizeof want); memcpy(now, before, sizeof now);
    int bits = all[c].bits, up = 64 - bits; W low = ~(W)0 >> up;
    W a = before[all[c].d] & low, b = (all[c].by ? all[c].value : before[all[c].n]) & low, r = 0;
    __int128 s; int cf = 0, of = 0, writes = 1;
    __int128 sa = (int64_t)(a << up) >> up, sb = (int64_t)(b << up) >> up;
    switch (all[c].op) {
    case add_: r = (a + b) & low; cf = r < a; s = sa + sb; of = s != (int64_t)(r << up) >> up; break;
    case sub_: case cmp_: r = (a - b) & low; cf = a < b; s = sa - sb; of = s != (int64_t)(r << up) >> up;
      writes = all[c].op == sub_; break;
    case adc_: case sbb_: {
      int in = !(before[16] >> 29 & 1); unsigned __int128 all_of_it;
      if (all[c].op == adc_) { all_of_it = (unsigned __int128)a + b + in; s = sa + sb + in; }
      else { all_of_it = (unsigned __int128)a - b - in; s = sa - sb - in; }
      r = (W)all_of_it & low; cf = all_of_it >> bits & 1; of = s != (int64_t)(r << up) >> up; carried_in += in; break;
    }
    case or_: r = a | b; break;
    case and_: r = a & b; break;
    case test_: r = a & b; writes = 0; break;
    case xor_: r = a ^ b; break;
    case inc_: r = (a + 1) & low; of = r == (W)1 << (bits - 1); break;
    case dec_: r = (a - 1) & low; of = a == (W)1 << (bits - 1); break;
    case neg_: r = -a & low; cf = a != 0; of = a == (W)1 << (bits - 1); break;
    case not_: r = ~a & low; break;
    case shl_: { int by = b % bits; r = a << by & low; cf = a >> (bits - by) & 1; of = (r >> (bits - 1) & 1) ^ cf; break; }
    case shr_: { int by = b % bits; r = a >> by; cf = a >> (by - 1) & 1; of = a >> (bits - 1) & 1; break; }
    case sar_: r = (W)(sa >> b % bits) & low; break;
    case mov_: r = b; break;
    case bswap_: r = __builtin_bswap64(a) >> up; break;
    case rol_: { int by = b % bits; r = (a << by | a >> (bits - by)) & low; cf = r & 1; break; }
    case shlx_: r = b << before[all[c].value] % bits & low; break;
    case shrx_: r = b >> before[all[c].value] % bits; break;
    case tzcnt_: for (r = 0; r < bits && !(b >> r & 1); r++); break;
    case lzcnt_: for (r = 0; r < bits && !(b >> (bits - 1 - r) & 1); r++); break;
    case blsi_: r = b & -b & low; break;
    case blsr_: r = b & (b - 1) & low; break;
    case andn_: r = b & ~before[all[c].value] & low; break;
    case rorx_: { int by = all[c].value % bits; r = (b >> by | b << (bits - by)) & low; break; }
    case mulx_: { unsigned __int128 all_of_it = (unsigned __int128)before[2] * b; want[all[c].value] = (W)all_of_it; r = (W)(all_of_it >> 64); break; }
    case bt_: writes = 0; cf = a >> before[all[c].n] % bits & 1; want[16] = (want[16] & ~((W)1 << 29)) | (W)!cf << 29; break;
    case imul_: case imulby_: {
      if (all[c].op == imulby_) { a = b; b = all[c].value & low; }
      sa = (int64_t)(a << up) >> up; sb = (int64_t)(b << up) >> up;
      s = sa * sb; r = (W)s & low; cf = of = s != (int64_t)(r << up) >> up; break;
    }
    case mul_: {
      unsigned __int128 all_of_it = (unsigned __int128)a * b;
      r = (W)all_of_it; want[2] = (W)(all_of_it >> 64); cf = of = want[2] != 0; break;
    }
    case div_: {
      unsigned __int128 dividend = (unsigned __int128)(before[2] & low) << bits | a;
      r = dividend / b; want[2] = dividend % b; quotients++; long_ones += bits == 64 && before[2]; break;
    }
    case cmov_: r = taken(all[c].value, before[16]) ? b : a; break;
    case sext_: r = (W)(int64_t)sb; break;
    case setcc_: r = (a & ~(W)0xFF) | taken(all[c].value, before[16]); break;
    case const_: r = all[c].value; break;
    case jcc_: case jmp_: case jmpto_: writes = 0; break;
    case callto_: writes = 0; want[4] -= 8; break;
    case push_: writes = 0; want[4] -= 8; break;
    case pop_: want[4] += 8; r = cell; break;
    case ret_: writes = 0; want[4] += 8; break;
    }
    if (writes) want[all[c].d] = r;
    int has_flags = all[c].op <= neg_ && (all[c].sets || all[c].op == cmp_ || all[c].op == test_);
    if (has_flags) { want[16] = flags(r, bits, cf, of); carries += cf; overflows += of; }
    if (all[c].op == rol_ && all[c].sets) want[16] = (want[16] & ~((W)1 << 29)) | (W)!cf << 29;  // The others stay.
    int product = all[c].op >= imul_ && all[c].op <= mul_;
    if (product) { want[16] = (W)!cf << 29 | (W)of << 28; carries += cf; overflows += of; }
    all[c].run(now);
    if ((all[c].op == tzcnt_ || all[c].op == lzcnt_) && all[c].sets)  // CF says that the source is zero. SF and OF are undefined.
      want[16] = (now[16] & (W)9 << 28) | (W)(r == 0) << 30 | (W)(b != 0) << 29;
    if ((all[c].op == blsi_ || all[c].op == blsr_) && all[c].sets) {  // ZF, SF and OF; nobody may read CF then.
      want[16] = flags(r, bits, 0, 0); now[16] |= (W)1 << 29; }
    if (all[c].op == div_) now[16] = want[16];  // No flag is defined after it.
    if ((all[c].op == adc_ || all[c].op == sbb_) && !all[c].sets) now[16] = want[16];  // Its words use C, and nobody reads the flags later.
    if (product) now[16] &= (W)3 << 28;  // ZF and SF are undefined after a product.
    if (all[c].op == inc_ || all[c].op == dec_) { now[16] |= (W)1 << 29; want[16] |= (W)1 << 29; }  // Nobody may read CF then.
    if ((all[c].op == shl_ || all[c].op == shr_) && b % bits > 1) { now[16] |= (W)1 << 28; want[16] |= (W)1 << 28; }  // OF is undefined then.
    int right = 1;
    if (all[c].op == jcc_) right = now[17] == taken(all[c].d, before[16]);
    if (all[c].op == jmp_) right = now[17] == 1;
    if (all[c].op == jmpto_) { right = now[all[c].d] != before[all[c].d]; want[all[c].d] = now[all[c].d]; }
    if (all[c].op == push_) right = cell == before[all[c].d];
    // The target is right after the call, so it is also the return address.
    if (all[c].op == callto_) { right = cell && cell == now[all[c].d]; want[all[c].d] = cell; }
    if (!right || memcmp(now, want, sizeof want)) {
      printf("%s X%d, X%d, %d bits, constant %d %llx (flags read: %d) differs from C\\n", all[c].name, all[c].d, all[c].n, all[c].bits,
          all[c].by, all[c].value, all[c].sets);
      return 1;
    }
    runs++;
  }
  printf("%d cases, %ld runs agree with C in X0 to X15 and the flags (%ld with a carry, %ld with an overflow, %ld with one carried in, %ld divisions, %ld of 128 bits)\\n",
      cases, runs, carries, overflows, carried_in, quotients, long_ones);
}
''')
subprocess.run(["clang", "-arch", "arm64", "-O1", "-w", source, "-o", work / "check"], check=True)
code = subprocess.run([work / "check"]).returncode
print(f"{refused} refused, each without a form or with a register from X16 on")
sys.exit(code)
