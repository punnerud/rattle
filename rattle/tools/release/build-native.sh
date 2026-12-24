#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# build-native.sh --work DIR --compiler BOOTSTRAP [OPTION...]: builds the full native `rattle` for arm64
# macOS (Apple M1 and newer) from a clean `git archive` of a commit, and writes
#   DIR/dist/rattle-aarch64-macos          the signed Mach-O executable
#   DIR/dist/rattle-lib-aarch64-macos.tar.gz   core..std built by that rattle (tools/rattle-mac's bundle)
#   DIR/dist/SHA256SUMS                    shasum -a 256 of both, by file name
#   DIR/dist/BUILDINFO                     the commit, the compiler, every key and hash of the build
#
# Native only: everything runs on this Mac, with the native arm64 bootstrap compiler (W8.1's stage 2, or a
# newer self-built one), Xcode's clang/cc, and rustup's toolchain for antt (antt/rust-toolchain.toml).
#
# The steps (each one's wall time goes to DIR/steps.tsv):
#   tree      git archive COMMIT into DIR/tree (read-only git); the 210-crate graph of compiler/cli/rattle
#             (M4.2's gen-crates.sh) and, where a root of it still says #![targets("x86_64-linux")] alone,
#             M4.2's add-a64-targets.py (DIR/targets.txt lists the lines; no code changes)
#   generate  W8.4's generate.sh (table_listings, logic_hashes, compiler_source), with ANTT
#   rattle    W6.3's selfbuild.py: interface, codegen-interface and object --baseline of the 210 crates for
#             aarch64-macos, into CACHE/store (content-keyed, so a later commit rebuilds only what changed)
#   shims     `rattle shims` of compiler/antt: the Rust side of every `extern "Rust"` call the CLI makes
#   image     the Rust half (antt, its facade, the allocator, the shims) as ONE staticlib, fat LTO, built
#             once per key = (antt's, the facade's and bootstrap/image's git trees, the rustc flags, the
#             toolchain, the shims' sha256), and kept in CACHE/image/KEY. It does not depend on the program's
#             object: rattle.o only calls into it. See tools/arm64-port/REL1/README.md.
#   link      selfbuild's link step: `link --unproved --target aarch64-macos` -> rattle.o (Mach-O object)
#   c         the runtime's C half (shim.c, threads.c): clang -arch arm64 -mcpu=apple-m1, macOS 13.0
#   cc        cc -arch arm64 rattle.o shim.o threads.o librattle_image.a -l... -dead_strip -S: seconds, ad hoc
#             signed (DIR/cc.cmd; the same inputs and output file name give the same bytes)
#   check     codesign -v, `--help` exit 0
#   bundle    the library bundle: tools/rattle-mac/build.sh of a hello program with the new rattle and no bundle,
#             in CACHE/lib-store (keyed by the rattle's sha256, so nothing stale is reused); the 7 library
#             crates' entries and the C half are packed by pack-lib.py, deterministically (skip with --no-bundle)
#
# Options:
#   --work DIR          the work folder (required); DIR/tree must not exist
#   --compiler PATH     the native bootstrap compiler (required; copied to DIR/stage1/bootstrap)
#   --commit REV        what to build (default HEAD); --repo DIR the repository (default: this script's)
#   --cache DIR         the keyed caches (default ~/Library/Caches/rattle-release): store/, image/, cargo/, antt/
#   --antt PATH         a host antt for generate.sh (default: built from the archive's antt/ into CACHE/antt/TREE)
#   --seed-cargo DIR --seed-commit REV
#                       a warm Cargo target folder of the image's dependencies, built from REV's sources (e.g.
#                       M4.2's build/cargo). It is cloned (cp -c, never written) into CACHE/cargo/KEY, and only if
#                       REV gives the same source key as COMMIT.
#   --jobs N            compiler processes (default 4); --cargo-jobs N (default 4)
#   --slot DIR          a lock folder held while compiler processes run (selfbuild's --slot; default none)
#   --cargo-slot DIR    a lock folder held while Cargo runs (default none)
# The compiler that is built writes its code with the A64 encoder that compiler/backend/arm64/prove.py proves. The
# next five options are experiments that still need the older encoder, which isn't proved (compiler/backend/arm64/assembler):
#   --m6-native-arm64   opt in to native O3 integer leaves (implies --m6-mir-arm64)
#   --m6-mir-arm64      opt in to unproved O3 MIR passes with baseline Mach-O emission
#   --m6-arm64          experimental ARM64 scaled products (implies --quick-arm64)
#   --quick-arm64       Quick with the older encoder, for the baseline too. It isn't proved, and is here to compare with
#   --compact           experimental ARM64 function bodies with one wide retry on LargeCode
#   --proved-quick      what releases are built with: Quick with its proved encoder on top of the default. A function with a
#                       form that has no proved words gets the baseline's code. It can't go with the five above
#   --no-bundle         don't build the library bundle
# The caller is expected to run it under nice -n 10.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
usage() { sed -n '5,/^# The caller/p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

repo= commit=HEAD work= compiler= cache=${RATTLE_RELEASE_CACHE:-$HOME/Library/Caches/rattle-release}
antt= seed_cargo= seed_commit= jobs=4 cargo_jobs=4 slot= cargo_slot= bundle=1 compact=0 quick_arm64=0 m6_arm64=0 m6_mir=0 m6_native=0 proved=1 proved_quick=0
while [ $# -gt 0 ]; do
  case $1 in
    --work) work=$2; shift 2 ;;
    --compiler) compiler=$2; shift 2 ;;
    --commit) commit=$2; shift 2 ;;
    --repo) repo=$2; shift 2 ;;
    --cache) cache=$2; shift 2 ;;
    --antt) antt=$2; shift 2 ;;
    --seed-cargo) seed_cargo=$2; shift 2 ;;
    --seed-commit) seed_commit=$2; shift 2 ;;
    --jobs) jobs=$2; shift 2 ;;
    --cargo-jobs) cargo_jobs=$2; shift 2 ;;
    --slot) slot=$2; shift 2 ;;
    --cargo-slot) cargo_slot=$2; shift 2 ;;
    --m6-native-arm64) m6_native=1; m6_mir=1; shift ;;
    --m6-mir-arm64) m6_mir=1; shift ;;
    --m6-arm64) m6_arm64=1; quick_arm64=1; shift ;;
    --quick-arm64) quick_arm64=1; shift ;;
    --compact) compact=1; shift ;;
    --proved-quick) proved_quick=1; shift ;;
    --no-bundle) bundle=0; shift ;;
    -h | --help) usage ;;
    *) echo "error: unknown argument $1" >&2; usage ;;
  esac
