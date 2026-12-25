#!/opt/homebrew/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# Kept as a record: no workflow runs this, and build-native.sh refuses the option. The compiler has had -O3 for
# ARM64 since 5d8158263, so these scripts no longer mean anything.
#
# stage-check.sh [COMMIT]: applies the scripts of `build-native.sh --m6-native-arm64` to an archive of COMMIT
# (default HEAD) and builds nothing. They patch the compiler's sources by their text and stop where it has
# changed. No workflow builds that compiler, so this is what finds it.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(git -C "$here" rev-parse --show-toplevel)
work=$(mktemp -d "${TMPDIR:-/tmp}/stage-check.XXXXXX")
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
mkdir "$work/tree"
git -C "$repo" archive --format=tar "${1:-HEAD}" rattle/compiler rattle/library rattle/bootstrap rattle/bazel rattle/tools |
  tar -x -C "$work/tree"
root=$work/tree/rattle
port=$root/tools/arm64-port
"$port/M4.2/gen-crates.sh" "$root" > "$work/tree.crates"
for script in M5-quick/baseline.py M6-mir/enable.py M6-native/enable.py; do
  python3 "$port/$script" "$work"
done
# The staged tree's crate graph can still be read, with the crates that the scripts add.
"$port/M4.2/gen-crates.sh" "$root" > "$work/staged.crates"
grep -q '^o3_load ' "$work/staged.crates"
echo "stage-check: every patch applies; $(wc -l < "$work/staged.crates" | tr -d ' ') crates"
