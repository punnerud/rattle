#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# build.sh CRATES -o OUT [OPTION...]: builds a Rattle program natively for arm64 macOS, with Rust crates
# (and C files) as a fallback through `extern "Rust"` (and `extern "C"`). See README.md beside this.
#
#   1. plan       crates.py reads CRATES (`NAME ROOT DEPS...`, `NAME rust:X.rs`, `NAME rust:Cargo.toml`,
#                 `NAME c:X.c`) and adds the library crates that are named but not given.
#   2. rattle     W6.3's selfbuild.py runs `rattle interface`, `codegen-interface` and `object --baseline`
#                 of every Rattle crate, --target aarch64-macos, into a content-keyed store (STORE).
#   3. shims      `rattle shims` for each Rattle crate with an `extern "Rust"` block.
#   4. rust       rustc (rlib) for each rust:X.rs, `cargo build --offline` for each rust:Cargo.toml; then
#                 each crate's shims as an rlib, and one staticlib root over them all.
#   5. c          clang -arch arm64 -O2 -c for each c: file.
#   6. link       `rattle link --unproved --target aarch64-macos` (a Mach-O object with `_main`).
#   7. mac-link   cc -arch arm64 linked.o [shim.o] [threads.o] C-objects librattle_foreign.a, then codesign -v; a C
#                 file of the runtime's only if something names it (c_halves.py). Says the route that the file got.
#                 With --self-link, P5.1's writer instead of cc (see README: what it cannot carry).
# With --prove, the proof driver (tools/prove/rattle-prove) proves the Rattle crates, the Mac's std among them. Step 2
# is skipped. Without Rust or C, OUT is what the driver's verdict compiled from the MIR that it checked; with them, the
# driver compiles the sources, and steps 3 to 7 link its objects (and its C half) with theirs.
#
# Options:
#   -o OUT                 the executable (required)
#   --jobs N               compiler processes and cargo jobs (default 2)
#   --store DIR            selfbuild's store (default $RATTLE_STORE/store-<rattle's sha256>, and RATTLE_STORE
#                          defaults to ~/Library/Caches/rattle-mac; the store grows, so put it on a big disk)
#   --lib PATH             the prebuilt library bundle (rattle-lib-aarch64-macos: a folder or its .tar.gz), whose
#                          core..std entries go into the store before the build, so they are not rebuilt. Default:
#                          $RATTLE_LIB, else share/rattle/rattle-lib-aarch64-macos beside RATTLE_BIN's bin/ folder
#                          (where tools/release/install.sh puts it). `none` turns it off. A bundle made by another
#                          rattle is not used; one made from other library sources is used but matches no key.
#   --work DIR             intermediate files (default OUT.build)
#   --library DIR          the standard library's crates (default: this tree's library/)
#   --axiom PATH           passed to `rattle link` (repeatable)
#   --link-option OPT      another option of `rattle link`, e.g. "--stack-size 524288" (repeatable)
#   --slot DIR             a lock folder, held (mkdir) while Rattle steps run (default: none)
#   --self-link            link with P5.1's Mach-O writer instead of cc (experimental, see README)
#   --check-with-rustc     also build the program crate (a dialect .rs crate) with rustc, run both, compare
#   --run-args "ARGS"      the arguments of both runs of --check-with-rustc
#   --run-timeout S        seconds that each of those runs may take (default 120; SIGALRM, 142, after)
#   --quick                experimental ARM64 Quick source build (Rattle with optional C, unproved)
#   --native-o3            the same with `rattle build -O3`: the original's O3 passes, and Quick or the one-pass
#                          generator for what they decline. The compiler has to have the proved encoder
#   --whole-program        with --native-o3, optimize all the crates as one
#   --far-calls all|own    calls that reach further than 128 MiB, in every crate or in all but the library's. They
#                          are longer and slower. The link names a function that needs them. Baseline only
#   --prove                prove the Rattle crates with the proof driver (RATTLE_PROVE, default this tree's
#                          tools/prove/rattle-prove; RATTLE_PROVE_ARGS adds words, e.g. "--threads 4"), and build OUT
#                          from what it proved; it refuses --axiom and another --library, and exits 5 if a proof fails
#   --validate-typed       decode MIR, replay the verdict and relink (defaults to --validate-entry)
#   --validate-crate NAME check every surviving function of a library with --validate-typed (repeatable)
#   --validate-entry       check one direct u8 call or two dependent calls from the MIR entry
#   --validate-leaf NAME   also check one linked ARM64 leaf against the verdict with AnTT (repeatable)
#                          implies --prove, baseline only. See M7-validate for the supported subset.
#   --o3, -O3              imply --prove; compile the verdict's exact MIR with the experimental LLVM
#                          ARM64 backend at O3. Unsupported lowering fails instead of producing a stub.
#   --unproved-o3          compile the Rattle crates' MIR with the same LLVM backend, without a proof, and link C
#                          crates with it. No verdict covers the program, and LLVM isn't told of any proof's facts.
#                          Only numbers and pointers, and structs around one, may cross extern "C"; Rust crates
#                          are refused
#                          The library's MIR is made once and kept in the store (library_mir.py)
# Environment: RATTLE_BIN (default: `rattle` on PATH), RUSTC (default Homebrew's rustc, or
#   rustup's stable one if Homebrew's standard library is for a newer macOS than OUT), CARGO, CC, OBJCOPY,
#   MACHO_EXEC (the writer's driver, for --self-link with a `rattle` that has no `link --executable`),
#   RATTLE_STORE and RATTLE_LIB (above), MACOSX_DEPLOYMENT_TARGET (the oldest macOS for OUT, 13.0 or later, default 13.0),
#   RATTLE_PROVE. Exit status: 0 built (and the rustc check agreed), 1 build failed, 2 usage,
#   3 --check-with-rustc found a difference, 4 rustc refused the dialect crate, 5 --prove failed.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(cd "$here/../.." && pwd)
source "$tree/tools/prove/lock.sh"
# The oldest macOS that runs what is built. clang, cc, rustc and cargo all read this. The runtime calls functions that
# came with 13.0. A program with an older one in its header would fail at its start there.
case ${MACOSX_DEPLOYMENT_TARGET:=13.0} in
  [0-9] | [0-9].* | 1[0-2] | 1[0-2].*)
    echo "rattle-mac: MACOSX_DEPLOYMENT_TARGET is $MACOSX_DEPLOYMENT_TARGET, but Rattle needs macOS 13.0, so that is used" >&2
    MACOSX_DEPLOYMENT_TARGET=13.0 ;;
esac
export MACOSX_DEPLOYMENT_TARGET
LIBS=core,os,access,heap,global,alloc,std

