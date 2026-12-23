#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# retry-loop.sh WORK: builds a program that updates words with fetch_and, fetch_or and fetch_xor, with the
# baseline, runs it, and checks that each retry loop's first load is an acquire. Only the library's crates may
# declare these, and ours don't, so the program stands in for `core`. RATTLE_BIN is that of run.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
rattle=${RATTLE_BIN:-rattle}
backend=$here/../../compiler/backend
mkdir -p "$1"
work=$(mktemp -d "$1/retry-loop.XXXXXXXX")
crate=(--crate-name core --library-crates core --target aarch64-macos)
"$rattle" object --baseline "${crate[@]}" --output "$work/core.object" \
  "$backend/codegen/quick/tests/fetches/sample/src/main.rt"
"$rattle" link --unproved "${crate[@]}" --output "$work/linked.o" "$work/core.object"
cc -arch arm64 -O2 -o "$work/fetches" "$work/linked.o" "$backend/runtime/darwin/shim.c" "$backend/runtime/darwin/threads.c"
result=0
"$work/fetches" || result=$?
[ "$result" = 42 ] || { echo "FAIL: the program gave $result, not 42" >&2; exit 1; }
# Six for each of the ten types, and three where two threads race.
python3 -B "$here/retry_loop.py" "$work/fetches" 63