done
[ -n "$work" ] && [ -n "$compiler" ] || usage
[ "$compact$quick_arm64$m6_mir" = 000 ] || proved=0
[ "$proved$proved_quick" != 01 ] || { echo "error: --proved-quick can't go with an option that needs the older encoder" >&2; exit 2; }
encoder=aarch64-macos-proved; [ "$proved" = 1 ] || encoder=aarch64-macos
export RATTLE_TARGET=$encoder  # what gen-crates.sh and generate.sh take the assembler for
[ "$(uname -s)-$(uname -m)" = Darwin-arm64 ] || { echo "error: build-native.sh runs on arm64 macOS only" >&2; exit 2; }
repo=${repo:-$(git -C "$here" rev-parse --show-toplevel)}
mkdir -p "$work" "$cache" && work=$(cd "$work" && pwd -P) && cache=$(cd "$cache" && pwd -P)
[ ! -e "$work/tree" ] || { echo "error: $work/tree exists; give a fresh --work" >&2; exit 2; }
[ -z "$seed_cargo" ] || [ -n "$seed_commit" ] || { echo "error: --seed-cargo needs --seed-commit" >&2; exit 2; }

log=$work/build.log
: > "$work/steps.tsv"
say() { echo "build-native: $*" | tee -a "$log" >&2; }
die() { say "error: $*"; exit 1; }
now() { perl -MTime::HiRes=time -e 'printf "%.2f", time'; }
step_start=
begin() { step=$1; step_start=$(now); say "--- $step"; }
end() { local s; s=$(perl -e "printf '%.1f', $(now) - $step_start"); printf '%s\t%s\t%s\n' "$step" "$s" "${1:-}" >> "$work/steps.tsv"; say "$step: $s s${1:+ ($1)}"; }
held=()
take() { [ -n "$1" ] || return 0; until mkdir "$1" 2>/dev/null; do sleep 5; done; held+=("$1"); }
give() { [ -n "$1" ] || return 0; rmdir "$1" 2>/dev/null || true; local k=() s; for s in ${held[@]+"${held[@]}"}; do [ "$s" = "$1" ] || k+=("$s"); done; held=(${k[@]+"${k[@]}"}); }
cleanup() { local s; for s in ${held[@]+"${held[@]}"}; do rmdir "$s" 2>/dev/null || true; done; }
trap cleanup EXIT
trap 'exit 130' INT TERM
sha() { shasum -a 256 "$1" | cut -c 1-64; }
t_all=$(now)

