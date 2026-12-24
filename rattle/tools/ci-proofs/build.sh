#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# build.sh SEED OUT: builds this checkout's `rattle`, AnTT and AnTT's checker for x86-64 Linux, and puts them in OUT.
#
# It is bootstrap.sh up to stage 2, with its own functions. SEED is an older `rattle` for Linux. It compiles stage 1
# from this checkout, and stage 1 compiles stage 2, which is the whole compiler with the prover. Stages 3 to 5 only make
# it faster. Without a seed AnTT would have to compile stage 1, which took 4 hours on a Mac.
#
# With KEEP=FOLDER it also packs AnTT and the image there, each under a key of all its input (tools.py). With TAKE=yes it first looks for
# those in an earlier run, and builds only what isn't there. ci-proofs.yml sets both. Without them all is built here.
#
# With RATTLE_TARGET=aarch64-macos, stage 2 writes ARM64 code for macOS, but it runs on Linux too. Its sources are then
# the same as those of the compiler that build-native.sh makes.
set -euo pipefail
[ $# = 2 ] || { echo "usage: $0 SEED OUT" >&2; exit 2; }
seed=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2")
[ "$(uname -sm)" = "Linux x86_64" ] || { echo "error: this is for x86-64 Linux" >&2; exit 2; }
cd "$(dirname "$0")/../.."
[ ! -e build ] || { echo "error: rattle/build is there already, and nothing of an earlier build may be used" >&2; exit 2; }
source bootstrap/steps.sh

# steps.sh's `compile`, but with at most as many object steps at once as there are processors. Upstream's starts them
# all, which is meant for a machine with more memory.
compile() {
  local crate job jobs=() layouts
  for crate in $(crates "$3"); do
    [ ${#jobs[@]} -lt "$(processors)" ] || { wait "${jobs[0]}"; jobs=("${jobs[@]:1}"); }
    source_step "$1" "$2" "$crate" "${4:-object}" &
    jobs+=($!)
    layouts=$2/$(name "$crate")
    source_step "$1" "$2" "$crate" interface --codegen-output "$layouts.rtc"
    require_plain_files "$layouts.rtc"
    mv --no-target-directory "$layouts.rtc" "$layouts.codegen-interface"
  done
  for job in "${jobs[@]}"; do wait "$job"; done
}

say() { echo "$(date -u +%T) $*"; }
tools() { python3 -B tools/ci-proofs/tools.py "$@"; }

# take PART FOLDER [INPUT..]: gets the part from an earlier run with the same input, and notes its key.
take() {
  [ "${KEEP:-}" ] || return 1
  local run
  key=$(tools key "$1" "${@:3}") && [ "$key" ] || { echo "::warning::$1 has no key, so it is built and not kept"; key=; return 1; }
  [ "${TAKE:-}" = yes ] && run=$(tools fetch "$1-$key" "$2") || { rm -rf "$2"; mkdir -p "$2"; return 1; }
  say "$1 reused from run $run, same input: $key"
}

# keep PART FOLDER: packs it for later runs. It isn't kept again if it was taken. If it can't be packed, this build is as good without.
keep() {
  [ "${KEEP:-}" ] && [ "$key" ] || return 0
  if mkdir -p "$KEEP" && tools keep "$1-$key" "$2" "$KEEP/$1.tar.zst"; then echo "$1=$1-$key" >> "$GITHUB_OUTPUT"
  else echo "::warning::$1 couldn't be packed, so no later run can take it"; fi
}

mkdir -p build/stage1 build/stage2 build/cargo/release build/cargo-core/release
say "AnTT"
if take antt build/kept-antt; then
  install build/kept-antt/antt build/cargo/release/antt
  install build/kept-antt/antt-core build/cargo-core/release/antt-core
  # The image's build is offline, and the crates came with AnTT's.
  env -C ../antt cargo fetch --locked
else
  build_antt --config profile.release.lto=false --config profile.release.codegen-units=16
  say "antt-core, as arm64/README.md builds it"
  # One of its crates is in C, and has the time of the build in it.
  env -u RUSTC_WRAPPER -u RUSTFLAGS -u CARGO_TARGET_DIR -C ../antt SOURCE_DATE_EPOCH=0 \
    cargo build --release --package antt-core --target-dir "$PWD/build/cargo-core"
  mkdir -p build/kept-antt
  install build/cargo/release/antt build/cargo-core/release/antt-core build/kept-antt
  keep antt build/kept-antt
fi
generate_sources
say "stage 1, by the seed"
target=${RATTLE_TARGET:-x86_64-linux}
export RATTLE_TARGET=x86_64-linux  # stage 1 has to write stage 2, which runs here
compile "$seed" build/stage1 compiler/cli/bootstrap
link "$seed" build/stage1 bootstrap
say "stage 2, by stage 1, for $target"
export RATTLE_TARGET=$target
compile_with_prover build/stage1/bootstrap build/stage2
say "the image: AnTT as a part of the compiler"
if take image build/kept-image build/stage2/{antt.shims,rattle.imports}; then
  mkdir -p "$(dirname "$image")"
  install build/kept-image/image "$image"
else
  build_image
  mkdir -p build/kept-image
  install "$image" build/kept-image/image
  keep image build/kept-image
fi
link build/stage1/bootstrap build/stage2 rattle --image $image
install build/stage2/rattle build/cargo/release/antt build/cargo-core/release/antt-core "$out"
mkdir -p "$out/generated"
cp -R build/compiler "$out/generated/"
"$out/rattle" --help > /dev/null
say "done"
(cd "$out" && sha256sum rattle antt antt-core)
