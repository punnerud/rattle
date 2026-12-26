#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# prove.sh WORK [CASE...]: checks that tools/rattle-mac/build.sh --prove gives the executable that was proved, and
# not selfbuild's unproved one. Prints a PASS or FAIL line per check and exits 1 if any fails. Cases (default: all):
#
#   std  M4.3's example on std (prove-std.crates), built with --prove and without it:
#        1. --prove exits 0, and OUT is the driver's executable, byte for byte (its --output, OUT.build/prove/);
#        2. the verdict wrote it, and no source was compiled again;
#        3. both programs exit 42.
#   changed  two crates without std, one of whose sources becomes another program when the verdict has ended. The
#        driver's program is still the proved one and exits 42. With --objects, which compiles the sources, the
#        driver refuses and leaves no program.
#   o3   one crate without std, built with -O3 and without: both exit with the same status, and the verdict's note
#        counts at least one function from each of O3, Quick and the baseline generator. The program has a function
#        too large for O3.
#   io   a proved hello on std (prove-io.crates), built with --prove and without it: both print
#        `Hello, world!`; with RATTLE_SHIM_LOG=2, the proved one's write goes through the runtime's shim (the
#        Linux-call layer) and the unproved one's doesn't (std's libSystem layer).
#   c    the same crates and a C file that they don't call (prove-c.crates): the driver stops before the link
#        (--no-link), and build.sh links exactly the driver's objects, in its order (link.objects against
#        objects.tsv), and its runtime C half, with the C object; OUT exits 42 and the C constructor's line shows.
#        Every object that the driver lists is what its recorded words (NAME.object.words) compile to when run
#        again here, and std's words have --feature std/linux-calls, the feature it was proved with; without that
#        feature, std compiles to other bytes, and those are the unproved build's std (its selfbuild store): the
#        proved build has the Linux-call layer, the unproved one libSystem's.
#   ffi  tests/ffi/rust/handles with its Rust crate (handles.crates), whose own crate calls Rust: a verdict for
#        aarch64-macos takes no foreign code, so the prover refuses it, build.sh exits 5 and writes no OUT. (If
#        a later prover takes it, OUT must link the driver's objects and exit 42.)
#   locals  a program without std with 8192 bytes of thread locals (stubs/large_locals.rt): the verdict holds, and
#        the writer of executables refuses it by name, with its size and the limit.
#
# RATTLE_BIN, STORE and JOBS go to build.sh, and RATTLE_PROVE_ARGS to the driver (e.g. "--threads 4 --cache DIR").
# The first --prove with a new rattle proves the library into the driver's cache: about an hour on 4 threads.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$here/../../tools/rattle-mac/build.sh
[ $# -ge 1 ] || { sed -n '5,35p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
work=$1; shift
cases=${*:-changed o3 std io c ffi locals}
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

# again WORDS-FILE OUT [drop-feature]: runs `rattle object` with the recorded words, --output OUT in place of the
# recorded one; with drop-feature, without --feature and its value.
again() {
  local w=() line skip=0 next_out=0
  while IFS= read -r line; do
    if [ $next_out = 1 ]; then w+=("$2"); next_out=0; continue; fi
    if [ $skip = 1 ]; then skip=0; continue; fi
    case $line in
      --output) w+=("$line"); next_out=1 ;;
      --feature) if [ "${3:-}" = drop-feature ]; then skip=1; else w+=("$line"); fi ;;
      *) w+=("$line") ;;
    esac
  done < "$1"
  nice -n 10 "$RATTLE_BIN" object "${w[@]}" > "$2.log" 2>&1
}

# answers CRATE FUNCTION GOAL...: a proof that leaves these goals to the solver
answers() {
  local crate=$1 function=$2 goal
  shift 2
  printf '%s\n' 'from RattleGenerated.Prelude use ThisTarget' 'mod proofs ⦃this_target : ThisTarget⦄ where'
  for goal; do echo "from Rattle.$crate.crate.needs use $function-$goal-goal"; done
  for goal; do printf '%s\n' "pub $function-$goal {𝓁} : $function-$goal-goal {𝓁}" "$function-$goal known = grind_qf"; done
}