# --- tree --------------------------------------------------------------------------------------------
begin tree
full=$(git -C "$repo" rev-parse --verify "$commit^{commit}")
mkdir -p "$work/tree"
git -C "$repo" archive --format=tar "$full" | tar -x -C "$work/tree"
R=$work/tree/rattle
mkdir -p "$work/stage1"
install -m 755 "$compiler" "$work/stage1/bootstrap"    # stage1/bootstrap: quiet.sh's name for a compiler
cc1=$work/stage1/bootstrap
csha=$(sha "$cc1")
say "commit $full; compiler $compiler (sha256 $csha)"
M42=$R/tools/arm64-port/M4.2
[ -x "$M42/gen-crates.sh" ] || die "the commit has no tools/arm64-port/M4.2/gen-crates.sh"
if [ "$proved" = 1 ]; then
  say "the proved generator and encoder"
  python3 "$R/tools/arm64-port/M7-proved/enable.py" "$work"
else
  say "the older encoder, which isn't proved: an experimental option needs it"
fi
"$M42/gen-crates.sh" "$R" > "$work/tree.crates"
if [ "$quick_arm64" = 1 ]; then
  say "experimental ARM64 Quick emission"
  python3 "$R/tools/arm64-port/M5-quick/enable.py" "$work"
elif [ "$proved_quick" = 1 ]; then
  say "Quick with its proved encoder"
elif [ -f "$R/tools/arm64-port/M5-quick/baseline.py" ]; then
  say "ARM64 dev builds use baseline emission"
  python3 "$R/tools/arm64-port/M5-quick/baseline.py" "$work"
fi
if [ "$m6_arm64" = 1 ]; then
  say "experimental ARM64 scaled products"
  python3 "$R/tools/arm64-port/M6/enable.py" "$work"
fi
if [ "$m6_mir" = 1 ]; then
  say "experimental ARM64 whole-program MIR optimization"
  python3 "$R/tools/arm64-port/M6-mir/enable.py" "$work"
  "$M42/gen-crates.sh" "$R" > "$work/tree.crates"
fi
if [ "$m6_native" = 1 ]; then
  say "experimental native ARM64 O3 integer leaves"
  python3 "$R/tools/arm64-port/M6-native/enable.py" "$work"
  "$M42/gen-crates.sh" "$R" > "$work/tree.crates"
fi
if [ "$compact" = 1 ]; then
  say "experimental compact baseline with wide retry"
  python3 "$R/tools/arm64-port/M7-compact/enable.py" "$work"
fi
# The generated roots (build/...) don't exist yet; they name no targets of their own.
while read -r line; do set -- $line; [ ! -f "${2:-}" ] || echo "$line"; done < "$work/tree.crates" > "$work/tree.sources.crates"
python3 "$M42/add-a64-targets.py" "$R" "$work/tree.sources.crates" "$work/targets.txt"
end "$(wc -l < "$work/tree.crates" | tr -d ' ') crates; $(wc -l < "$work/targets.txt" | tr -d ' ') roots given aarch64-macos"

# --- generate ------------------------------------------------------------------------------------------
begin generate
# Prefer rustup proxies so the archive's nightly wins over Homebrew stable.
rust_bin=${CARGO_HOME:-$HOME/.cargo}/bin
if [ -x "$rust_bin/rustc" ] && [ -x "$rust_bin/cargo" ]; then
  rustc=$rust_bin/rustc
  cargo=$rust_bin/cargo
else
  rustc=$(command -v rustc)
  cargo=$(command -v cargo)
