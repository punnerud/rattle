#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# large-memory.sh WORK: macOS starts no program that takes 2 GiB of memory, so the link must refuse one, with its
# size and the limit, and leave no executable. One of 2.07 GB may or may not start, so it gets a warning. One of 1.77 GB
# has to run, with no warning. Each has 256 MiB of `--table-space` besides its statics. RATTLE_BIN, STORE and JOBS are those of run.sh. See large-programs.md.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/large-memory.XXXXXXXX")
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")
fail() { echo "large-memory: FAIL: $1"; exit 1; }

# build NAME BYTES [OPTION]: two statics of that size, each small enough for a section of its own.
build() {
  sed "s/750_000_000/$2/" "$here/large-memory/main.rt" > "$work/main.rt"
  echo "large_memory main.rt std" > "$work/large.crates"
  "$here/../../tools/rattle-mac/build.sh" "$work/large.crates" -o "$work/$1" "${options[@]}" "${@:3}" > "$work/$1.log" 2>&1
}
says() { grep -qE "$2" "$work/$1.log"; } # what build.sh prints, not only what it keeps in a file
unsure='the program takes 20[0-9]{8} bytes of memory, with its statics and `--table-space`, and macOS may not start one that takes 2040000000 or more'

for link in '' --self-link; do
  name=small$link
  build "$name" 750_000_000 $link || { cat "$work/$name.log"; fail "$name wasn't built"; }
  status=0
  "$work/$name" || status=$?
  [ "$status" = 42 ] || fail "$name exited $status"
  ! says "$name" 'macOS may not start' || fail "$name got a warning"

  name=unsure$link
  build "$name" 900_000_000 $link || { cat "$work/$name.log"; fail "$name wasn't built"; }
  says "$name" "$unsure" || { cat "$work/$name.log"; fail "$name got no warning with its size"; }
  rm -rf "$work/$name"

  name=large$link
  ! build "$name" 1_000_000_000 $link || fail "$name was linked"
  [ ! -e "$work/$name" ] || fail "the refusal of $name left an executable"
  says "$name" 'the program would take 22[0-9]{8} bytes of memory, with its statics and `--table-space`, and macOS only starts one that takes fewer than 2147483648 \(2 GiB\)' \
    || { cat "$work/$name.log"; fail "the refusal of $name should give the size and the limit"; }
done
rm -rf "$work"
echo 'large-memory: PASS'
