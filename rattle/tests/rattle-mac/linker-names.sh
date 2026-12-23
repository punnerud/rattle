#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# linker-names.sh WORK: builds a program of crates whose names start with `l` and `L`, with Apple's linker and with
# the compiler's own, and checks that it keeps each name of the Rattle object. Then it checks the rule for such names.
# RATTLE_BIN, STORE and JOBS are those of run.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/linker-names.XXXXXXXX")
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")
for linker in cc self-link; do
  own=()
  [ $linker = cc ] || own=(--self-link)
  "$here/../../tools/rattle-mac/build.sh" "$here/linker-names.crates" -o "$work/$linker" "${options[@]}" ${own[@]+"${own[@]}"}
  output=$("$work/$linker")
  [ "$output" = "2 101 2 12 315012 8" ] || { echo "$linker: the program printed $output" >&2; exit 1; }
  python3 -B "$here/linker_names.py" "$work/$linker.build/names.linked.o" "$work/$linker"
done
mkdir "$work/rule"
python3 -B "$here/linker_names.py" --rule "$work/rule"
