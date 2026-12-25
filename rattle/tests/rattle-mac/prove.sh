#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# prove.sh WORK [CASE...]: checks that tools/rattle-mac/build.sh --prove gives the executable that was proved, and
# not selfbuild's unproved one. Prints a PASS or FAIL line per check and exits 1 if any fails. Cases (default: all):
#
#   std  M4.3's example on std (prove-std.crates), built with --prove and without it:
#        1. --prove exits 0, and OUT is the driver's executable, byte for byte (its --output, OUT.build/prove/);
#        2. every object that the driver lists (objects.tsv) is what its recorded words (NAME.object.words)
#           compile to when run again here, and std's words name the Mac's std that the driver laid (mac-std/);
#        3. both programs exit 42.
#   io   a proved hello on std (prove-io.crates), built with --prove and without it: both print
#        `Hello, world!`; with RATTLE_SHIM_LOG=2, neither makes a call through the runtime's shim.
#   c    the same crates and a C file that they don't call (prove-c.crates): the driver stops before the link
#        (--no-link), and build.sh links exactly the driver's objects, in its order (link.objects against
#        objects.tsv), and its runtime C half, with the C object; OUT exits 42 and the C constructor's line shows.
#   ffi  tests/ffi/rust/handles with its Rust crate (handles.crates), whose own crate calls Rust: a verdict for
#        aarch64-macos takes no foreign code, so the prover refuses it, build.sh exits 5 and writes no OUT. (If
#        a later prover takes it, OUT must link the driver's objects and exit 42.)
#
# RATTLE_BIN, STORE and JOBS go to build.sh, and RATTLE_PROVE_ARGS to the driver (e.g. "--threads 4 --cache DIR").
# The first --prove with a new rattle proves the library into the driver's cache: about an hour on 4 threads.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$here/../../tools/rattle-mac/build.sh
[ $# -ge 1 ] || { sed -n '5,29p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
work=$1; shift
cases=${*:-std io c ffi}
mkdir -p "$work" && work=$(cd "$work" && pwd)
RATTLE_BIN=${RATTLE_BIN:-$(command -v rattle || true)}
[ -x "$RATTLE_BIN" ] || { echo "prove.sh: no rattle (set RATTLE_BIN)" >&2; exit 2; }
export RATTLE_BIN
opts=(--jobs "${JOBS:-2}"); [ -z "${STORE:-}" ] || opts+=(--store "$STORE")
failed=0
check() { # NAME OK? TEXT
  if [ "$2" = 0 ]; then echo "PASS  $1: $3"; else echo "FAIL  $1: $3"; failed=1; fi
}
run() { (cd "$(dirname "$1")" && perl -e 'alarm 60; exec @ARGV' "$1" > /dev/null 2>&1 < /dev/null); echo $?; }
sha() { shasum -a 256 "$1" | cut -c 1-16; }

# again WORDS-FILE OUT: runs `rattle object` with the recorded words, --output OUT in place of the recorded one.
again() {
  local w=() line next_out=0
  while IFS= read -r line; do
    if [ $next_out = 1 ]; then w+=("$2"); next_out=0; continue; fi
    case $line in
      --output) w+=("$line"); next_out=1 ;;
      *) w+=("$line") ;;
    esac
  done < "$1"
  nice -n 10 "$RATTLE_BIN" object "${w[@]}" > "$2.log" 2>&1
}

