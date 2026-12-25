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
