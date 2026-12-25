#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# run.sh RATTLE OUT: runs one row of each class through the routines of `runtime::macos_arm64::named_object` on this
# Mac, before the compiler has a way to ask for them. A test, not a proof. RATTLE is a native compiler, OUT a new folder.
#
# `main.rt` is a program that calls `named_object` for every row and writes the object. `tests.c` calls its routines
# as MIR does (`call.s`). The object's A64 words come from the assembler that pushes (arm64/over's), which this lays
# over the x86 one in a copy of the tree. The routines are local symbols, so they are found by their offsets from
# `_main`, which holds because clang keeps the object's code in one piece.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../../../.." && pwd)
rattle=$1
mkdir -p "$2/driver"
out=$(cd "$2" && pwd)
tree=$out/tree/rattle
mkdir -p "$out/tree"
(cd "$repo/.." && git archive HEAD rattle) | tar -x -C "$out/tree"
cp "$tree"/compiler/backend/arm64/over/compiler/backend/x86/assembler/src/*.rt "$tree/compiler/backend/x86/assembler/src/"

python3 - "$tree" "$out/tree.crates" <<'PY'
import sys
tree, to = sys.argv[1], sys.argv[2]
rows = """core library/core
os library/os core
access library/access core os
global library/global core
alloc library/alloc core global
heap library/heap core access os
std library/std core access alloc global heap os
std_lemmas compiler/lemmas/std core std
goal_lemmas compiler/lemmas/goals core std_lemmas std
limits compiler/limits core goal_lemmas std
base compiler/base core goal_lemmas std_lemmas limits std
encoding compiler/encoding core base goal_lemmas std_lemmas limits std
pool compiler/pool core goal_lemmas limits std
object compiler/backend/object core base encoding goal_lemmas std_lemmas limits pool std
assembler compiler/backend/x86/assembler core object base goal_lemmas limits std
runtime_words compiler/backend/runtime/words core goal_lemmas std
runtime compiler/backend/runtime core object runtime_words assembler base goal_lemmas limits std
link compiler/backend/link core object base goal_lemmas std_lemmas limits pool std
macho_image compiler/backend/macho/image core link object base goal_lemmas pool std
macho compiler/backend/macho core link macho_image object goal_lemmas pool std"""
lines = []
for row in rows.split("\n"):
    name, folder, *deps = row.split()
    lines.append(" ".join([name, f"{tree}/{folder}/src/lib.rt", *deps]))
lines.append(f"harness {tree}/compiler/backend/runtime/darwin/tests/named/main.rt core runtime object macho base pool std")
open(to, "w").write("\n".join(lines) + "\n")
PY
nice python3 "$tree/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$tree" --crates "$out/tree.crates" \
  --stage1 "$rattle" --store "$out/store" --compile-target aarch64-macos --target harness --jobs 4 --link \
  > "$out/build.out" 2> "$out/build.err" || { tail -20 "$out/build.err"; exit 1; }
linked=$(sed -n 's/^ok .*linked: //p' "$out/build.out" | tail -1)

d=$out/driver
flags=(-arch arm64 -mmacosx-version-min=13.0 -O1)
for c in shim threads; do clang "${flags[@]}" -c "$tree/compiler/backend/runtime/darwin/$c.c" -o "$d/$c.o"; done
cp "$linked" "$d/make_rows.o"
clang -arch arm64 "$d/make_rows.o" "$d/shim.o" "$d/threads.o" -o "$d/make_rows"
"$d/make_rows" "$d/rows.o"

python3 - "$d" <<'PY'
import subprocess, sys
d = sys.argv[1]
syms = {}
for line in subprocess.run(["nm", d + "/rows.o"], capture_output=True, text=True, check=True).stdout.split("\n"):
    p = line.split()
    if len(p) == 3 and p[1] in "tT": syms[p[2].removeprefix("runtime.")] = int(p[0], 16)
assert syms["_main"] == 0
out = ['extern char rows_start[] __asm__("_main");', f'#define TEST_DIR "{d}"']
for name in "openat write lseek read fstat fcntl_getfd fcntl_setfd close getuid proc_pidpath sendto recvfrom".split():
    out.append(f"#define {name}_row (rows_start + {hex(syms[name])})")
out.append(f'#define setsockopt_reuse_row (rows_start + {hex(syms["setsockopt_reuseaddr"])})')
out.append(f'#define ioctl_fionbio_row (rows_start + {hex(syms["ioctl_fionbio"])})')
open(d + "/rows.h", "w").write("\n".join(out) + "\n")
PY
clang "${flags[@]}" -Wall -Werror -I"$d" "$here/tests.c" "$here/call.s" "$d/rows.o" "$d/shim.o" "$d/threads.o" -o "$d/rows_test"
"$d/rows_test" </dev/null