for c in $cases; do
  case $c in
  std)
    d=$work/std
    rm -rf "$d"; mkdir -p "$d"
    "$build" "$here/prove-std.crates" -o "$d/app" --prove "${opts[@]}" > "$d/prove.build.log" 2>&1
    st=$?
    check std/prove "$st" "build.sh --prove exit $st ($d/prove.build.log)"
    [ $st = 0 ] || continue
    cmp -s "$d/app" "$d/app.build/prove/app"
    check std/driver-executable $? "OUT is the driver's executable, byte for byte (sha256 $(sha "$d/app"), $(sha "$d/app.build/prove/app"))"
    list=$d/app.build/prove/objects.tsv
    while IFS=$'\t' read -r kind name dir; do
      [ "$kind" = crate ] || continue
      words=$dir/$name.object.words
      [ -f "$words" ] || { check "std/object-$name" 1 "no $words"; continue; }
      again "$words" "$d/again-$name.rto"
      cmp -s "$d/again-$name.rto" "$dir/$name.rto"
      check "std/object-$name" $? "$name.rto ($(sha "$dir/$name.rto")) is what its recorded words compile to"
    done < "$list"
    stdir=$(awk -F '\t' '$1 == "crate" && $2 == "std" { print $3 }' "$list")
    grep -q '/mac-std/' "$stdir/std.object.words"
    check std/laid $? "std's object words name the laid std"
    "$build" "$here/prove-std.crates" -o "$d/app-unproved" "${opts[@]}" > "$d/unproved.build.log" 2>&1
    st=$?
    check std/unproved "$st" "build.sh without --prove exit $st ($d/unproved.build.log)"
    if [ $st = 0 ]; then
      s=$(run "$d/app-unproved"); [ "$s" = 42 ]; check std/unproved-runs $? "the unproved program exits $s"
    fi
    s=$(run "$d/app"); [ "$s" = 42 ]; check std/runs $? "the proved program exits $s"
    ;;
  io)
    d=$work/io
    rm -rf "$d"; mkdir -p "$d"
    "$build" "$here/prove-io.crates" -o "$d/hi" --prove "${opts[@]}" > "$d/prove.build.log" 2>&1
    st=$?
    check io/prove "$st" "build.sh --prove exit $st ($d/prove.build.log)"
    "$build" "$here/prove-io.crates" -o "$d/hi-unproved" "${opts[@]}" > "$d/unproved.build.log" 2>&1
    su=$?
    check io/unproved "$su" "build.sh without --prove exit $su ($d/unproved.build.log)"
    [ $st = 0 ] && [ $su = 0 ] || continue
    cmp -s "$d/hi" "$d/hi.build/prove/hi"
    check io/driver-executable $? "OUT is the driver's executable, byte for byte"
    for p in hi hi-unproved; do
      (cd "$d" && RATTLE_SHIM_LOG=2 perl -e 'alarm 60; exec @ARGV' "$d/$p" > "$d/$p.stdout" 2> "$d/$p.shim" < /dev/null)
      echo $? > "$d/$p.status"
    done
    [ "$(cat "$d/hi.status")" = 0 ] && [ "$(cat "$d/hi.stdout")" = "Hello, world!" ] &&
      [ "$(cat "$d/hi-unproved.status")" = 0 ] && [ "$(cat "$d/hi-unproved.stdout")" = "Hello, world!" ]
    check io/runs $? "both print Hello, world! and exit 0"
    ! grep -q '^rattle-shim: ' "$d/hi.shim" "$d/hi-unproved.shim"
    check io/no-shim $? "neither program makes a call through the shim"
    ;;
  c)
    d=$work/c
    rm -rf "$d"; mkdir -p "$d"
    "$build" "$here/prove-c.crates" -o "$d/app" --prove "${opts[@]}" > "$d/prove.build.log" 2>&1
    st=$?
    check c/prove "$st" "build.sh --prove exit $st ($d/prove.build.log)"
    [ $st = 0 ] || continue
    grep -q 'not linked (--no-link)' "$d/app.build/prove.log"
    check c/no-link $? "the driver stopped before the link"
    list=$d/app.build/prove/objects.tsv
    cmp -s <(awk -F '\t' '$1 == "crate" { print $3 "/" $2 ".rto" }' "$list") "$d/app.build/link.objects"
    check c/objects $? "rattle link took the driver's $(grep -c '^crate' "$list") objects, in its order"
    rt=$(awk -F '\t' '$1 == "runtime" { print $2 }' "$list")
    grep -q -- "$rt/shim.o" "$d/app.build/cc.cmd" && grep -q -- "$rt/threads.o" "$d/app.build/cc.cmd"
    check c/runtime $? "cc linked the driver's shim.o and threads.o ($rt)"
    s=$(cd "$d" && perl -e 'alarm 60; exec @ARGV' "$d/app" 2> "$d/app.stderr" > /dev/null < /dev/null; echo $?)
    [ "$s" = 42 ] && grep -q 'the C object is linked' "$d/app.stderr"
    check c/runs $? "the program exits $s, and its C constructor ran: $(cat "$d/app.stderr")"
    ;;
  ffi)
    d=$work/ffi
    rm -rf "$d"; mkdir -p "$d"
    "$build" "$here/handles.crates" -o "$d/handles" --prove "${opts[@]}" > "$d/prove.build.log" 2>&1
    st=$?
    list=$d/handles.build/prove/objects.tsv
    if [ $st = 5 ]; then
      [ ! -e "$d/handles" ]
      check ffi/refused $? "the prover refused it, build.sh exit 5, no OUT: $(grep -m1 '^error' "$d/handles.build/prove.log")"
    else
      check ffi/prove "$st" "build.sh --prove exit $st ($d/prove.build.log)"
      [ $st = 0 ] || continue
      grep -q -- '--no-link' "$d/handles.build/prove.log" || grep -q 'not linked (--no-link)' "$d/handles.build/prove.log"
      check ffi/no-link $? "the driver stopped before the link"
      cmp -s <(awk -F '\t' '$1 == "crate" { print $3 "/" $2 ".rto" }' "$list") "$d/handles.build/link.objects"
      check ffi/objects $? "rattle link took the driver's objects, in its order"
      s=$(run "$d/handles"); [ "$s" = 42 ]; check ffi/runs $? "the program exits $s"
    fi
    ;;
  *) echo "prove.sh: no case $c" >&2; exit 2 ;;
  esac
done
exit $failed
