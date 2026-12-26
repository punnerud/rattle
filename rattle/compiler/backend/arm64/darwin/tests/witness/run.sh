#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# run.sh RATTLE OUT: builds `main.rt`, the program that meets T's premises (lemmas/NamedProgram.antt), for
# aarch64-macos, and runs it on this Mac. A test, not a proof: the build has no verdict. RATTLE is a native compiler,
# OUT a new folder.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../../../.." && pwd)
rattle=$1
mkdir -p "$2"
out=$(cd "$2" && pwd)
printf 'core %s/library/core/src/lib.rt\nos %s/main.rt core\n' "$repo" "$here" > "$out/tree.crates"
nice python3 -B "$repo/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$repo" --crates "$out/tree.crates" \
  --stage1 "$rattle" --store "$out/store" --compile-target aarch64-macos --target os --jobs 4 --link \
  > "$out/build.out" 2> "$out/build.err" || { tail -20 "$out/build.err"; exit 1; }
linked=$(sed -n 's/^ok .*linked: //p' "$out/build.out" | tail -1)
flags=(-arch arm64 -mmacosx-version-min=13.0 -O1)
for c in shim threads; do clang "${flags[@]}" -c "$repo/compiler/backend/runtime/darwin/$c.c" -o "$out/$c.o"; done
cp "$linked" "$out/os.o"
clang -arch arm64 "$out/os.o" "$out/shim.o" "$out/threads.o" -o "$out/witness"
printed=$("$out/witness"; echo "status $?")
[ "$printed" = $'hi\nstatus 0' ] || { echo "wrong: $printed"; exit 1; }
echo ok