for c in $cases; do
  case $c in
  locals)
    d=$work/locals driver=${RATTLE_PROVE:-$here/../../tools/prove/rattle-prove}
    rm -rf "$d"; mkdir -p "$d"
    cp "$here/stubs/large_locals.rt" "$d/app.rt"
    # shellcheck disable=SC2086
    "$driver" --rattle "$RATTLE_BIN" --work "$d/work" --library-crates core,global ${RATTLE_PROVE_ARGS:-} \
      --output "$d/app" app="$d/app.rt" > "$d/prove.log" 2>&1
    st=$?
    [ $st != 0 ] && [ ! -e "$d/app" ] &&
      grep -q 'thread locals take 8192 bytes, and a verified program for aarch64-macos may have at most 4096' "$d/prove.log"
    check locals/refused $? "exit $st, refused by name, and no program ($d/prove.log)"
    ;;
  changed)
    d=$work/changed driver=${RATTLE_PROVE:-$here/../../tools/prove/rattle-prove}
    rm -rf "$d"; mkdir -p "$d"
    answers low next overflow_add-result returns > "$d/low.Lib.antt"
    answers app main next-requires > "$d/app.Lib.antt"
    echo '#![total] fn main() -> u8 { low::next(41) }' > "$d/app.rt"
    # A compiler whose verdict, once it holds, is followed by another low.rt.
    cat > "$d/rattle" << 'END'
