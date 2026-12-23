#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# mac-library.sh SEED WORK OUT: proves the standard library for aarch64-macos on x86-64 Linux, for a Mac to go on from.
#
# OUT/cache is a cache for rattle-prove, and OUT/key names the compiler's sources and AnTT's. A Mac uses the cache with
#   RATTLE_PROVE_CACHE=OUT/cache RATTLE_PROVE_KEY_RATTLE="$(cat OUT/key)" RATTLE_PROVE_KEY_CACHE=/cache
#   RATTLE_PROVE_KEY_SOURCE=/source RATTLE_PROVE_LIBRARY_CACHED=1
# if its own compiler has the same sources (`mac-library.sh key COMPILER_SOURCE` prints the key that it should have).
#
# The compiler is built here from the checked-out commit, with the changes that build-native.sh makes to the sources of
# a baseline compiler. Every step has --target aarch64-macos, so it checks what a Mac would.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$here" rev-parse --show-toplevel)
key() { echo "compiler_source $1 antt $(git -C "$repo" rev-parse HEAD:antt)"; }
if [ "${1:-}" = key ] && [ $# = 2 ]; then key "$2"; exit; fi
[ $# = 3 ] || { echo "usage: $0 SEED WORK OUT | key COMPILER_SOURCE" >&2; exit 2; }
seed=$(realpath "$1"); mkdir -p "$2/tree" "$3"; work=$(realpath "$2") out=$(realpath "$3")

git -C "$repo" archive HEAD | tar -x -C "$work/tree"
tree=$work/tree/rattle port=$work/tree/rattle/tools/arm64-port
python3 "$port/M5-quick/baseline.py" "$work"
bash "$port/M4.2/gen-crates.sh" "$tree" > "$work/crates"
# The three crates that the build computes aren't there yet.
while read -r name root rest; do [ ! -f "${root:-}" ] || echo "$name $root $rest"; done < "$work/crates" > "$work/sources.crates"
python3 "$port/M4.2/add-a64-targets.py" "$tree" "$work/sources.crates" "$work/targets.txt"
RATTLE_TARGET=aarch64-macos "$tree/tools/ci-proofs/build.sh" "$seed" "$work/tools"
source_hash=$(grep -o '"[0-9a-f]\{16\}"' "$tree/build/compiler/cli/source-hash/src/lib.rt" | tr -d '"' | head -1)
key "$source_hash" | tee "$out/key"

# With the program of tests/rattle-mac/darwin, and every crate of the library, also those that it doesn't use.
# std goes first: the order of the crates is in rattle-prove's keys, and the Mac's programs name only std.
library=std,$(python3 -B "$repo/rattle/compiler/backend/arm64/targets.py" --library | tr , '\n' | grep -vx std | paste -sd , -)
export RATTLE_PROVE_KEY_RATTLE RATTLE_PROVE_KEY_CACHE=/cache RATTLE_PROVE_KEY_SOURCE=/source
RATTLE_PROVE_KEY_RATTLE=$(cat "$out/key")
/usr/bin/time -v "$repo/rattle/tools/prove/rattle-prove" --rattle "$work/tools/rattle" --source "$repo/rattle" \
  --cache "$out/cache" --work "$work/parity" --target aarch64-macos --threads "${THREADS:-4}" --prove-only --verbose \
  "parity=$repo/rattle/tests/rattle-mac/darwin/main.rt,$library"
du -sh "$out"/cache/*/*
