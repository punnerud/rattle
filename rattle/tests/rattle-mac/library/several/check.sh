#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# check.sh WORK: several Rattle libraries in one process, linked and loaded, and calls into one that hasn't started.
# LIBRARIES names a folder with first, second and third as library.sh --dynamic made them, to use instead of new ones.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
mac=$(cd "$here/../../../../tools/rattle-mac" && pwd)
mkdir -p "$1"
work=$(cd "$1" && pwd)
libraries=${LIBRARIES:-$work/libraries}
failed=0
if [[ ! -d $libraries ]]; then
  mkdir -p "$libraries"
  for name in first second third; do
    "$mac/library.sh" --dynamic $name "$here/$name/src/lib.rt" "$libraries/$name"
  done
fi
paths=(-Wl,-rpath,"$libraries/first" -Wl,-rpath,"$libraries/second" -Wl,-rpath,"$libraries/third" -Wl,-rpath,"$work")
dylib() { echo "$libraries/$1/lib$1.dylib"; }
archive() { echo "$libraries/$1/librattle_build_objects.a"; }

# expect NAME STATUS TEXT COMMAND...: the exit status, and a text that the output has to contain.
expect() {
  local name=$1 status=$2 text=$3 got=0 output
  shift 3
  output=$({ perl -e 'alarm 20; exec @ARGV or die $!' "$@"; } 2>&1) || got=$?
  if [[ $got != "$status" || $output != *"$text"* ]]; then
    echo "several/$name: exit $got, not $status, or no '$text' in: $output" >&2
    failed=1
  else
    echo "several/$name passed"
  fi
}
# program NAME [WORD...]: links linked.c with the words after it.
program() {
  local name=$1
  shift
  clang -arch arm64 -Wall -Werror "$here/linked.c" "$@" "${paths[@]}" -o "$work/$name"
}

program first-second "$(dylib first)" "$(dylib second)"
program second-first "$(dylib second)" "$(dylib first)"
program three -DTHIRD "$(dylib third)" "$(dylib first)" "$(dylib second)"
program archive-dylib "$(archive first)" "$(dylib second)"
program dylib-archive "$(dylib second)" "$(archive first)"
program archive-stripped "$(archive first)" "$(dylib second)" -Wl,-dead_strip
for name in first-second second-first three archive-dylib dylib-archive archive-stripped; do
  expect "$name" 0 ok "$work/$name"
  expect "$name-threads" 0 ok "$work/$name" threads
done
if clang -arch arm64 "$here/linked.c" "$(archive first)" "$(archive second)" -o "$work/two-archives" 2>"$work/two-archives.log"; then
  echo "several: two archives in one program were linked" >&2
  failed=1
fi
grep -Fq 'duplicate symbol' "$work/two-archives.log"

# rustc only warns of a duplicate symbol.
for order in "static=rattle_build_objects dylib=second" "dylib=second static=rattle_build_objects"; do
  read -r one other <<<"$order"
  OUT_DIR=$libraries/first "${RUSTC:-rustc}" --edition 2024 "$here/mixed.rs" -L "$libraries/first" -L "$libraries/second" \
    -l "$one" -l "$other" -C link-arg=-Wl,-rpath,"$libraries/second" -o "$work/mixed" 2>"$work/mixed.log"
  if grep -F 'duplicate symbol' "$work/mixed.log"; then failed=1; fi
  expect "rust-${one%%=*}-first" 0 ok "$work/mixed"
done

# A call with no init says what is missing. A panic after init doesn't.
for name in first-second archive-dylib; do
  expect "$name-none" 132 'libsecond.dylib was called before its runtime was started: call rattle_library_init()' "$work/$name" none
done
expect panic 132 'panicked' "$work/first-second" panic
if "$work/first-second" panic 2>&1 | grep -F rattle_library_init; then failed=1; fi

clang -arch arm64 -Wall -Werror "$here/loaded.c" -o "$work/loaded"
for how in own other threads; do
  expect "loaded-$how" 0 ok "$work/loaded" $how "$(dylib first)" "$(dylib second)"
done
expect loaded-none 132 'libsecond.dylib was called before' "$work/loaded" none "$(dylib first)" "$(dylib second)"

# An image whose constructor calls init: linked, so that it runs before other constructors, and loaded beside a first init.
clang -arch arm64 -dynamiclib "$here/early.c" "$(dylib first)" -install_name @rpath/libearly.dylib -o "$work/libearly.dylib"
program early "$work/libearly.dylib" "$(dylib first)" "$(dylib second)"
expect early 0 ok "$work/early"
expect early-panic 132 'panicked' "$work/early" panic
if "$work/early" panic 2>&1 | grep -F 'rattle: '; then failed=1; fi
clang -arch arm64 -Wall -Werror "$here/both.c" "${paths[@]}" -o "$work/both"
for ((i = 0; i < 20; i++)); do
  expect "both-$i" 0 ok "$work/both" "$(dylib second)" "$work/libearly.dylib"
done

# A library whose runtime can't start: init gives the error, and names the library.
clang -arch arm64 -O2 -Dpthread_create=fail_create -c "$mac/library/start.c" -o "$work/broken-start.o"
clang -arch arm64 -dynamiclib "$here/broken.c" "$work/broken-start.o" "$mac/library/panic.c" "$mac/library/pin.c" \
  -install_name @rpath/libbroken.dylib -o "$work/libbroken.dylib"
program broken-own "$work/libbroken.dylib" "$(dylib first)" "$(dylib second)"
program with-broken "$(dylib first)" "$(dylib second)" -Wl,-needed_library,"$work/libbroken.dylib"
expect broken-own 4 'libbroken.dylib failed to start: Resource temporarily unavailable' "$work/broken-own"
expect with-broken 4 'libbroken.dylib failed to start: Resource temporarily unavailable' "$work/with-broken"

# One that has no mark, as those from before this was here: the others work, and calls into it say what is missing.
mkdir -p "$work/unmarked"
LC_ALL=C sed 's/__rattle_lib/__unmarked_1/g' "$(dylib second)" >"$work/unmarked/libsecond.dylib"
codesign -f -s - "$work/unmarked/libsecond.dylib" 2>/dev/null
clang -arch arm64 "$here/linked.c" "$(dylib first)" "$work/unmarked/libsecond.dylib" -Wl,-rpath,"$work/unmarked" -Wl,-rpath,"$libraries/first" -o "$work/unmarked/program"
expect unmarked 132 'libsecond.dylib was called before' "$work/unmarked/program"
exit $failed
