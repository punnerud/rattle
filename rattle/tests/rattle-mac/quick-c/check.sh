#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for mode in baseline quick; do
  args=()
  if [ "$mode" = quick ]; then args+=(--quick); fi
  /opt/homebrew/bin/bash ../../../tools/rattle-mac/build.sh app.crates -o "$work/$mode" "${args[@]}"
  "$work/$mode" > "$work/$mode.txt"
done
cmp "$work/baseline.txt" "$work/quick.txt"
grep -Fx 'C call passed' "$work/quick.txt"
# C's numbers in d8 to d15 across calls into Rattle, from a comparison with many floats.
/opt/homebrew/bin/bash ../../../tools/rattle-mac/build.sh ../float-callbacks.crates -o "$work/floats" --quick
"$work/floats"
# 3 is the count of arguments. 1 or 2 means that a C constructor's environment didn't reach main.
for name in cleared replaced; do
  /opt/homebrew/bin/bash ../../../tools/rattle-mac/build.sh "../environment-$name.crates" -o "$work/$name" --quick
  status=0; REMOVED=1 "$work/$name" || status=$?
  [ "$status" = 3 ]
done