usage() { sed -n '5,/^#   RATTLE_PROVE\./p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
crates= out= jobs=2 store= lib=${RATTLE_LIB:-} work= library=$tree/library slot=none self_link=0 check=0 prove=0 quick=0 native_o3=0 whole_program= o3=0 unproved_o3=0 run_args= run_timeout=120
axioms=() link_options=() far_calls=() validate_leaves=() validate_crates=() validate_options=() validate=0 typed=0
while [ $# -gt 0 ]; do
  case $1 in
    -o) out=$2; shift 2 ;;
    --jobs) jobs=$2; shift 2 ;;
    --store) store=$2; shift 2 ;;
    --lib) lib=$2; shift 2 ;;
    --work) work=$2; shift 2 ;;
    --library) library=$2; shift 2 ;;
    --axiom) axioms+=(--axiom "$2"); shift 2 ;;
    --link-option) read -r -a more <<< "$2"; link_options+=("${more[@]}"); shift 2 ;;
    --slot) slot=$2; shift 2 ;;
    --self-link) self_link=1; shift ;;
    --check-with-rustc) check=1; shift ;;
    --run-args) run_args=$2; shift 2 ;;
    --run-timeout) run_timeout=$2; shift 2 ;;
    --quick) quick=1; shift ;;
    --native-o3) native_o3=1; shift ;;
    --whole-program) whole_program=--whole-program; shift ;;
    --far-calls) case ${2:-} in all | own) ;; *) usage ;; esac; far_calls=(--far-calls "$2"); shift 2 ;;
    --prove) prove=1; shift ;;
    --validate-typed)
      typed=1; prove=1; validate=1; shift ;;
    --validate-entry)
      prove=1; validate=1; validate_options=(--validate-entry); shift ;;
    --validate-crate)
      [ $# -ge 2 ] && [[ "$2" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_-]*$ ]] || usage
      typed=1; prove=1; validate=1; validate_crates+=("--validate-crate=$2"); shift 2 ;;
    --validate-leaf)
      [ $# -ge 2 ] && [[ "$2" == *::* && "$2" != -* ]] || usage
      prove=1; validate=1; validate_leaves+=("$2"); shift 2 ;;
    --o3 | -O3) prove=1; o3=1; shift ;;
    --unproved-o3) unproved_o3=1; shift ;;
    -h | --help) usage ;;
    -*) echo "error: unknown option $1" >&2; usage ;;
    *) [ -z "$crates" ] || { echo "error: one CRATES file only" >&2; exit 2; }; crates=$1; shift ;;
  esac
