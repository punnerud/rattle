#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# link.sh PROG.o OUT [CC_ARG...]: makes the signed arm64 macOS executable OUT of a Mach-O object
# (MH_OBJECT) that `rattle link --target aarch64-macos` wrote, or anything else that goes through
# link::link_macho_object. This is P3.9's link path:
#
#   cc -arch arm64 PROG.o shim.o threads.o -o OUT && codesign -v OUT
#
# without shim.o and threads.o where no relocation of PROG.o names a `rattle_` function and there is no CC_ARG.
#
# shim.o is the Linux-over-libSystem shim (compiler/backend/runtime/darwin/shim.c), built here
# unless SHIM_O names one. threads.o is the macOS runtime's C half (compiler/backend/runtime/darwin/
# threads.c: rattle_darwin_start, pages, wait/wake, spawn), which the runtime's start calls, built
# here unless THREADS_O names one. ld adds dyld, libSystem, LC_MAIN at the object's `_main` (the
# runtime's start) and the ad hoc signature, so nothing may patch OUT afterwards. The intermediate
# files go in LINK_DIR (default: OUT's folder). Extra arguments go to cc, after the objects: for a
# program that calls C, the C objects or libraries.
#
# Do not give OUT a name that ends in `.app`: macOS kills such a file at exec (exit 137).

set -euo pipefail
if [ $# -lt 2 ]; then echo "usage: link.sh PROG.o OUT [CC_ARG...]" >&2; exit 2; fi
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$here/../../.." && pwd)
object=$1 out=$2
shift 2
fail() { echo "error: link.sh: $*" >&2; exit 1; }

[ -f "$object" ] || fail "no object $object"
case $out in *.app) fail "$out ends in .app, which macOS kills at exec" ;; esac
# MH_MAGIC_64 (0xfeedfacf) little-endian, CPU_TYPE_ARM64 (0x0100000c), MH_OBJECT (1).
head=$(od -An -v -t x4 -N 16 "$object" | tr -s ' ' | sed 's/^ //')
[ "$head" = "feedfacf 0100000c 00000000 00000001" ] ||
  fail "$object is not an arm64 Mach-O object (header words: $head)"

work=${LINK_DIR:-$(dirname "$out")}
mkdir -p "$work"
if [ -n "${SHIM_O:-}" ]; then
  shim=$SHIM_O
  [ -f "$shim" ] || fail "no shim object $shim"
else
  shim_c=$root/compiler/backend/runtime/darwin/shim.c
  [ -f "$shim_c" ] || fail "missing $shim_c"
  shim=$work/shim.o
  clang -arch arm64 -Wall -Werror -O2 -c "$shim_c" -o "$shim"
fi

if [ -n "${THREADS_O:-}" ]; then
  threads=$THREADS_O
  [ -f "$threads" ] || fail "no threads object $threads"
else
  threads_c=$root/compiler/backend/runtime/darwin/threads.c
  [ -f "$threads_c" ] || fail "missing $threads_c"
  threads=$work/threads.o
  clang -arch arm64 -Wall -Werror -O2 -c "$threads_c" -o "$threads"
fi

rm -f "$out"
# Each of the runtime's C files only if something names one of its functions (tools/rattle-mac/c_halves.py).
needed=$(python3 "$root/tools/rattle-mac/c_halves.py" need "$shim" "$threads" "$object") || fail "c_halves.py failed"
halves=()
# CC_ARG may be C objects that name them: then both, as before.
if [ "$#" != 0 ]; then halves=("$shim" "$threads")
else
  while read -r half symbol from; do
    [ -n "$half" ] || continue
    if [ "$half" = shim.c ]; then halves+=("$shim"); else halves+=("$threads"); fi
    echo "link.sh: $half, asked for by $symbol in $from" >&2
  done <<< "$needed"
fi
cc -arch arm64 "$object" ${halves[@]+"${halves[@]}"} -o "$out" "$@"
codesign -v "$out" || fail "codesign -v rejects $out"
