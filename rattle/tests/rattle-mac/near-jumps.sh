#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# near-jumps.sh WORK: the compiler's own ARM64 assembler at the limit of a jump in one word. A function of 128 MiB less
# four bytes has jumps that reach from one end to the other. One of 128 MiB is refused with those, so the compiler writes
# it again with the long ones, which have to be right too. RATTLE_BIN, STORE and JOBS are those of run.sh.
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
while read -r name root needs; do
  echo "$name $rattle/$root $needs"
done > "$work/near.crates" <<'CRATES'
std_lemmas compiler/lemmas/std/src/lib.rt core std
goal_lemmas compiler/lemmas/goals/src/lib.rt core std_lemmas std
limits compiler/limits/src/lib.rt core goal_lemmas std
base compiler/base/src/lib.rt core goal_lemmas std_lemmas limits std
encoding compiler/encoding/src/lib.rt core base goal_lemmas std_lemmas limits std
pool compiler/pool/src/lib.rt core goal_lemmas limits std
object compiler/backend/object/src/lib.rt core base encoding goal_lemmas std_lemmas limits pool std
CRATES
echo "assembler $work/assembler/src/lib.rt core object base goal_lemmas limits std" >> "$work/near.crates"
echo "near_jumps $here/near-jumps/main.rt assembler std" >> "$work/near.crates"

"$rattle/tools/rattle-mac/build.sh" "$work/near.crates" -o "$work/near-jumps" "${options[@]}" > "$work/build.log" 2>&1 \
  || { cat "$work/build.log"; echo "near-jumps: FAIL: it wasn't built"; exit 1; }
"$work/near-jumps" || { echo "near-jumps: FAIL"; exit 1; }
rm -rf "$work"
echo 'near-jumps: PASS'