#!/bin/bash
"$RATTLE_BIN" "$@" || exit
[ "$1" != verdict ] || echo '#![total] pub fn next(n: u8) -> u8 { n - 34 }' > "$CHANGED"
END
    chmod +x "$d/rattle"
    for way in mir objects; do
      echo '#![total] pub fn next(n: u8) -> u8 requires { n < 42 } ensures { result ≤ 42 } { n + 1 }' > "$d/low.rt"
      more=(); [ $way = mir ] || more=(--objects "$d/objects.tsv")
      # shellcheck disable=SC2086
      CHANGED=$d/low.rt "$driver" --rattle "$d/rattle" --work "$d/$way" --library-crates core,global ${RATTLE_PROVE_ARGS:-} \
        --proof low/Lib.antt="$d/low.Lib.antt" --proof app/Lib.antt="$d/app.Lib.antt" --output "$d/app-$way" \
        ${more[@]+"${more[@]}"} low="$d/low.rt" app="$d/app.rt",low > "$d/$way.log" 2>&1
      st=$?
      grep -q 'n - 34' "$d/low.rt"
      check "changed/$way-changed" $? "the source changed after the verdict"
      if [ $way = mir ]; then
        check changed/mir "$st" "the driver exits $st ($d/$way.log)"
        s=$(run "$d/app-$way"); [ "$s" = 42 ]; check changed/mir-runs $? "the program is the proved one and exits $s"
        grep -qF 'app: the baseline generator made this program' "$d/mir.log"
        check changed/mir-says-generator $? "the driver says which generator made the program"
        (cd "$d" && shasum -a 256 -c "app-$way.sha256" > /dev/null) && grep -q '^# compiler [0-9a-f]\{64\}$' "$d/app-$way.sha256" &&
          grep -q '^# verdict [0-9a-f]\{64\}$' "$d/app-$way.sha256"
        check changed/mir-sha256 $? "$d/app-$way.sha256 fits the program"
      else
        [ "$st" != 0 ] && [ ! -e "$d/app-$way" ] && grep -q 'low: a source changed after the proofs began' "$d/$way.log"
        check changed/objects $? "the driver refuses with exit $st, and there is no program"
      fi
    done
    # A build that compiles the sources again uses the baseline generator. The options of the other two are refused at once.
    for way in "--fuel 3" --no-fallback; do
      tag=${way%% *}
      # shellcheck disable=SC2086
      "$driver" $way --rattle "$d/rattle" --work "$d/refused$tag" --output "$d/app$tag" low="$d/low.rt" app="$d/app.rt",low \
        > "$d/refused$tag.log" 2>&1
      st=$?
      [ "$st" = 2 ] && [ ! -e "$d/app$tag" ] && grep -qF -- "$tag isn't available with a proof for aarch64-macos yet" "$d/refused$tag.log" &&
        ! grep -qF -- ': contracts' "$d/refused$tag.log"
      check "changed/refuses$tag" $? "exit $st, with no proof checked and no program ($d/refused$tag.log)"
    done
    "$build" "$here/prove-std.crates" -o "$d/app-quick" --prove --quick > "$d/refused-quick.log" 2>&1
    st=$?
    [ "$st" != 0 ] && [ ! -e "$d/app-quick" ] && grep -qF -- '--quick cannot be combined with --prove' "$d/refused-quick.log"
    check changed/refuses--quick $? "exit $st, and no program ($d/refused-quick.log)"
    ;;
  o3)
    d=$work/o3 driver=${RATTLE_PROVE:-$here/../../tools/prove/rattle-prove}
    rm -rf "$d"; mkdir -p "$d"
    bash "$here/o3.sh" > "$d/app.rt"
    for way in -O3 --baseline; do
      # shellcheck disable=SC2086
      "$driver" $way --notes --rattle "$RATTLE_BIN" --work "$d/work$way" ${RATTLE_PROVE_ARGS:-} --output "$d/app$way" \
        app="$d/app.rt",core > "$d/$way.log" 2>&1
      check "o3/prove$way" $? "the driver with $way ($d/$way.log)"
    done
    a=$(run "$d/app-O3") b=$(run "$d/app--baseline")
    [ -x "$d/app-O3" ] && [ "$a" = "$b" ]; check o3/same $? "exit $a with -O3, $b without"
    grep -qE 'generators: [1-9][0-9]* functions from O3, [1-9][0-9]* from Quick, [1-9][0-9]* from the baseline' "$d/-O3.log"
    check o3/generators $? "$(grep -o 'generators: .*' "$d/-O3.log")"
    ;;
  std)
    d=$work/std
    rm -rf "$d"; mkdir -p "$d"
    "$build" "$here/prove-std.crates" -o "$d/app" --prove "${opts[@]}" > "$d/prove.build.log" 2>&1
    st=$?
    check std/prove "$st" "build.sh --prove exit $st ($d/prove.build.log)"
    [ $st = 0 ] || continue
    cmp -s "$d/app" "$d/app.build/prove/app"
    check std/driver-executable $? "OUT is the driver's executable, byte for byte (sha256 $(sha "$d/app"), $(sha "$d/app.build/prove/app"))"
    ! grep -qE '^rattle-prove: [a-z_]+: (object|link)$' "$d/app.build/prove.log" && [ ! -e "$d/app.build/prove/objects.tsv" ]
    check std/from-mir $? "the verdict wrote it, with no compile step after it"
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
    grep -q '^rattle-shim: write(0x1, ' "$d/hi.shim"
    check io/proved-shim $? "the proved program's write goes through the shim: $(grep -m1 '^rattle-shim: ' "$d/hi.shim")"
    ! grep -q '^rattle-shim: ' "$d/hi-unproved.shim"
    check io/unproved-libsystem $? "the unproved program makes no call through the shim ($(grep -c '^rattle-shim: ' "$d/hi-unproved.shim") lines)"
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
    while IFS=$'\t' read -r kind name dir; do
      [ "$kind" = crate ] || continue
      words=$dir/$name.object.words
      [ -f "$words" ] || { check "c/object-$name" 1 "no $words"; continue; }
      again "$words" "$d/again-$name.rto"
      cmp -s "$d/again-$name.rto" "$dir/$name.rto"
      check "c/object-$name" $? "$name.rto ($(sha "$dir/$name.rto")) is what its recorded words compile to"
    done < "$list"
    stdir=$(awk -F '\t' '$1 == "crate" && $2 == "std" { print $3 }' "$list")
    paste -s -d ' ' "$stdir/std.object.words" | grep -q -- '--feature std/linux-calls'
    check c/feature $? "std's object words have --feature std/linux-calls"
    again "$stdir/std.object.words" "$d/std-libsystem.rto" drop-feature
    ! cmp -s "$d/std-libsystem.rto" "$stdir/std.rto"
    check c/feature-matters $? "without the feature, std compiles to other bytes ($(sha "$d/std-libsystem.rto"))"
    "$build" "$here/prove-std.crates" -o "$d/app-unproved" "${opts[@]}" > "$d/unproved.build.log" 2>&1
    st=$?
    check c/unproved "$st" "build.sh without --prove exit $st ($d/unproved.build.log)"
    if [ $st = 0 ]; then
      store=$(sed -n 's/^rattle-mac: rattle .*, store \(.*\), work .*/\1/p' "$d/unproved.build.log")
      key=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["keys"]["std"])' "$d/app-unproved.build/last-build.json")
      cmp -s "$store/crates/std/$key/std.object" "$d/std-libsystem.rto"
      check c/unproved-std $? "the unproved build's std object is the libSystem one, not the proved one"
    fi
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
