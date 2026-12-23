#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# large-data.sh WORK: programs with about 1 GiB of data in the file and more. `ld`'s chained fixups end there, and it
# crashes, so build.sh gives it -no_fixup_chains above 1,000,000,000 bytes. Each program reads the first, middle and last
# bytes of its statics. It takes over an hour, and about 6 GB of disk at a time. RATTLE_BIN, STORE and JOBS are those of
# run.sh. See large-programs.md.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/large-data.XXXXXXXX")
export TMPDIR=$work # clang leaves a report here when `ld` crashes.
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")
fail() { cat "$work/log"; echo "large-data: FAIL: $name: $1"; exit 1; }
line='bytes to link: ld gets -no_fixup_chains'

# build NAME SOURCE HALF [OPTION...]: SOURCE's statics have 256 * HALF bytes in all, and a few more.
build() {
  name=$1
  local source=$2 half=$3
  shift 3
  mkdir -p "$work/$name"
  sed "s/^const HALF: usize = .*/const HALF: usize = $half;/" "$here/large-data/$source.rt" > "$work/$name/main.rt"
  if [ "$source" = foreign ]; then
    echo "numbers c:$here/large-data/data.c"
    echo "helpers rust:$here/large-data/helpers.rs edition=2024"
    echo "large_data $work/$name/main.rt std numbers helpers"
  else
    echo "large_data $work/$name/main.rt std"
  fi > "$work/$name/crates"
  "$here/../../tools/rattle-mac/build.sh" "$work/$name/crates" -o "$work/$name/program" "${options[@]}" "$@" \
    > "$work/log" 2>&1 || fail 'it was not built'
  codesign -v --strict "$work/$name/program" || fail 'its signature is wrong'
  [ "$(stat -f %z "$work/$name/program")" -gt $((256 * half)) ] || fail 'its file is too small'
  ! grep -q "Apple's" "$work/log" || fail 'it was told to choose an option'
}
runs() {
  local status=0
  "$work/$name/program" 2> "$work/errors" || status=$?
  [ "$status" = 42 ] || fail "it exited with $status"
  echo "large-data: $name: ok"
  rm -rf "${work:?}/$name"
}
told() { grep -q "$line" "$work/log" || fail 'nothing said how ld links it'; }

build under main 3880000
! grep -q "$line" "$work/log" || fail 'ld got the option for less than the limit'
runs
# Without the option, 1,073,725,440 bytes are the most that `ld` takes.
build over main 4200000
told
# `rattle link` can't know who links its object.
grep -q '^warning: .* bytes of data in its file' "$work/$name/program.build/link.log" || fail 'rattle link gave no warning'
runs
build over-written written 4200000
told
runs
build foreign foreign 5000000
told
runs
build self-link written 5000000 --self-link
! grep -q "$line" "$work/log" || fail '--self-link uses no ld'
runs
# Close to the most that surely starts: with 256 MiB of table space, 2,030,000,000 bytes of memory.
build most written 6880000
told
runs
# Close to 2 GiB of memory. macOS starts it only sometimes, so it is linked and not run.
build largest main 7330000
told
grep -q '^warning: .* bytes of memory' "$work/log" || fail 'it was not warned of its memory'
echo "large-data: $name: linked"
rm -rf "${work:?}/$name"

# A dylib from library.sh, which the Python package also calls.
name=dylib
mkdir -p "$work/$name/crate/src"
cp "$here/large-data/library.rt" "$work/$name/crate/src/lib.rt"
[ -z "${STORE:-}" ] || export RATTLE_STORE=$STORE
"$here/../../tools/rattle-mac/library.sh" --dynamic kit "$work/$name/crate/src/lib.rt" "$work/$name/out" \
  > "$work/log" 2>&1 || fail 'it was not built'
codesign -v --strict "$work/$name/out/libkit.dylib" || fail 'its signature is wrong'
clang -arch arm64 "$here/large-data/library.c" "$work/$name/out/libkit.dylib" -Wl,-rpath,"$work/$name/out" \
  -o "$work/$name/program"
runs

# A Rust program that Cargo links, with rattle-build.
name=cargo
cp -R "$here/../../tools/cargo/tests/boundary" "$work/$name"
sed -i '' "s#path = \"../../rattle-build\"#path = \"$here/../../tools/cargo/rattle-build\"#" "$work/$name/Cargo.toml"
sed '/^\/\/!/d' "$here/large-data/library.rt" >> "$work/$name/rattle/kit/src/lib.rt"
cp "$here/large-data/cargo.rs" "$work/$name/tests/large.rs"
(cd "$work/$name" && RATTLE_SRC=$here/../.. "${CARGO:-$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin/cargo}" test --offline -j "${JOBS:-2}" --test large) > "$work/log" 2>&1 ||
  fail 'its test failed'
grep -q '^test large_data ... ok' "$work/log" || fail 'its test did not run'
echo "large-data: $name: ok"
rm -rf "$work"
echo 'large-data: PASS'
