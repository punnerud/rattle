#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# min-macos.sh WORK: the oldest macOS in the header of each kind of output, by default (13.0) and with
# MACOSX_DEPLOYMENT_TARGET; and that macOS 13.0 has what they call (min_macos_calls.py). RATTLE_BIN, STORE and JOBS are
# those of run.sh. Quick is tested if RATTLE_BIN has it, and --prove with PROVE=1.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(cd "$(mktemp -d "$1/min-macos.XXXXXXXX")" && pwd)
tools=$here/../../tools
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || { options+=(--store "$STORE"); export RATTLE_STORE=$STORE; }
unset MACOSX_DEPLOYMENT_TARGET
: > "$work/log"
fail() { cat "$work/log"; echo "min-macos: FAIL: $1"; exit 1; }

# is FILE VERSION WHAT: each header in FILE, an executable, a dylib or an archive, says VERSION.
is() {
  local found
  found=$(otool -l "$1" | awk '$1 == "minos" { print $2 }' | sort -u | xargs)
  [ "$found" = "$2" ] || fail "$3 says macOS $found, not $2"
  echo "min-macos: $3: $2"
}

python3 -B "$here/min_macos_calls.py" > "$work/log" || fail 'macOS 13.0 lacks a call'
# It has to find what is missing: mkfifoat came with 13.0.
! python3 -B "$here/min_macos_calls.py" 12.0 > "$work/log" || fail 'the check of the calls finds nothing'
grep -q '^error: mkfifoat ' "$work/log" || fail 'the check of the calls misses mkfifoat'
echo 'min-macos: the calls: ok'

echo 'extern int puts(const char *); int c_part(void) { return 40; }' > "$work/part.c"
echo 'pub fn rust_part() -> u32 { std::hint::black_box(vec![2u32])[0] }' > "$work/part.rs"
cat > "$work/both.rt" <<'S'
unsafe extern "C" {
    fn c_part() -> i32;
}

#[rust_path = "rs"]
extern "Rust" {
    fn rust_part() -> u32;
}

fn main() -> u8 {
    // SAFETY: it takes nothing and returns a number.
    let c = unsafe { c_part() };
    c as u8 + rust_part() as u8
}
S
mkdir -p "$work/plain.source/src" # --prove wants a crate's folder.
echo 'fn main() -> u8 { 42 }' > "$work/plain.source/src/main.rt"
echo 'plain plain.source/src/main.rt std' > "$work/plain.crates"
echo 'plain plain.source/src/main.rt core' > "$work/core.crates" # Without std, there is less to prove.
printf 'part c:part.c\nrs rust:part.rs edition=2024\nboth both.rt std part rs\n' > "$work/both.crates"
build() { # CRATES OUT [OPTION...]
  local crates=$1 out=$2 status=0
  shift 2
  "$tools/rattle-mac/build.sh" "$work/$crates.crates" -o "$work/$out" "${options[@]}" "$@" > "$work/log" 2>&1 || fail "$out was not built"
  # `ld` says so if an object needs a newer macOS than the program.
  ! grep -rq 'was built for newer' "$work/$out.build" || fail "$out has an object for a newer macOS"
  "$work/$out" || status=$?
  [ "$status" = 42 ] || fail "$out exited with $status"
}
build plain plain && is "$work/plain" 13.0 'a program'
build both both && is "$work/both" 13.0 'a program with C and Rust'
is "$work/both.build/c/part-part.o" 13.0 'its C object'
build both self --self-link && is "$work/self" 13.0 'a program from --self-link'
MACOSX_DEPLOYMENT_TARGET=14.0 build both newer && is "$work/newer" 14.0 'a program for 14.0'
MACOSX_DEPLOYMENT_TARGET=14.0 build both newer-self --self-link && is "$work/newer-self" 14.0 'one for 14.0 from --self-link'
# The runtime's compiled C is kept, so this shows that it isn't the one for 14.0.
build both again --self-link && is "$work/again" 13.0 'one for 13.0 after that'
# A Rust for a newer macOS than the program. Its standard library is the one that says so.
brew=/opt/homebrew/bin/rustc
if [ -x "$brew" ] && needs=$(otool -l "$($brew --print sysroot)"/lib/rustlib/aarch64-apple-darwin/lib/libcore-*.rlib |
    awk '$1 == "minos" { print $2 }' | sort -V | tail -1) && [ "${needs%%.*}" -gt 13 ]; then
  RUSTC=$brew build both brewed && is "$work/brewed" "$needs" "a program with Homebrew's Rust"
  grep -q "standard library for macOS $needs" "$work/log" || fail "nothing said that Homebrew's Rust is for $needs"
