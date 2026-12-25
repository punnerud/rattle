#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Links a program without C that refers to more than 33 of macOS's calls, and runs it: our writer of executables gives
# each a stub, and the call of a stub far down the table reaches the right function.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 2 ] || { echo "usage: $0 RATTLE WORK" >&2; exit 2; }
rattle=$1
mkdir -p "$2"
work=$(mktemp -d "$2/stubs.XXXXXXXX")
libs=core,os,access,heap,global,alloc,std

"$rattle" object --baseline --target aarch64-macos --library-crates $libs --crate-name std \
  --output "$work/many_rows.rto" "$here/stubs/many_rows.rt"
"$rattle" link --unproved --target aarch64-macos --library-crates $libs --crate-name std --executable \
  --output "$work/many_rows" "$work/many_rows.rto"
codesign -v "$work/many_rows"
imports=$(xcrun dyld_info -imports "$work/many_rows" | grep -c 'from libSystem')
[ "$imports" -ge 33 ] || { echo "FAIL: $imports imports" >&2; exit 1; }
# `exec` keeps the shell's id.
status=0
bash -c 'echo $(($$ % 256)) > "$1"; exec "$2"' _ "$work/expected" "$work/many_rows" || status=$?
[ "$status" = "$(cat "$work/expected")" ] || { echo "FAIL: exited with $status, expected $(cat "$work/expected")" >&2; exit 1; }
echo "ok: $imports imports"

# More thread locals than our writer takes: without a proof `ld` writes the program, and nobody loses it.
"$rattle" object --baseline --target aarch64-macos --library-crates $libs --crate-name large_locals \
  --output "$work/large_locals.rto" "$here/stubs/large_locals.rt"
"$rattle" link --unproved --target aarch64-macos --library-crates $libs --crate-name large_locals --executable \
  --output "$work/large_locals" "$work/large_locals.rto"
status=0
"$work/large_locals" || status=$?
[ "$status" = 7 ] || { echo "FAIL: large_locals exited with $status, expected 7" >&2; exit 1; }
echo "ok: large thread locals go through ld"

# A program on std has pointers in its statics, which our writer can't fill: it has to come out through `ld`, and print.
printf 'fn main() {\n    let name = 7u32;\n    println!("hello {name} from println");\n}\n' > "$work/pr.rt"
echo 'pr pr.rt std' > "$work/pr.crates"
RATTLE_BIN=$rattle "$here/../../tools/rattle-mac/build.sh" "$work/pr.crates" -o "$work/pr" > "$work/pr.log" 2>&1
[ "$("$work/pr")" = "hello 7 from println" ] || { echo "FAIL: println ($work/pr.log)" >&2; exit 1; }
echo "ok: println"