fi
rust_env=("CARGO_HOME=${CARGO_HOME:-$HOME/.cargo}" "RUSTUP_HOME=${RUSTUP_HOME:-$HOME/.rustup}")
antt_tree=$(git -C "$repo" rev-parse "$full:antt")
if [ -z "$antt" ]; then
  antt=$cache/antt/$antt_tree/antt
  if [ ! -x "$antt" ]; then
    say "building antt (tree $antt_tree) into $cache/antt/$antt_tree"
    take "$cargo_slot"
    # antt's allocator, in C, has the time of its build in a text, so the time is fixed. sccache doesn't pass that on.
    (cd "$work/tree/antt" && env -i PATH="$(dirname "$rustc"):/usr/bin:/bin:/usr/sbin:/sbin" HOME="$HOME" "${rust_env[@]}" RUSTC="$rustc" \
      SOURCE_DATE_EPOCH=0 RUSTC_WRAPPER= \
      "$cargo" build --release --offline -p antt -j "$cargo_jobs" \
      --target-dir "$cache/antt/$antt_tree/target") >> "$work/antt.log" 2>&1 || die "antt's build failed ($work/antt.log)"
    give "$cargo_slot"
    install -m 755 "$cache/antt/$antt_tree/target/release/antt" "$antt"
  fi
fi
mkdir -p "$R/build/cargo-mac/release"
install -m 755 "$antt" "$R/build/cargo-mac/release/antt"
(cd "$R" && RATTLE_TARGET=$encoder ANTT="$R/build/cargo-mac/release/antt" \
  bash tools/arm64-port/W8.4/generate.sh .) >> "$work/generate.log" 2>&1 || {
  # antt reserves 1 GiB for each thread's stack. With too little address space it goes on with fewer threads, and may
  # refuse a sound file, with an error that doesn't name the cause.
  grep 'the system started only' "$work/generate.log" | tail -1 | tee -a "$log" >&2 || true
  limit=$(ulimit -v)
  [ "$limit" = unlimited ] || say "this shell limits the address space (ulimit -v $limit), and antt may have run out of it: try again with a higher limit or none"
  die "generate.sh failed ($work/generate.log)"
}
"$M42/gen-crates.sh" "$R" > "$work/tree.crates"
source_hash=$(grep -o '"[0-9a-f]\{16\}"' "$R/build/compiler/cli/source-hash/src/lib.rt" | tr -d '"' | head -1)
end "antt sha256 $(sha "$antt" | cut -c 1-16); compiler_source $source_hash"

# --- rattle: the 210 crates ----------------------------------------------------------------------------
begin rattle
store=$cache/store
mkdir -p "$store"
SB=$R/tools/arm64-port/W6.3/selfbuild.py
slotopt=(); [ -z "$slot" ] || slotopt=(--slot "$slot" --slot-poll 5)
python3 "$SB" build --rattle "$R" --crates "$work/tree.crates" --stage1 "$cc1" --store "$store" \
  --compile-target aarch64-macos --jobs "$jobs" ${slotopt[@]+"${slotopt[@]}"} > "$work/selfbuild.out" 2> "$work/selfbuild.err" ||
  { tail -20 "$work/selfbuild.out" >&2; die "selfbuild failed ($work/selfbuild.err)"; }
cp "$store/last-build.json" "$work/last-build.json"
end "$(grep -h '^ok ' "$work/selfbuild.out" | tail -1)"

# --- shims ----------------------------------------------------------------------------------------------
begin shims
mkdir -p "$work/out"
key() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["keys"][sys.argv[2]])' "$work/last-build.json" "$1"; }
antt_row=($(grep '^antt ' "$work/tree.crates"))
opts=()
for d in "${antt_row[@]:2}"; do
  k=$(key "$d")
  opts+=(--interface "$store/crates/$d/$k/$d.interface" --codegen-interface "$store/crates/$d/$k/$d.codegen-interface")
done
take "$slot"
"$cc1" shims --library-crates core,os,access,heap,global,alloc,std --crate-name antt --output "$work/out/antt.shims" \
  --target aarch64-macos "${opts[@]}" "${antt_row[1]}" > "$work/shims.log" 2>&1 || die "rattle shims failed ($work/shims.log)"
give "$slot"
shims_sha=$(sha "$work/out/antt.shims")
end "antt.shims $(wc -c < "$work/out/antt.shims" | tr -d ' ') bytes, sha256 ${shims_sha:0:16}"