else
  echo "min-macos: Homebrew's Rust: not run, there is none for a newer macOS"
fi
MACOSX_DEPLOYMENT_TARGET=11.0 build plain older && is "$work/older" 13.0 'a program for 11.0, which Rattle has no runtime for'
grep -q 'Rattle needs macOS 13.0' "$work/log" || fail 'nothing said that 11.0 is too old'
folder=$(dirname "${RATTLE_BIN:-$(command -v rattle)}")
if grep -qsxE '(quick_arm64|proved_quick) 1' "$folder/BUILDINFO" "$folder/../share/rattle/quick/BUILDINFO"; then
  build plain quick --quick && is "$work/quick" 13.0 'a program from Quick'
else
  echo 'min-macos: Quick: not run, this rattle has none'
fi
if [ "${PROVE:-0}" = 1 ]; then
  build core proved --prove && is "$work/proved" 13.0 'a proved program'
else
  echo 'min-macos: --prove: not run without PROVE=1'
fi

kit=$tools/cargo/tests/boundary/rattle/kit/src/lib.rt
"$tools/rattle-mac/library.sh" --dynamic --catch-panics kit "$kit" "$work/library" > "$work/log" 2>&1 || fail 'the library was not built'
is "$work/library/libkit.dylib" 13.0 'a dylib'
newest() { otool -l "$1" | awk '$1 == "minos" { print $2 }' | sort -V | tail -1; }
[ "$(newest "$work/library/librattle_build_objects.a")" = 13.0 ] || fail 'a static library needs a newer macOS'
echo 'min-macos: a static library: 13.0'
MACOSX_DEPLOYMENT_TARGET=14.0 "$tools/rattle-mac/library.sh" --dynamic kit "$kit" "$work/library14" > "$work/log" 2>&1 ||
  fail 'the library for 14.0 was not built'
is "$work/library14/libkit.dylib" 14.0 'a dylib for 14.0'

# rustup's, as in tools/cargo/tests/run.sh: Homebrew's standard library may be for a newer macOS.
rustup=$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin
CARGO=${CARGO:-$rustup/cargo}
export RUSTC=${RUSTC:-$rustup/rustc} RATTLE_SRC=$here/../..
# Cargo and rustc choose for their programs, and rattle-build changes nothing.
cp -R "$tools/cargo/tests/boundary" "$work/cargo"
sed -i '' "s#path = \"../../rattle-build\"#path = \"$tools/cargo/rattle-build\"#" "$work/cargo/Cargo.toml"
cargo() { (cd "$work/cargo" && "$CARGO" build --offline -j "${JOBS:-2}") > "$work/log" 2>&1 || fail "cargo failed"; }
asked=$("$RUSTC" --print deployment-target | sed 's/.*=//')
cargo && is "$work/cargo/target/debug/boundary" "$asked" 'a Cargo program (rustc chose)'
[ "$(newest "$(find "$work/cargo/target" -name librattle_build_objects.a | head -1)")" = 13.0 ] || fail 'rattle-build needs a newer macOS'
export MACOSX_DEPLOYMENT_TARGET=14.0
cargo && is "$work/cargo/target/debug/boundary" 14.0 'a Cargo program for 14.0'
rm -rf "$work"
echo 'min-macos: PASS'
