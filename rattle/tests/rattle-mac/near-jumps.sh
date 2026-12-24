#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# near-jumps.sh WORK: the compiler's own ARM64 assembler at the limit of a jump in one word. A function of 128 MiB less
# four bytes has jumps that reach from one end to the other. One of 128 MiB is refused with those, so the compiler writes
# it again with the long ones, which have to be right too. Then programs whose calls go over 128 MiB of other code: our
# linker names the function whose calls don't reach, and with the long calls of --far-calls the program is right.
# RATTLE_BIN, STORE and JOBS are those of run.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
rattle=$(cd "$here/../.." && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/near-jumps.XXXXXXXX")
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")

# The assembler for ARM64 is the shared crate with other files in it.
cp -R "$rattle/compiler/backend/x86/assembler" "$work/assembler"
cp -R "$rattle/compiler/backend/arm64/over/compiler/backend/x86/assembler/src/" "$work/assembler/src/"
python3 -B - "$here" "$work" > "$work/near.crates" <<'PYTHON'
import sys
here, work = sys.argv[1:]
sys.path.insert(0, here)
from macho_link import LIBRARY, ROOT, dependencies
done = set(LIBRARY)


def add(folder, name):
    if name in done: return
    done.add(name)
    below = list(dependencies(folder, name))
    for it in below: add(*it)
    root = f"{work}/assembler" if name == "assembler" else ROOT / folder
    print(name, f"{root}/src/lib.rt", *dict.fromkeys(["core", *(it for _, it in below)]))


for folder in ("macho", "link", "x86/assembler"): add("compiler/backend/" + folder, folder.split("/")[-1])
PYTHON
echo "near_jumps $here/near-jumps/main.rt assembler base link macho object pool std" >> "$work/near.crates"

"$rattle/tools/rattle-mac/build.sh" "$work/near.crates" -o "$work/near-jumps" "${options[@]}" > "$work/build.log" 2>&1 \
  || { cat "$work/build.log"; echo "near-jumps: FAIL: it wasn't built"; exit 1; }
"$work/near-jumps" || { echo "near-jumps: FAIL"; exit 1; }
mkdir "$work/programs"
"$work/near-jumps" "$work/programs" || { echo "near-jumps: FAIL: calls over other code"; exit 1; }
for name in small small-far large-far; do
  chmod +x "$work/programs/$name"
  status=0
  "$work/programs/$name" one || status=$?  # the name and one word: main counts from 2 up to 43
  [ "$status" = 43 ] || { echo "near-jumps: FAIL: $name ends with $status, not 43"; exit 1; }
  echo "$name: 41 calls came back right"
done
rm -rf "$work"
echo 'near-jumps: PASS'