# --- image: the Rust half as one staticlib, keyed ----------------------------------------------------------
begin image
# What Cargo reads, by git tree (a tree's hash is a hash of its content): antt, the facade, bootstrap/image,
# the flags (bazel/rust.bzl), and the toolchain that antt/rust-toolchain.toml selects.
LAYOUT=rel1-image-1   # this script's layout of the workspace below; change it when that changes
src_key_of() { # REV: the key of the image's sources at REV
  { echo "$LAYOUT"
    for p in antt rattle/compiler/antt-facade rattle/bootstrap/image rattle/bazel/rust.bzl; do
      echo "$p $(git -C "$repo" rev-parse "$1:$p")"
    done
    (cd "$work/tree/antt" && "$rustc" -vV && "$cargo" -V)
  } | shasum -a 256 | cut -c 1-24
}
src_key=$(src_key_of "$full")
image_key=$(printf '%s %s\n' "$src_key" "$shims_sha" | shasum -a 256 | cut -c 1-24)
lib=$cache/image/$image_key
how=cached
if [ ! -f "$lib/librattle_image.a" ]; then
  how=built
  # As link-image.sh: the workspace is image-mac/ inside the target folder. Cargo records a build script's
  # watched paths relative to the target folder when they are below it (antt-elab's build stamp watches every
  # antt source), so only this layout lets a seeded target folder stay fresh.
  cdir=$cache/cargo/$src_key target=$cache/cargo/$src_key/target
  ws=$target/image-mac
  if [ ! -f "$ws/Cargo.toml" ]; then
    rm -rf "$cdir.tmp"; mkdir -p "$cdir.tmp"
    if [ -n "$seed_cargo" ] && [ ! -d "$target" ]; then
      seed_key=$(src_key_of "$(git -C "$repo" rev-parse --verify "$seed_commit^{commit}")")
      if [ "$seed_key" = "$src_key" ]; then
        say "seeding the Cargo target folder from $seed_cargo (its commit $seed_commit has the same key $src_key)"
        cp -c -R "$seed_cargo" "$cdir.tmp/target"
      else
        say "not seeding from $seed_cargo: its key $seed_key is not $src_key"
      fi
    fi
    # The workspace as P4.3's link-image.sh lays it out (so the dependencies' Cargo keys are the same),
    # plus one member, rattle-image: main.rs as a staticlib (its #![no_main] dropped).
    w=$cdir.tmp/image-mac
    mkdir -p "$w/staticlib"
    cp -c -R "$work/tree/antt" "$w/antt"
    cp -c -R "$R/compiler/antt-facade" "$w/facade"
    awk '{ print } $0 == "[workspace]" { print "members = [\"staticlib\"]" }' "$R/bootstrap/image/Cargo.toml" > "$w/Cargo.toml"
    grep -q '^members = \["staticlib"\]' "$w/Cargo.toml" || die "bootstrap/image/Cargo.toml has no [workspace] line"
    cp -L "$R"/bootstrap/image/*.rs "$work/tree/antt/Cargo.lock" "$w/"
    sed '/^#!\[no_main\]$/d' "$R/bootstrap/image/main.rs" > "$w/image_lib.rs"
    deps=$(sed -n '/^\[dependencies\]/,/^\[/{/^antt-/p;}' "$R/bootstrap/image/Cargo.toml" | sed 's|path = "antt/|path = "../antt/|')
    cat > "$w/staticlib/Cargo.toml" <<EOF
# Written by tools/release/build-native.sh: bootstrap/image/main.rs as a staticlib, for cc to link.
[package]
name = "rattle-image"
edition = "2024"

[lib]
path = "../image_lib.rs"
crate-type = ["staticlib"]

[dependencies]
antt-facade = { path = ".." }
$deps
EOF
    # The sources are fixed for this key, so their times are too: Cargo compares times, and a fixed old
    # time lets a target folder built from the same sources (a seed) count as fresh.
    find "$w" -exec touch -h -t 200001010000 {} +
    mkdir -p "$cdir"
    [ -d "$target" ] || [ ! -d "$cdir.tmp/target" ] || mv "$cdir.tmp/target" "$target"
    mkdir -p "$target"
    rm -rf "$ws"     # a seed's own workspace, whose links point into its tree
    mv "$w" "$ws"; rm -rf "$cdir.tmp"
  fi
  install -m 644 "$work/out/antt.shims" "$ws/antt.shims"     # a new time: Cargo rebuilds rattle-image
  source "$R/bootstrap/mac-env.sh"
  RUSTFLAGS=$(grep -o -- '-C[^"]*' "$R/bazel/rust.bzl" | xargs)
  take "$cargo_slot"
  (cd "$ws/antt" && env -i PATH="$PATH" HOME="$HOME" "${rust_env[@]}" RUSTC="$rustc" RUSTFLAGS="$RUSTFLAGS" ZERO_AR_DATE=1 \
    /usr/bin/time -l "$cargo" rustc --release --offline --target aarch64-apple-darwin --target-dir "$target" \
    -j "$cargo_jobs" --manifest-path "$ws/Cargo.toml" -p rattle-image --lib -- --print native-static-libs) \
    > "$work/image.log" 2>&1 || die "Cargo failed on the image ($work/image.log)"
  give "$cargo_slot"
  awk 'NR == FNR { known[$0]; next } /^(source|checksum) / && !($0 in known) { print; found = 1 } END { exit found }' \
    "$ws/antt/Cargo.lock" "$ws/Cargo.lock" >&2 || die "the image's lock file has crates that antt's lacks"
  mkdir -p "$lib.tmp"
  install -m 644 "$target/aarch64-apple-darwin/release/librattle_image.a" "$lib.tmp/"
  sed -n 's/.*native-static-libs: //p' "$work/image.log" | head -1 > "$lib.tmp/native-static-libs"
  [ -s "$lib.tmp/native-static-libs" ] || die "rustc printed no native-static-libs ($work/image.log)"
  printf 'src_key %s\nshims %s\ncommit %s\n' "$src_key" "$shims_sha" "$full" > "$lib.tmp/info"
  rm -rf "$lib"; mv "$lib.tmp" "$lib"
fi
read -r -a native_libs < "$lib/native-static-libs"
end "$how, key $image_key, $(wc -c < "$lib/librattle_image.a" | tr -d ' ') bytes, ${native_libs[*]}"

# --- link: the program's object ----------------------------------------------------------------------------
begin link
python3 "$SB" build --rattle "$R" --crates "$work/tree.crates" --stage1 "$cc1" --store "$store" \
  --compile-target aarch64-macos --jobs "$jobs" --link ${slotopt[@]+"${slotopt[@]}"} > "$work/link.out" 2> "$work/link.err" ||
  die "selfbuild --link failed ($work/link.err)"
linked=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["linked"] or "")' "$store/last-build.json")
[ -n "$linked" ] && [ -f "$linked" ] || die "no linked object ($work/link.err)"
install -m 644 "$linked" "$work/out/rattle.o"
end "rattle.o $(wc -c < "$work/out/rattle.o" | tr -d ' ') bytes, sha256 $(sha "$work/out/rattle.o" | cut -c 1-16)"

# --- c, cc, check ------------------------------------------------------------------------------------------
begin c
export MACOSX_DEPLOYMENT_TARGET=13.0   # bootstrap/mac-env.sh's: the oldest macOS the shim compiles for
rt=$R/compiler/backend/runtime/darwin
for f in shim threads; do
  clang -arch arm64 -mcpu=apple-m1 -Wall -Werror -O2 -c "$rt/$f.c" -o "$work/out/$f.o" || die "clang $f.c failed"
done
end
begin cc
rm -f "$work/out/rattle"
# As rustc links a release bin: -dead_strip, and no debug map (Cargo's default strip = "debuginfo"; ld -S).
# cc names libSystem itself, so rustc's -lSystem is left out.
libs=(); for l in "${native_libs[@]}"; do [ "$l" = -lSystem ] || libs+=("$l"); done
ccline=(cc -arch arm64 -mmacosx-version-min=13.0 -o "$work/out/rattle" "$work/out/rattle.o" "$work/out/shim.o" "$work/out/threads.o"
  "$lib/librattle_image.a" ${libs[@]+"${libs[@]}"} -Wl,-dead_strip -Wl,-S)
echo "${ccline[*]}" > "$work/cc.cmd"
"${ccline[@]}" > "$work/cc.log" 2>&1 || { cat "$work/cc.log" >&2; die "cc failed"; }
end "$(wc -c < "$work/out/rattle" | tr -d ' ') bytes"
begin check
codesign -v "$work/out/rattle" || die "codesign -v rejects the executable"
"$work/out/rattle" --help > "$work/out/help.txt" 2>&1 || die "rattle --help: exit $?"
end "codesign ok; --help exit 0, $(wc -l < "$work/out/help.txt" | tr -d ' ') lines"

mkdir -p "$work/dist"
install -m 755 "$work/out/rattle" "$work/dist/rattle-aarch64-macos"
rsha=$(sha "$work/dist/rattle-aarch64-macos")

# --- bundle: core..std by the new rattle ----------------------------------------------------------------------
if [ $bundle = 1 ]; then
  begin bundle
  b=$work/bundle
  mkdir -p "$b/hello/src"
  printf 'fn main() -> u8 {\n    println!("hello");\n    0\n}\n' > "$b/hello/src/main.rt"
  echo "hello hello/src/main.rt std" > "$b/hello.crates"
  slotarg=(); [ -z "$slot" ] || slotarg=(--slot "$slot")
  # The library's entries are keyed by the rattle's sha256 and the sources, so a store kept in the cache is safe.
  RATTLE_BIN="$work/dist/rattle-aarch64-macos" RATTLE_LIB=none bash "$R/tools/rattle-mac/build.sh" "$b/hello.crates" \
    -o "$b/hello/hello" --store "$cache/lib-store" --jobs "$jobs" ${slotarg[@]+"${slotarg[@]}"} > "$b/build.log" 2>&1 ||
    { tail -20 "$b/build.log" >&2; die "the bundle's build failed ($b/build.log)"; }
  out=$( (cd "$b" && ./hello/hello) ) || die "hello: exit $?"
  [ "$out" = hello ] || die "hello printed $out"
  name=rattle-lib-aarch64-macos
  # build.sh's own name for it, which has the oldest macOS in it.
  chash=$({ echo "$MACOSX_DEPLOYMENT_TARGET"; cat "$rt/shim.c" "$rt/shim.h" "$rt/threads.c" "$rt/threads.h" 2>/dev/null; } |
    shasum -a 256 | cut -c 1-12)
  python3 "$here/pack-lib.py" "$b/hello/hello.build/last-build.json" "$cache/lib-store" "$work/dist/$name.tar.gz" "$name" \
    "$rsha" "$full" "$source_hash" "mac-$chash" || die "pack-lib.py failed"
  end "$(wc -c < "$work/dist/$name.tar.gz" | tr -d ' ') bytes compressed, $(cat "$work/dist/$name.tar.gz.size") unpacked"; rm "$work/dist/$name.tar.gz.size"
fi

# --- dist -------------------------------------------------------------------------------------------------------
(cd "$work/dist" && shasum -a 256 rattle-aarch64-macos $( [ $bundle = 0 ] || echo rattle-lib-aarch64-macos.tar.gz ) > SHA256SUMS)
{ echo "commit $full"
  echo "compiler_source $source_hash"
  echo "compact_baseline $compact"
  echo "proved_generator_and_encoder $proved"
  echo "proved_quick $proved_quick"
  echo "quick_arm64 $quick_arm64"
  echo "m6_arm64 $m6_arm64"
  echo "m6_mir_arm64 $m6_mir"
  echo "m6_native_arm64 $m6_native"
  echo "bootstrap_compiler_sha256 $csha"
  echo "antt_sha256 $(sha "$antt")"
  echo "image_key $image_key"
  echo "image_src_key $src_key"
  echo "shims_sha256 $shims_sha"
  echo "rattle_o_sha256 $(sha "$work/out/rattle.o")"
  echo "librattle_image_sha256 $(sha "$lib/librattle_image.a")"
  echo "native_libs ${native_libs[*]}"
  echo "targets_lines $(wc -l < "$work/targets.txt" | tr -d ' ')"
  echo "rustc $(cd "$work/tree/antt" && "$rustc" -V)"
  echo "clang $(clang --version | head -1)"
  echo "macos $(sw_vers -productVersion) $(uname -m)"
} > "$work/dist/BUILDINFO"
(cd "$work/dist" && shasum -a 256 BUILDINFO >> SHA256SUMS)
cat "$work/dist/SHA256SUMS" | tee -a "$log" >&2
say "done in $(perl -e "printf '%.0f', $(now) - $t_all") s: $work/dist"