done
[ -n "$crates" ] && [ -n "$out" ] || usage
[ -z "$whole_program" ] || [ "$native_o3" = 1 ] || { echo "error: --whole-program needs --native-o3" >&2; exit 2; }
[ ${#far_calls[@]} = 0 ] || [ "$quick$native_o3$prove$unproved_o3" = 0000 ] || { echo "error: --far-calls is for the baseline only" >&2; exit 2; }
if [ "$typed" = 1 ] && [ ${#validate_leaves[@]} = 0 ] && [ ${#validate_crates[@]} = 0 ]; then validate_options=(--validate-entry); fi
[ "$(uname -s)-$(uname -m)" = Darwin-arm64 ] || { echo "error: build.sh is for arm64 macOS" >&2; exit 2; }
[ -f "$crates" ] || { echo "error: no crates file $crates" >&2; exit 2; }
case $out in *.app) echo "error: $out ends in .app, which macOS kills at exec" >&2; exit 2 ;; esac
[ ! -d "$out" ] || { echo "error: $out is a folder" >&2; exit 2; }
absolute() { (cd "$(dirname "$1")" && echo "$(pwd -P)/$(basename "$1")"); }
mkdir -p "$(dirname "$out")" && out=$(absolute "$out")
work=${work:-$out.build}
mkdir -p "$work" && work=$(cd "$work" && pwd -P)

now() { perl -MTime::HiRes=time -e 'printf "%.2f", time'; }
since() { perl -e "printf '%.1f', $(now) - $1"; }
say() { echo "rattle-mac: $*" >&2; }
die() { echo "error: rattle-mac: $*" >&2; exit 1; }
t_all=$(now)

# check_with_rustc: --check-with-rustc, the program crate under rustc, a differential test; exits 3 or 4 if it fails
check_with_rustc() {
  root=$(q "print(next(r for r in p['rattle'] if r['name'] == '$program')['root'])")
  others=$(q "print(' '.join(d for d in next(r for r in p['rattle'] if r['name'] == '$program')['deps'] if d not in ('core','os','access','global','alloc','heap','std')))")
  [ -z "$others" ] || die "--check-with-rustc: $program uses Rattle crates ($others); only a crate over the standard library is checked"
  cw=$work/rustc-check
  rm -rf "$cw"; mkdir -p "$cw"
  cp -RL "$(dirname "$root")" "$cw/src"
  # The two mechanical edits of variant B's rustc-dialect.sh: no #![dialect(Rust)], .rt files renamed .rs; and
  # Rattle's `fn main() -> u8` (the exit status) is renamed, with a two-line main that calls it.
  find "$cw/src" -name '*.rt' | while read -r f; do sed '/^#!\[dialect(Rust)\]/d' "$f" > "${f%.rt}.rs"; rm "$f"; done
  rroot=$cw/src/$(basename "${root%.rt}").rs; [ -f "$rroot" ] || rroot=$cw/src/$(basename "$root")
  if grep -q '^fn main() -> u8' "$rroot"; then
    sed -i '' 's/^fn main() -> u8/fn rattle_main() -> u8/' "$rroot"
    printf '\nfn main() { std::process::exit(rattle_main() as i32) }\n' >> "$rroot"
  fi
  if ! "$RUSTC" --edition 2024 --crate-type bin --crate-name "$program" -O -o "$cw/prog" "$rroot" > "$cw/rustc.log" 2>&1; then
    printf '%s\trustc-refused\t%s\n' "$program" "$(grep -m1 -E '^error' "$cw/rustc.log")" | tee "$work/check.tsv" >&2
    exit 4
  fi
  run() { # BINARY TAG: runs it in a fresh folder, as a test would
    mkdir -p "$cw/run-$2"
    # shellcheck disable=SC2086
    (cd "$cw/run-$2" && perl -e 'alarm shift; exec @ARGV' "$run_timeout" "$1" $run_args > stdout 2> stderr < /dev/null); echo $?
  }
  s_rattle=$(run "$out" rattle) s_rustc=$(run "$cw/prog" rustc)
  same=differs; cmp -s "$cw/run-rattle/stdout" "$cw/run-rustc/stdout" && same=same
  verdict=agree; [ "$s_rattle" = "$s_rustc" ] && [ $same = same ] || verdict=DIFFER
  printf '%s\t%s\trattle status %s, rustc status %s, stdout %s (%s bytes)\n' "$program" "$verdict" "$s_rattle" "$s_rustc" \
    "$same" "$(wc -c < "$cw/run-rattle/stdout" | tr -d ' ')" | tee "$work/check.tsv" >&2
  [ $verdict = agree ] || exit 3
}


# --- tools ------------------------------------------------------------------------------------------
RATTLE_BIN=${RATTLE_BIN:-$(command -v rattle || true)}
[ -n "$RATTLE_BIN" ] && [ -x "$RATTLE_BIN" ] || die "no rattle binary: put it on PATH or set RATTLE_BIN"
RATTLE_BIN=$(absolute "$RATTLE_BIN")
rsha=$(shasum -a 256 "$RATTLE_BIN" | cut -c 1-64)
store=${store:-${RATTLE_STORE:-$HOME/Library/Caches/rattle-mac}/store-${rsha:0:12}}
if [ $prove = 0 ]; then
  mkdir -p "$store" && store=$(cd "$store" && pwd -P)
  say "rattle $RATTLE_BIN (sha256 ${rsha:0:16}), store $store, work $work"
else  # the driver compiles the Rattle crates into its own work folder and cache; selfbuild's store isn't used
  say "rattle $RATTLE_BIN (sha256 ${rsha:0:16}), work $work"
fi

# --- 1. plan ----------------------------------------------------------------------------------------
# A Mac's std is library/std with std/macos in front of it (lay_std.py), laid in the work folder.
given_library=$library
if [ -d "$library/std/macos" ]; then
  python3 -B "$here/lay_std.py" "$work/library" "$library" || die "can't lay the Mac's std from $library"
  library=$work/library
fi
program=$(python3 "$here/crates.py" plan "$crates" "$library" "$work") || exit 1
plan=$work/plan.json
q() { python3 -c "import json,sys; p=json.load(open('$plan')); $1"; }
n_rust=$(q 'print(len(p["rust"]))')
n_c=$(q 'print(len(p["c"]))')
say "program $program: $(q 'print(len(p["rattle"]))') Rattle crates, $n_rust Rust, $n_c C"

if [ "$quick" = 1 ] || [ "$native_o3" = 1 ]; then
  whole=--quick; [ "$native_o3" = 0 ] || whole=--native-o3
  [ "$quick$native_o3" != 11 ] || die "--quick cannot be combined with --native-o3"
  [ "$prove" = 0 ] || die "$whole cannot be combined with --prove or --o3"
  [ "$unproved_o3" = 0 ] || die "$whole cannot be combined with --unproved-o3"
  [ "$n_rust" = 0 ] || die "$whole does not support Rust crates"
  [ "$self_link" = 0 ] && [ "$check" = 0 ] && [ "$slot" = none ] &&
    [ ${#axioms[@]} = 0 ] && [ ${#link_options[@]} = 0 ] || die "unsupported option with $whole"
  if [ "$native_o3" = 1 ]; then
    python3 "$here/quick.py" "$RATTLE_BIN" "$plan" "$jobs" "$out" -O3 $whole_program || die "native O3 build failed"
    codesign -v "$out" || die "codesign rejected $out"
    say "native O3 build finished in $(since "$t_all") s"
    exit 0
  fi
  bindir=$(dirname "$RATTLE_BIN")
  found=0
  for meta in "$bindir" "$bindir/../share/rattle/quick"; do
    if grep -qxE '(quick_arm64|proved_quick) 1' "$meta/BUILDINFO" 2>/dev/null &&
       grep -Fqx "$rsha  rattle-aarch64-macos" "$meta/SHA256SUMS" 2>/dev/null; then
      found=1
      break
    fi
  done
  [ "$found" = 1 ] || die "--quick needs a matching Quick compiler and BUILDINFO (install.sh --quick)"
  grep -qx 'proved_quick 1' "$meta/BUILDINFO" || say "note: this compiler has Quick with the older encoder, which isn't proved"
  python3 "$here/quick.py" "$RATTLE_BIN" "$plan" "$jobs" "$out" || die "Quick build failed"
  codesign -v "$out" || die "codesign rejected $out"
  say "Quick source build finished in $(since "$t_all") s"
  exit 0
fi

if [ $check = 1 ] || [ "$n_rust" -gt 0 ] || grep -rlqs 'extern "Rust"' $(q 'print(" ".join(__import__("os").path.dirname(r["root"]) for r in p["rattle"] if not r["library"]))'); then
  # The oldest macOS that a rustc's standard library is built for: rustup's says 11.0, Homebrew's the system it's on.
  rust_oldest() {
    otool -l "$("$1" --print sysroot)"/lib/rustlib/aarch64-apple-darwin/lib/libcore-*.rlib 2>/dev/null |
      awk '$1 == "minos" { print $2 }' | sort -V | tail -1
  }
  newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]; }
  if [ -z "${RUSTC:-}" ]; then
    for c in /opt/homebrew/bin/rustc "$(command -v rustc)" "$HOME"/.rustup/toolchains/stable-*/bin/rustc; do
      [ -x "$c" ] && "$c" --version > /dev/null 2>&1 || continue
      RUSTC=${RUSTC:-$c}
      newer "$(rust_oldest "$c")" "$MACOSX_DEPLOYMENT_TARGET" || { RUSTC=$c; break; }
    done
  fi
  [ -n "${RUSTC:-}" ] || die "no rustc: brew install rust, or set RUSTC"
  rust_min=$(rust_oldest "$RUSTC")
  if newer "$rust_min" "$MACOSX_DEPLOYMENT_TARGET"; then
    say "warning: $RUSTC has a standard library for macOS $rust_min, so $out needs that too; rustup's stable Rust has one for 11.0"
    export MACOSX_DEPLOYMENT_TARGET=$rust_min
  fi
  say "$("$RUSTC" --version) ($("$RUSTC" -vV | grep '^LLVM'))"
fi

if [ "$unproved_o3" = 1 ]; then
  [ "$prove" = 0 ] || die "--unproved-o3 cannot be combined with --prove or --o3"
  [ "$n_rust" = 0 ] || die "--unproved-o3 cannot link Rust crates"
  [ "$self_link" = 0 ] && [ ${#axioms[@]} = 0 ] && [ ${#link_options[@]} = 0 ] ||
    die "--unproved-o3 does not support --self-link, --axiom or --link-option"
  case $work in *[[:space:]]*) die "--unproved-o3 needs a --work folder without spaces" ;; esac
fi

# --- 0. --prove: the driver proves the Rattle crates, and OUT is built from what it proved --------------------
# The driver gets the Rattle crates only, as `NAME=FOLDER,DEPENDENCY...` with the library's left out; Rust and C
# crates are never proved. It compiles the Rattle crates itself. selfbuild's store is not used under --prove.
rust_importers=$(for r in $(q 'print(" ".join(r["root"] for r in p["rattle"] if not r["library"]))'); do
  grep -rlqs 'extern "Rust"' "$(dirname "$r")" && echo "$r"; done)
proved_objects=
if [ $prove = 1 ]; then
  fail_prove() { echo "error: --prove: $*" >&2; exit 5; }
  [ "$(cd "$given_library" && pwd -P)" = "$(cd "$tree/library" && pwd -P)" ] ||
    fail_prove "the driver proves this tree's library ($tree/library), so --library $given_library can't be used with it"
  [ ${#axioms[@]} = 0 ] || fail_prove "rattle-prove takes a crate's axioms from its BUILD.bazel (axioms = [...]), not from --axiom"
  if [ -z "${RATTLE_PROVE:-}" ]; then
    for c in "$tree"/tools/prove/rattle-prove "$(command -v rattle-prove)"; do
      [ -n "$c" ] && [ -x "$c" ] && { RATTLE_PROVE=$c; break; }
    done
  fi
  [ -n "${RATTLE_PROVE:-}" ] && [ -x "$RATTLE_PROVE" ] || fail_prove "no proof driver (tools/prove/rattle-prove; or set RATTLE_PROVE)"
  if [ "$o3" = 1 ]; then
    "$RATTLE_PROVE" --help 2>/dev/null | grep -q -- '--mir' ||
      fail_prove "$RATTLE_PROVE cannot export verdict MIR; use this tree's tools/prove/rattle-prove"
  else
    "$RATTLE_PROVE" --help 2>/dev/null | grep -q -- '--no-link' ||
      fail_prove "$RATTLE_PROVE has no --objects and --no-link, so build.sh can't build from what it proved; use this tree's tools/prove/rattle-prove"
  fi
  foreign=0
  [ "$n_rust" = 0 ] && [ "$n_c" = 0 ] && [ -z "$rust_importers" ] || foreign=1
  if [ "$validate" = 1 ]; then
    [ "$o3" = 0 ] || fail_prove "linked ARM64 validation requires the ARM64 baseline backend"
    [ "$foreign" = 0 ] || fail_prove "linked ARM64 validation requires an executable linked by the proof driver"
    [ -f "$tree/tools/arm64-port/M7-validate/check.py" ] || fail_prove "linked ARM64 validation needs a source checkout"
    ANTT=${ANTT:-"$tree/build/cargo-mac/release/antt"}
    [ -x "$ANTT" ] || fail_prove "linked ARM64 validation needs ANTT set to an executable checker"
    export ANTT
  fi
  if [ "$o3" = 1 ]; then
    [ "$foreign" = 0 ] || die "--o3 cannot link Rust or C crates; use --prove for the baseline build"
    [ "$self_link" = 0 ] || die "--o3 uses LLVM and clang's native linker; --self-link is not supported"
    [ ${#link_options[@]} = 0 ] || die "--o3 does not support baseline --link-option arguments"
  fi
  pdir=$work/prove
  mkdir -p "$pdir/stage"
  specs=()
  while IFS=$'\t' read -r name root deps; do
    folder=$(dirname "$root")
    if [ "$(basename "$folder")" = src ]; then folder=$(dirname "$folder")
    else mkdir -p "$pdir/stage/$name"; ln -sfn "$folder" "$pdir/stage/$name/src"
         folder=$pdir/stage/$name; fi
    specs+=("$name=$folder${deps:+,$deps}")
  done < <(q 'print("\n".join("%s\t%s\t%s" % (r["name"], r["root"], ",".join(r["direct"])) for r in p["rattle"] if not r["library"]))')
  # The driver writes the executable in the work folder, under OUT's name, since an ad hoc signature names the file. OUT is removed first: a refused proof leaves none.
  proved=$pdir/$(basename "$out") proved_objects=$pdir/objects.tsv
  rm -f "$out" "$out.sha256" "$proved" "$proved.sha256" "$proved_objects"
  if [ "$validate" = 1 ]; then
    rm -f "$proved.mir" || fail_prove "cannot clear the previous verdict"
  fi
  proof_mode_args=()
  if [ "$typed" = 1 ]; then
    inputs=$(mktemp "$pdir/validation-inputs.XXXXXXXX") || fail_prove "cannot stage validation inputs"
    proof_mode_args=(--validation-inputs "$inputs")
  fi
  if [ "$o3" = 1 ]; then
    # The successful verdict is the only input to the optimizer. Request MIR
    # directly so the proof driver never needs to compile baseline objects.
    proved_mir=$proved.mir
    llvm_dir=$work/llvm
    optimized=$llvm_dir/$(basename "$out")
    rm -f "$proved_mir" "$optimized" "$optimized.ll" "$optimized.o" "$optimized.sys.c" \
      "$optimized.wrap.o" "$optimized.report.json" "$work/llvm.log"
    pargs=(--rattle "$RATTLE_BIN" --source "$tree" --work "$pdir/work")
    proof_mode_args=(--target aarch64-macos --output "$proved_mir" --mir)
  else
    pargs=(--rattle "$RATTLE_BIN" --source "$tree" --output "$proved" --work "$pdir/work")
    # Without these, the driver's verdict compiles the MIR that it proved. With them, the sources are compiled again.
    [ $foreign$validate = 00 ] || pargs+=(--objects "$proved_objects")
    [ $foreign = 0 ] || pargs+=(--no-link)
  fi
  t=$(now)
  # shellcheck disable=SC2086
  "$RATTLE_PROVE" "${pargs[@]}" ${link_options[@]+"${link_options[@]}"} ${RATTLE_PROVE_ARGS:-} ${proof_mode_args[@]+"${proof_mode_args[@]}"} "${specs[@]}" > "$work/prove.log" 2>&1
  st=$?
  say "phase prove $(since "$t") s ($RATTLE_PROVE exit $st; $work/prove.log)"
  if [ $st != 0 ]; then
    tail -20 "$work/prove.log" >&2
    # A verdict for aarch64-macos has no --image, so it takes no axioms for foreign code (rattle's arguments.rt).
    [ $foreign = 0 ] || ! grep -q "which is foreign or which its crate's theorem leaves out" "$work/prove.log" ||
      echo "error: --prove: a verdict for aarch64-macos takes no foreign code, so a program whose Rattle crates call" \
        "Rust or C can't be proved yet (its Rattle libraries can); build it without --prove" >&2
    exit 5
  fi
  if [ "$o3" = 1 ]; then
    [ -s "$proved_mir" ] || fail_prove "the driver wrote no verdict MIR $proved_mir"
    mkdir -p "$llvm_dir" || die "cannot create $llvm_dir"
    t=$(now)
    if ! MIR2LL_FLAGS= RT_CACHE="$llvm_dir/runtime" "$tree/tools/variant-b-llvm/build.sh" \
         "$optimized" macos-arm64 O3 --verdict "$proved_mir" > "$work/llvm.log" 2>&1; then
      tail -20 "$work/llvm.log" >&2
      die "LLVM O3 could not compile the verified MIR; see $work/llvm.log"
    fi
    say "phase llvm O3 $(since "$t") s ($work/llvm.log)"
    # Publish only after lowering, linking and signature validation succeed.
    [ -x "$optimized" ] || die "LLVM wrote no executable $optimized"
    tmp_out=$(mktemp "${out}.tmp.XXXXXXXX") || die "cannot create temporary output beside $out"
    if ! cp -p "$optimized" "$tmp_out" || ! codesign -v "$tmp_out" 2> "$work/codesign.log" || ! mv -f "$tmp_out" "$out"; then
      rm -f "$tmp_out"
      die "could not publish the LLVM executable $out; see $work/codesign.log"
    fi
    say "proved: $out was compiled from verdict MIR $proved_mir by experimental LLVM O3 (machine code not formally proved)"
    say "built $out in $(since "$t_all") s; LLVM report: $optimized.report.json"
    [ $check = 1 ] || exit 0
    check_with_rustc
    exit 0
  fi
  if [ $foreign$validate != 00 ]; then
    [ -s "$proved_objects" ] || fail_prove "the driver listed no objects ($proved_objects)"
  fi
  if [ $foreign = 0 ]; then
    [ -x "$proved" ] || fail_prove "the driver wrote no executable $proved"
    if [ "$validate" = 1 ]; then
      evidence=$(mktemp -d "$work/validation.XXXXXXXX") || fail_prove "cannot create validation directory"
      validator=("$tree/tools/arm64-port/M7-validate/check.py")
      if [ "$typed" = 1 ]; then
        [ -s "$inputs" ] || fail_prove "proof driver did not record the validation inputs"
        validator=("$tree/tools/arm64-port/M7-validate/native.py" --compiler "$RATTLE_BIN" --inputs "$inputs")
      fi
      python3 -B "${validator[@]}" --proof-dir "$pdir" --work "$evidence/proof" \
        ${validate_options[@]+"${validate_options[@]}"} ${validate_crates[@]+"${validate_crates[@]}"} -- "$proved" ${validate_leaves[@]+"${validate_leaves[@]}"} || \
        fail_prove "linked ARM64 validation failed"
      # Publish exactly the bytes just checked, even when OUT and the
      # proof directory are on different volumes.
      tmp_out=$(mktemp "${out}.tmp.XXXXXXXX") || fail_prove "cannot stage checked output"
      if ! cp -p "$proved" "$tmp_out" ||
         ! python3 -c 'import hashlib,json,sys
with open(sys.argv[1]) as report, open(sys.argv[2], "rb") as image, open(sys.argv[3], "rb") as mir:
    expected = json.load(report)
    sys.exit(expected["executable_sha256"] != hashlib.sha256(image.read()).hexdigest()
             or expected["verdict_sha256"] != hashlib.sha256(mir.read()).hexdigest())' \
           "$evidence/proof/report.json" "$tmp_out" "$proved.mir" ||
         ! codesign -v "$tmp_out" 2> "$work/codesign.log" || ! mv -f "$tmp_out" "$out"; then
        rm -f "$tmp_out"
        fail_prove "could not publish the validated executable"
      fi
      say "ARM64 validation report $evidence/proof/report.json"
    else
      cp "$proved" "$out" && codesign -v "$out" 2> "$work/codesign.log" || { cat "$work/codesign.log" >&2; die "codesign -v rejects $out"; }
    fi
    # The record of the program's SHA-256, which `shasum -a 256 -c` reads from the program's folder.
    [ ! -e "$proved.sha256" ] || cp "$proved.sha256" "$out.sha256" || die "can't write $out.sha256"
    if [ "$validate" = 1 ]; then
      say "proved: $out is the driver's executable, compiled from the sources that the verdict holds for;" \
        "its objects: $proved_objects"
    else
      say "proved: $out is the driver's executable, compiled from the MIR that the verdict verified;" \
        "no theorem covers the file or the runtime in C"
    fi
    say "built $out in $(since "$t_all") s"
    [ $check = 1 ] || exit 0
    check_with_rustc
    exit 0
  fi
  say "proved: the driver compiled the Rattle crates and stopped before the link;" \
    "steps 3 to 7 link its objects ($proved_objects) with the Rust and C ones"
fi
# proved_dir NAME: the driver's folder of a crate (NAME.rto, NAME.interface, NAME.rtc)
proved_dir() { awk -F '\t' -v n="$1" '$1 == "crate" && $2 == n { print $3; found = 1 } END { exit !found }' "$proved_objects" ||
  die "the driver's list $proved_objects has no crate $1"; }

# --- 2. Rattle crates by selfbuild -------------------------------------------------------------------
if [ $prove = 0 ]; then
t=$(now)
lock=$store.lock
take_lock "$lock" rattle-mac || die "can't take $lock"
trap 'give_lock "$lock"' EXIT
trap 'exit 130' INT TERM
rm -f "$store/last-build.json"
# The library bundle: its entries are selfbuild's own, keyed by the rattle's sha256 and the library's sources,
# so copying them into the store is all it takes; selfbuild still checks each key and what it was built against.
if [ -z "$lib" ]; then
  for c in "$(dirname "$RATTLE_BIN")/../share/rattle/rattle-lib-aarch64-macos" \
           "$(dirname "$RATTLE_BIN")/../share/rattle/rattle-lib-aarch64-macos.tar.gz"; do
    [ -e "$c" ] && { lib=$c; break; }
  done
fi
if [ -n "$lib" ] && [ "$lib" != none ]; then
  [ -e "$lib" ] || die "--lib $lib: no such file or folder"
  python3 - "$lib" "$store" "$rsha" >&2 <<'EOF' || die "could not read the library bundle $lib"
import json, os, shutil, sys, tarfile, tempfile
lib, store, rsha = sys.argv[1:]
tmp = None
if os.path.isfile(lib):
    tmp = tempfile.mkdtemp(dir=store)
    with tarfile.open(lib) as t:
        try:
            t.extractall(tmp, filter="data")
        except TypeError:  # Python before 3.12 (Xcode's 3.9): the members are plain files, checked here
            if any(x.name.startswith("/") or ".." in x.name.split("/") or not (x.isfile() or x.isdir()) for x in t):
                sys.exit("error: %s has an unsafe member" % lib)
            t.extractall(tmp)
    tops = os.listdir(tmp)
    if len(tops) != 1:
        sys.exit("error: %s holds %s, not one folder" % (lib, tops))
    root = os.path.join(tmp, tops[0])
else:
    root = lib
m = json.load(open(os.path.join(root, "MANIFEST.json")))
if m.get("format") != 1 or m.get("target") != "aarch64-macos":
    sys.exit("error: %s is not an aarch64-macos library bundle of format 1" % lib)
if m["rattle_sha256"] != rsha:
    print("rattle-mac: library bundle %s was made by rattle %s, not this one (%s): not used" % (lib, m["rattle_sha256"][:16], rsha[:16]))
else:
    added = 0
    parts = [os.path.join("crates", n, k) for n, k in sorted(m["crates"].items())] + [m["runtime"]]
    for part in parts:
        dst = os.path.join(store, part)
        if os.path.isdir(dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copytree(os.path.join(root, part), dst + ".tmp")
        os.rename(dst + ".tmp", dst)
        added += 1
    print("rattle-mac: library bundle %s (commit %s): %d of %d entries added to the store" % (lib, m["commit"][:12], added, len(parts)))
if tmp:
    shutil.rmtree(tmp)
EOF
fi
slotopt=(); [ "$slot" = none ] || slotopt=(--slot "$slot" --slot-poll 2)
python3 "$tree/tools/arm64-port/W6.3/selfbuild.py" build --rattle "$tree" --crates "$work/rattle.crates" \
  --stage1 "$RATTLE_BIN" --store "$store" --compile-target aarch64-macos --jobs "$jobs" ${far_calls[@]+"${far_calls[@]}"} ${slotopt[@]+"${slotopt[@]}"} \
  > "$work/selfbuild.out" 2> "$work/selfbuild.err"
st=$?
cp "$store/last-build.json" "$work/last-build.json" 2>/dev/null
give_lock "$lock"; trap - EXIT INT TERM
grep -hE '^(ok |PROBLEM)' "$work/selfbuild.out" >&2
say "phase rattle $(since "$t") s (selfbuild exit $st)"
if [ $st != 0 ]; then
  python3 - "$work/last-build.json" >&2 <<'EOF'
import json, sys
try:
    s = json.load(open(sys.argv[1]))
except OSError:
    sys.exit("selfbuild wrote no last-build.json; see selfbuild.err")
for p in s["problems"]:
    print("--- %s %s:" % (p["crate"], p["step"]))
    print("\n".join(p["text"].rstrip().splitlines()[-25:]))
EOF
  die "a Rattle step failed ($work/selfbuild.err)"
fi
fi
if [ $prove = 1 ]; then
  out_of() { # NAME KIND: the driver's output, as the proofs' work and cache folders hold it
    local d; d=$(proved_dir "$1") || exit 1
    case $2 in interface) echo "$d/$1.interface" ;; codegen-interface) echo "$d/$1.rtc" ;; object) echo "$d/$1.rto" ;; esac
  }
else
  out_of() { python3 "$here/crates.py" keys "$work/last-build.json" "$store" "$1" "$2"; }
fi
deps_options() { # the --interface/--codegen-interface options of a crate's direct dependencies
  local d
  for d in $(q "print(' '.join(next(r for r in p['rattle'] if r['name'] == '$1')['deps']))"); do
    echo "--interface"; out_of "$d" interface; echo "--codegen-interface"; out_of "$d" codegen-interface
  done
}

# --- 3. shims ----------------------------------------------------------------------------------------
t=$(now)
shimmed=()
mkdir -p "$work/rust"
for name in $(q 'print(" ".join(r["name"] for r in p["rattle"] if not r["library"]))'); do
  root=$(q "print(next(r for r in p['rattle'] if r['name'] == '$name')['root'])")
  grep -rlqs 'extern "Rust"' "$(dirname "$root")" || continue
  opts=(); while IFS= read -r line; do opts+=("$line"); done < <(deps_options "$name")
  "$RATTLE_BIN" shims --library-crates $LIBS --crate-name "$name" --target aarch64-macos ${opts[@]+"${opts[@]}"} \
    --output "$work/rust/$name.shims.rs" "$root" > "$work/rust/$name.shims.log" 2>&1 ||
    { cat "$work/rust/$name.shims.log" >&2; die "rattle shims $name failed"; }
  grep -q 'no_mangle' "$work/rust/$name.shims.rs" && shimmed+=("$name")
done
[ ${#shimmed[@]} = 0 ] || say "phase shims $(since "$t") s (${shimmed[*]})"

# --- 4. Rust crates, the shims' rlibs, one staticlib ---------------------------------------------------
foreign_a= native_libs=()
if [ "$n_rust" -gt 0 ] || [ ${#shimmed[@]} -gt 0 ]; then
  t=$(now)
  externs=() deps_dirs=()
  # 4a. Cargo packages: one carrier package that depends on each, so that one `cargo build --offline` builds
  # them and their dependencies (nothing is written beside the packages: the lock file and target folder are
  # the carrier's).
  if [ "$(q 'print(sum(r["kind"] == "cargo" for r in p["rust"]))')" -gt 0 ]; then
    if [ -z "${CARGO:-}" ]; then
      for c in /opt/homebrew/bin/cargo "$(command -v cargo)" "$HOME"/.rustup/toolchains/stable-*/bin/cargo; do
        [ -x "$c" ] && "$c" --version > /dev/null 2>&1 && { CARGO=$c; break; }
      done
    fi
    [ -n "${CARGO:-}" ] || die "no working cargo (set CARGO)"
    say "cargo $CARGO ($("$CARGO" --version)), rustc $RUSTC"
    cw=$work/cargo
    mkdir -p "$cw"
    python3 - "$plan" "$cw" <<'EOF' || exit 1
import json, os, sys, tomllib
p = json.load(open(sys.argv[1])); cw = sys.argv[2]
lines = ['[package]', 'name = "rattle_mac_carrier"', 'version = "0.0.0"', 'edition = "2021"', 'publish = false',
         '[lib]', 'path = "lib.rs"', '[workspace]', '[dependencies]']
for r in p["rust"]:
    if r["kind"] != "cargo":
        continue
    package = tomllib.load(open(r["path"], "rb"))["package"]["name"]
    spec = {"path": os.path.dirname(r["path"]), "package": package}
    parts = ['path = %s' % json.dumps(spec["path"]), 'package = %s' % json.dumps(package)]
    if r["features"]:
        parts.append("features = %s" % json.dumps(r["features"]))
    if not r["default_features"]:
        parts.append("default-features = false")
    lines.append("%s = { %s }" % (r["name"], ", ".join(parts)))
open(os.path.join(cw, "Cargo.toml"), "w").write("\n".join(lines) + "\n")
open(os.path.join(cw, "lib.rs"), "w").write("")
EOF
    env RUSTC="$RUSTC" RUSTC_WRAPPER= CARGO_BUILD_RUSTC_WRAPPER= CARGO_TARGET_DIR="$cw/target" \
      "$CARGO" build --offline --release --lib -j "$jobs" --message-format=json-render-diagnostics \
      --manifest-path "$cw/Cargo.toml" > "$cw/messages.json" 2> "$cw/cargo.log" ||
      { tail -30 "$cw/cargo.log" >&2; die "cargo build --offline failed ($cw/cargo.log)"; }
    while IFS= read -r line; do externs+=(--extern "$line"); done < <(python3 - "$plan" "$cw/messages.json" <<'EOF'
import json, os, sys
p = json.load(open(sys.argv[1]))
art = {}
for line in open(sys.argv[2]):
    try:
        m = json.loads(line)
    except ValueError:
        continue
    if m.get("reason") == "compiler-artifact" and "lib" in m["target"]["kind"] + m["target"]["crate_types"]:
        for f in m["filenames"]:
            if f.endswith(".rlib"):
                art[os.path.realpath(m["manifest_path"])] = f
for r in p["rust"]:
    if r["kind"] == "cargo":
        f = art.get(os.path.realpath(r["path"]))
        if not f:
            sys.exit("error: cargo made no rlib for %s (is it a library package?)" % r["path"])
        print("%s=%s" % (r["name"], f))
EOF
    )
    deps_dirs+=(-L "dependency=$cw/target/release/deps")
    say "cargo: ${externs[*]}"
  fi
  # 4b. single-file Rust crates, in the order given
  for name in $(q 'print(" ".join(r["name"] for r in p["rust"] if r["kind"] == "rust"))'); do
    path=$(q "print(next(r for r in p['rust'] if r['name'] == '$name')['path'])")
    edition=$(q "print(next(r for r in p['rust'] if r['name'] == '$name')['edition'])")
    "$RUSTC" --edition "$edition" --crate-type rlib --crate-name "$name" -O ${externs[@]+"${externs[@]}"} \
      ${deps_dirs[@]+"${deps_dirs[@]}"} -L "dependency=$work/rust" "$path" -o "$work/rust/lib$name.rlib" \
      > "$work/rust/$name.log" 2>&1 || { cat "$work/rust/$name.log" >&2; die "rustc $path failed"; }
    externs+=(--extern "$name=$work/rust/lib$name.rlib")
  done
  # 4c. each Rattle crate's shims, as Bazel's compile_shims makes them: an rlib named CRATE_shims
  rootrs=$work/rust/rattle_foreign.rs
  : > "$rootrs"
  shim_externs=()
  for name in ${shimmed[@]+"${shimmed[@]}"}; do
    "$RUSTC" --edition 2024 --crate-type rlib --crate-name "${name}_shims" -O ${externs[@]+"${externs[@]}"} \
      ${deps_dirs[@]+"${deps_dirs[@]}"} -L "dependency=$work/rust" "$work/rust/$name.shims.rs" \
      -o "$work/rust/lib${name}_shims.rlib" > "$work/rust/${name}_shims.log" 2>&1 ||
      { cat "$work/rust/${name}_shims.log" >&2; die "rustc refused the shims of $name: an import's name or type does not match the Rust crate"; }
    echo "extern crate ${name}_shims;" >> "$rootrs"
    shim_externs+=(--extern "${name}_shims=$work/rust/lib${name}_shims.rlib")
  done
  # Every Rust crate is linked, even one that no shim uses (its constructors still run).
  for name in $(q 'print(" ".join(r["name"] for r in p["rust"]))'); do echo "extern crate $name;" >> "$rootrs"; done
  "$RUSTC" --edition 2024 --crate-type staticlib --crate-name rattle_foreign -O ${externs[@]+"${externs[@]}"} \
    ${shim_externs[@]+"${shim_externs[@]}"} ${deps_dirs[@]+"${deps_dirs[@]}"} -L "dependency=$work/rust" "$rootrs" \
    -o "$work/rust/librattle_foreign.a" --print native-static-libs > "$work/rust/rattle_foreign.log" 2>&1 ||
    { cat "$work/rust/rattle_foreign.log" >&2; die "rustc failed on the staticlib root"; }
  foreign_a=$work/rust/librattle_foreign.a
  read -r -a native_libs < <(sed -n 's/.*native-static-libs: //p' "$work/rust/rattle_foreign.log" | head -1)
  say "phase rust $(since "$t") s ($(wc -c < "$foreign_a" | tr -d ' ') bytes; native libs ${native_libs[*]-})"
fi

# --- 5. C files -----------------------------------------------------------------------------------------
c_objects=()
if [ "$n_c" -gt 0 ]; then
  t=$(now)
  mkdir -p "$work/c"
  while IFS=$'\t' read -r name file flags; do
    o=$work/c/$name-$(basename "$file" .c).o
    # shellcheck disable=SC2086
    clang -arch arm64 -O2 -c "$file" -o "$o" $flags 2> "$work/c/$name.log" || { cat "$work/c/$name.log" >&2; die "clang $file failed"; }
    c_objects+=("$o")
  done < <(q 'print("\n".join("%s\t%s\t%s" % (r["name"], f, " ".join(r["cflags"])) for r in p["c"] for f in r["files"]))')
  say "phase c $(since "$t") s (${#c_objects[@]} objects)"
fi

# --- --unproved-o3: every crate's MIR, then LLVM, which also links -------------------------------------------
if [ "$unproved_o3" = 1 ]; then
  [ -z "$rust_importers" ] || die "--unproved-o3 cannot link \`extern \"Rust\"\` blocks: $rust_importers"
  t=$(now)
  llvm_dir=$work/llvm
  optimized=$llvm_dir/$(basename "$out")
  mkdir -p "$llvm_dir" || die "cannot create $llvm_dir"
  rm -f "$out" "$optimized" "$optimized.report.json"
  mirs=() kept=
  while IFS=$'\t' read -r name is_library root; do
    opts=(); while IFS= read -r line; do opts+=("$line"); done < <(deps_options "$name")
    mir=("$RATTLE_BIN" mir --library-crates $LIBS --crate-name "$name" --target aarch64-macos ${opts[@]+"${opts[@]}"})
    # The library's MIR is kept in the store. The program's own crates are made every time.
    if [ "$is_library" = True ]; then
      mir=(python3 "$here/library_mir.py" "$store" "$name" "$llvm_dir/$name.mir" "${mir[@]}")
    else
      mir+=(--output "$llvm_dir/$name.mir")
    fi
    "${mir[@]}" "$root" > "$llvm_dir/$name.mir.log" 2>&1 ||
      { tail -20 "$llvm_dir/$name.mir.log" >&2; die "rattle mir $name failed"; }
    ! grep -qx "library MIR: $name kept" "$llvm_dir/$name.mir.log" || kept="$kept $name"
    mirs+=("$llvm_dir/$name.mir")
  done < <(q 'print("\n".join("%s\t%s\t%s" % (r["name"], r["library"], r["root"]) for r in p["rattle"]))')
  say "phase mir $(since "$t") s (from the store:${kept:- none})"
  t=$(now)
  MIR2LL_FLAGS=--strict RT_CACHE="$llvm_dir/runtime" LINK_OBJECTS="${c_objects[*]-}" \
    "$tree/tools/variant-b-llvm/build.sh" "$optimized" macos-arm64 O3 "${mirs[@]}" > "$work/llvm.log" 2>&1 ||
    { tail -20 "$work/llvm.log" >&2; die "LLVM O3 could not compile the program; see $work/llvm.log"; }
  cp "$optimized" "$out" && codesign -v "$out" 2> "$work/codesign.log" ||
    { cat "$work/codesign.log" >&2; die "codesign -v rejects $out"; }
  say "phase llvm O3 $(since "$t") s ($work/llvm.log)"
  say "unproved: $out was compiled by experimental LLVM O3, and no verdict covers it; built in $(since "$t_all") s"
  [ $check = 1 ] || exit 0
  check_with_rustc
  exit 0
fi

# --- the runtime's C half, once per content (P5.2 changes shim.c); under --prove, the driver's -----------
rt=$tree/compiler/backend/runtime/darwin
chash=$({ echo "$MACOSX_DEPLOYMENT_TARGET"; cat "$rt/shim.c" "$rt/shim.h" "$rt/threads.c" "$rt/threads.h" 2>/dev/null; } | shasum -a 256 | cut -c 1-12)
mac=$store/mac-$chash
[ $prove = 0 ] || mac=$(awk -F '\t' '$1 == "runtime" { print $2 }' "$proved_objects")
[ $prove = 0 ] || [ -f "$mac/threads.o" ] || die "the driver's list $proved_objects names no runtime with shim.o and threads.o"
if [ ! -f "$mac/threads.o" ]; then
  mkdir -p "$mac.tmp.$$" &&
    clang -arch arm64 -Wall -Werror -Werror=unguarded-availability-new -O2 -c "$rt/shim.c" -o "$mac.tmp.$$/shim.o" &&
    clang -arch arm64 -Wall -Werror -Werror=unguarded-availability-new -O2 -c "$rt/threads.c" -o "$mac.tmp.$$/threads.o" &&
    mkdir -p "$mac" && mv "$mac.tmp.$$/shim.o" "$mac/shim.o" && mv "$mac.tmp.$$/threads.o" "$mac/threads.o" &&
    rmdir "$mac.tmp.$$" || die "the runtime's C half did not compile"  # threads.o last: it's what a build looks for
fi

# --- 6. rattle link ---------------------------------------------------------------------------------------
t=$(now)
objs=()
if [ $prove = 0 ]; then
  while IFS= read -r o; do objs+=("$o"); done < <(for n in $(q 'print(" ".join(sorted((r["name"] for r in p["rattle"]), key=lambda n: n + ".object")))'); do out_of "$n" object; done)
  libs=(--library-crates $LIBS)
else
  # The driver's objects, in its order, linked as the driver links them (rattle-prove's link words, as an object).
  while IFS= read -r o; do objs+=("$o"); done < <(awk -F '\t' '$1 == "crate" { print $3 "/" $2 ".rto" }' "$proved_objects")
  libs=()
fi
printf '%s\n' "${objs[@]}" > "$work/link.objects"
linked=$work/$program.linked.o
rm -f "$linked"
if [ "$slot" != none ]; then
  take_lock "$slot" rattle-mac || die "can't take $slot"
  trap 'give_lock "$slot"' EXIT
  trap 'exit 130' INT TERM
fi
"$RATTLE_BIN" link ${libs[@]+"${libs[@]}"} --crate-name "$program" --output "$linked" --unproved --target aarch64-macos \
  ${axioms[@]+"${axioms[@]}"} ${link_options[@]+"${link_options[@]}"} "${objs[@]}" > "$work/link.log" 2>&1
st=$?
[ "$slot" = none ] || { give_lock "$slot"; trap - EXIT INT TERM; }
[ $st = 0 ] && [ -f "$linked" ] || { cat "$work/link.log" >&2; die "rattle link failed (exit $st)"; }
# With --self-link, the link below gives the warnings that hold for it. Step 7 does what the one about `ld` asks for.
[ "$self_link" = 1 ] || grep '^warning: ' "$work/link.log" | grep -v "Apple's \`ld\`" >&2 || true
say "phase link $(since "$t") s"

# --- 7. the executable ---------------------------------------------------------------------------------
t=$(now)
rm -f "$out"
# Foreign constructors may change the environment before main, which only this entry point passes on.
entry=
if [ ${#c_objects[@]} -gt 0 ] || [ -n "$foreign_a" ]; then
  clang -arch arm64 -Wall -Werror -Werror=unguarded-availability-new -O2 -c "$rt/entry.c" -o "$work/entry.o" || die "the entry point did not compile"
  entry=$work/entry.o
fi
large=
if [ $self_link = 0 ]; then
  large=$("$here/large-link.sh" "$linked" ${c_objects[@]+"${c_objects[@]}"} ${foreign_a:+"$foreign_a"} 2> "$work/large-link.log")
  if [ $? != 0 ]; then
    cat "$work/large-link.log" >&2
    # Our own writer has no such limit, but it leaves out what Rust needs.
    [ -z "$foreign_a" ] || die "the program needs \`ld\` for its Rust crates or \`extern \"Rust\"\` blocks: --self-link drops the unwind" \
      "tables that catching a panic needs, and links no native libraries (here: ${native_libs[*]-none})"
    [[ $("$RATTLE_BIN" --help 2>&1; "$RATTLE_BIN" link --help 2>&1) = *--executable* ]] ||
      die "this rattle has no \`link --executable\` to link it with instead; use a newer one"
    self_link=1
    say "linking with Rattle's own linker instead, as --self-link does"
  elif [ -n "$large" ]; then
    say "about 1 GiB or more to link: ld gets -no_fixup_chains, since it crashes on 1 GiB of data without it"
  fi
fi
# shim.c and threads.c are linked each only if something names one of its functions (c_halves.py): a program that
# calls no C, of its own or ours, is linked without them.
halves_need=$(python3 "$here/c_halves.py" need "$mac/shim.o" "$mac/threads.o" "$linked" ${entry:+"$entry"} \
  ${c_objects[@]+"${c_objects[@]}"} ${foreign_a:+"$foreign_a"}) || die "c_halves.py could not read the objects"
halves=()
while read -r half symbol from; do
  [ -n "$half" ] || continue
  halves+=("$mac/${half%.c}.o")
  say "C half: $half, asked for by $symbol in $from"
done <<< "$halves_need"
if [ $self_link = 0 ]; then
  ccline=(${CC:-cc} -arch arm64 ${large:+"$large"} "$linked" ${halves[@]+"${halves[@]}"} ${entry:+"$entry" -Wl,-e,_rattle_darwin_main} ${c_objects[@]+"${c_objects[@]}"}
    ${foreign_a:+"$foreign_a"} ${native_libs[@]+"${native_libs[@]}"} -o "$out")
  printf '%s\n' "${ccline[@]}" > "$work/cc.cmd"
  "${ccline[@]}" > "$work/cc.log" 2>&1 || { cat "$work/cc.log" >&2; die "cc failed"; }
  how=cc
else
  # The releases before `link --entry` also refuse the bitcode in rustc's objects.
  is_new=0
  # No pipe: `grep -q` stops at the first match, and pipefail then fails on the compiler's broken pipe.
  help=$({ "$RATTLE_BIN" link --help; "$RATTLE_BIN" --help; } 2>&1)
  case $help in *--entry*) is_new=1 ;; esac
  # P5.1's writer reads relocatable Mach-O objects only, so the staticlib's members are handed over one by one.
  natives=(${halves[@]+"${halves[@]}"} ${c_objects[@]+"${c_objects[@]}"})
  if [ -n "$foreign_a" ]; then
    rm -rf "$work/members"
    python3 "$here/crates.py" unar "$foreign_a" "$work/members" > "$work/members.txt" || die "could not read $foreign_a"
    # rustc's objects (the prebuilt std's too) carry LLVM bitcode in an `__LLVM` segment, which ld ignores. For
    # an old writer it is removed from each member; the code is not touched.
    [ $is_new = 1 ] || OBJCOPY=${OBJCOPY:-$( [ -x /opt/homebrew/opt/llvm/bin/llvm-objcopy ] && echo /opt/homebrew/opt/llvm/bin/llvm-objcopy || command -v llvm-objcopy)}
    [ $is_new = 1 ] || [ -n "$OBJCOPY" ] || die "--self-link with Rust needs llvm-objcopy (brew install llvm, or set OBJCOPY)"
    while IFS= read -r m; do
      [ $is_new = 1 ] ||
        { "$OBJCOPY" --remove-section=__LLVM,__bitcode --remove-section=__LLVM,__cmdline "$m" "$m.tmp" && mv "$m.tmp" "$m"; } ||
        die "llvm-objcopy failed on $m"
      natives+=("$m")
    done < "$work/members.txt"
  fi
  if [[ $help = *--executable* ]]; then
    nat=(); for f in "${natives[@]}"; do nat+=(--native-object "$f"); done
    if [ -n "$entry" ]; then
      if [ $is_new = 1 ]; then
        nat+=(--native-object "$entry" --entry _rattle_darwin_main)
      else
        echo "warning: this rattle has no \`link --entry\`, so main won't see what a C or Rust constructor does to the environment" >&2
      fi
    fi
    "$RATTLE_BIN" link --library-crates $LIBS --crate-name "$program" --output "$out" --unproved --target aarch64-macos \
      --executable "${nat[@]}" ${axioms[@]+"${axioms[@]}"} ${link_options[@]+"${link_options[@]}"} "${objs[@]}" \
      > "$work/self-link.log" 2>&1 || { tail -20 "$work/self-link.log" >&2; die "rattle link --executable failed"; }
    how="rattle link --executable"
  else
    [ -n "${MACHO_EXEC:-}" ] && [ -x "$MACHO_EXEC" ] ||
      die "--self-link: this rattle has no \`link --executable\` (P5.1); set MACHO_EXEC to P5.1's writer driver"
    "$MACHO_EXEC" "$out" "$linked" "${natives[@]}" > "$work/self-link.log" 2>&1 ||
      { tail -20 "$work/self-link.log" >&2; die "P5.1's writer ($MACHO_EXEC) failed"; }
    chmod +x "$out"   # the driver writes the file with the default mode
    how="P5.1 writer ($(basename "$MACHO_EXEC"))"
  fi
  grep '^warning: ' "$work/self-link.log" >&2 || true
  [ -z "$foreign_a" ] || say "self-link: ${#natives[@]} native objects; native libs not linked: ${native_libs[*]-}" \
    "(the writer binds every import to libSystem)"
fi
codesign -v "$out" 2> "$work/codesign.log" || { cat "$work/codesign.log" >&2; die "codesign -v rejects $out"; }
# What the finished file has of C, read from it, and what was linked of the program's own.
route=$(python3 "$here/c_halves.py" route "$mac/shim.o" "$mac/threads.o" "$out") || die "c_halves.py could not read $out"
[ ${#c_objects[@]} = 0 ] || route="$route own-C"
[ -z "$foreign_a" ] || route="$route Rust"
say "route: $route"
say "phase mac-link $(since "$t") s ($how); built $out in $(since "$t_all") s"
if [ $prove = 1 ]; then
  say "proved: the Rattle part of $out is the driver's objects ($work/link.objects), the rest is Rust and C (trusted)"
else
  say "store $store: $(du -sh "$store" 2>/dev/null | cut -f 1) (set RATTLE_STORE or --store to keep it on a big disk)"
fi

# --- --check-with-rustc ----------------------------------------------------------------------------------
[ $check = 1 ] || exit 0
check_with_rustc
