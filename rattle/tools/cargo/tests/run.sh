#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# run.sh WORK [TEST...]: rattle-build's tests, each in a copy under WORK (nothing is written beside the
# sources). TESTs: a b c d e f (default: all).
#
#   a  the example (examples/cli-parser) builds with .prove(true), runs, and passes `cargo test`
#   b  a wrong contract in the example's parser makes `cargo build` fail with the prover's message
#   c  a Rattle panic called from Rust aborts visibly (tests/boundary: SIGILL and a message on stderr)
#   d  8 Rust threads call Rattle at once (the example's parse test and the boundary test)
#   e  the rebuild is incremental: a Rust-only edit runs no Rattle step and no proof
#   f  two packages with Rattle crates in one program (tests/packages), called from 8 threads, also nested in each other
#
# Environment: as rattle-build's (RATTLE_BIN, RATTLE_SRC, RATTLE_STORE, RATTLE_PROVE_CACHE, ...), and
# CARGO (default: rustup's stable cargo), RUSTC (default Homebrew's rustc), JOBS (cargo -j, default 2).
set -uo pipefail
[ $# -ge 1 ] || { sed -n '5,18p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
cargo_dir=$(cd "$here/.." && pwd)
work=$1; shift
tests=${*:-a b c d e f}
mkdir -p "$work" && work=$(cd "$work" && pwd)
CARGO=${CARGO:-$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin/cargo}
export RUSTC=${RUSTC:-/opt/homebrew/bin/rustc} RUSTC_WRAPPER= CARGO_BUILD_RUSTC_WRAPPER=
jobs=${JOBS:-2}
failed=0
say() { echo "run.sh: $*"; }
pass() { say "PASS $*"; }
fail() { say "FAIL $*"; failed=$((failed + 1)); }

# copy NAME SOURCE: a copy of a project under WORK, with rattle-build's path made absolute.
copy() {
  rm -rf "$work/$1" && mkdir -p "$work/$1" && cp -R "$2" "$work/$1/project" &&
    sed -i '' "s#path = \"../../rattle-build\"#path = \"$cargo_dir/rattle-build\"#" "$work/$1/project/Cargo.toml"
}
build() { # DIR COMMAND [ARGS...]: cargo COMMAND in DIR's project, target DIR/target
  local dir=$1 command=$2; shift 2
  (cd "$dir/project" && nice -n 10 "$CARGO" "$command" --offline -j "$jobs" --target-dir "$dir/target" "$@")
}

for t in $tests; do
  case $t in
    a | d)
      [ -d "$work/a/target" ] && [ "$t" = d ] || {
        copy a "$cargo_dir/examples/cli-parser"
        start=$(date +%s)
        build "$work/a" build > "$work/a/build.log" 2>&1 && say "a: cargo build $(( $(date +%s) - start )) s" ||
          { fail "a: cargo build ($work/a/build.log)"; tail -30 "$work/a/build.log"; continue; }
      }
      if [ "$t" = a ]; then
        out=$("$work/a/target/debug/cli-parser" 3,10,250)
        [ "$out" = $'numbers: [3, 10, 250]\ncount: 3\nsum: 263' ] && pass "a: cli-parser 3,10,250" || fail "a: output $out"
        build "$work/a" test > "$work/a/test.log" 2>&1 && pass "a: cargo test ($(grep -c '^test .* ok$' "$work/a/test.log") tests)" ||
          { fail "a: cargo test ($work/a/test.log)"; grep -E '^test |panicked' "$work/a/test.log"; }
        grep -q 'pub fn parse_numbers(text: &\[u8\], out: &mut \[u32\]) -> Parsed' "$work"/a/target/debug/build/cli-parser-*/out/rattle_bindings.rs &&
          pass "a: the proved export's wrapper is a safe fn" || fail "a: the wrapper isn't safe"
      else
        build "$work/a" test --test parse eight_threads_at_once > "$work/a/threads.log" 2>&1 &&
          grep -q 'test eight_threads_at_once ... ok' "$work/a/threads.log" && pass "d: 8 threads on the proved parser" ||
          fail "d: the parser's threads ($work/a/threads.log)"
        [ -d "$work/c/target" ] || { copy c "$cargo_dir/tests/boundary"; build "$work/c" build > "$work/c/build.log" 2>&1; }
        build "$work/c" test --test boundary eight_threads_at_once > "$work/c/threads.log" 2>&1 &&
          grep -q 'test eight_threads_at_once ... ok' "$work/c/threads.log" && pass "d: 8 threads on kit's heap and handles" ||
          fail "d: kit's threads ($work/c/threads.log)"
      fi
      ;;
    b)
      # b1: a false clause (TOO_MANY and EMPTY are 3 and 4); b2: a body that reads one byte past the end.
      for case in b1 b2; do
        copy $case "$cargo_dir/examples/cli-parser"
        lib=$work/$case/project/rattle/parser/src/lib.rt
        if [ $case = b1 ]; then
          sed -i '' 's/ensures known { result.status ≤ 4 }/ensures known { result.status ≤ 2 }/' "$lib"
          grep -q 'result.status ≤ 2' "$lib" || { fail "$case: the edit didn't apply"; continue; }
        else
          sed -i '' 's/    while i < text.len() {/    while i <= text.len() {/' "$lib"
          grep -q 'while i <= text.len()' "$lib" || { fail "$case: the edit didn't apply"; continue; }
        fi
        build "$work/$case" build > "$work/$case/build.log" 2>&1
        st=$?
        if [ $st != 0 ] && grep -q 'a proof failed, so the build stops' "$work/$case/build.log" &&
           grep -q '^  error: `parse_numbers` has goals' "$work/$case/build.log"; then
          pass "$case: cargo build exits $st with the prover's message"
          grep -E '^  error|^      goal' "$work/$case/build.log" | head -6
        else
          fail "$case: cargo build exit $st ($work/$case/build.log)"; tail -30 "$work/$case/build.log"
        fi
      done
      ;;
    c)
      [ -d "$work/c/target" ] || copy c "$cargo_dir/tests/boundary"
      build "$work/c" test --test boundary -- --nocapture > "$work/c/test.log" 2>&1 &&
        pass "c: tests/boundary ($(grep -c '^test .* ok$' "$work/c/test.log") tests)" || fail "c: tests/boundary ($work/c/test.log)"
      grep -E '^status|^test a_' "$work/c/test.log"
      ;;
    e)
      copy e "$cargo_dir/examples/cli-parser"
      build "$work/e" build > "$work/e/build-1.log" 2>&1 || { fail "e: first build"; continue; }
      log=$(ls "$work"/e/target/debug/build/cli-parser-*/out/rattle/rattle-build.log)
      runs() { grep -c ' run ' "$log"; }
      n1=$(runs)
      # 1. Rust only.
      sed -i '' 's|/// Print only the sum$|/// Print only the sum (edited)|' "$work/e/project/src/main.rs"
      start=$(date +%s)
      build "$work/e" build -v > "$work/e/build-2.log" 2>&1 || { fail "e: build after a Rust edit"; continue; }
      t2=$(( $(date +%s) - start ))
      n2=$(runs)
      if [ "$n1" = "$n2" ] && ! grep -q 'build-script-build`' "$work/e/build-2.log" &&
         grep -q 'Dirty cli-parser .*src/main.rs' "$work/e/build-2.log"; then
        pass "e: a Rust edit rebuilt in $t2 s with no build script run (rattle-build.log still $n2 commands)"
      else
        fail "e: a Rust edit: $n1 -> $n2 commands ($work/e/build-2.log)"
      fi
      # 2. No edit at all.
      build "$work/e" build -v > "$work/e/build-3.log" 2>&1
      grep -q 'Fresh cli-parser' "$work/e/build-3.log" && [ "$(runs)" = "$n2" ] && pass "e: no edit: Fresh" || fail "e: no edit"
      # 3. A Rattle edit (a comment): the build script runs; the library stays proved and built.
      echo '// edited' >> "$work/e/project/rattle/parser/src/lib.rt"
      start=$(date +%s)
      build "$work/e" build > "$work/e/build-4.log" 2>&1 || { fail "e: build after a Rattle edit"; continue; }
      t4=$(( $(date +%s) - start ))
      if [ "$(runs)" -gt "$n2" ] && tail -n +"$n2" "$log" | grep -q 'core: proved already'; then
        pass "e: a Rattle edit reran the build script in $t4 s: $(tail -n +"$n2" "$log" | grep -E 'proved already|selfbuild: ok' | sed 's/^.*\] *//' | tr '\n' ';')"
      else
        fail "e: a Rattle edit ($log)"
      fi
      ;;
    f)
      rm -rf "$work/f" && mkdir -p "$work/f" && cp -R "$cargo_dir/tests/packages" "$work/f/packages"
      sed -i '' "s#path = \"../../../rattle-build\"#path = \"$cargo_dir/rattle-build\"#" "$work"/f/packages/{one,other}/Cargo.toml
      (cd "$work/f/packages/app" && nice -n 10 "$CARGO" build --offline -j "$jobs" --target-dir "$work/f/target") > "$work/f/build.log" 2>&1 ||
        { fail "f: cargo build ($work/f/build.log)"; continue; }
      # cargo only warns of a duplicate symbol, and the program then waits for ever.
      ! grep -q 'duplicate symbol' "$work/f/build.log" || fail "f: duplicate symbols ($work/f/build.log)"
      out=$(perl -e 'alarm 20; exec @ARGV' "$work/f/target/debug/app" 2>&1)
      [ "$out" = $'[101, 103, 105, 107, 109, 111, 113, 115]\n[500, 502, 500, 504] 500' ] && pass "f: two packages in one program" || fail "f: output '$out'"
      ;;
    *) echo "error: no test $t" >&2; exit 2 ;;
  esac
done
say "$failed failed"
[ $failed = 0 ]
