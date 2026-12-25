#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# beside-c.sh PROGRAM: runs what run.sh built from beside-c.crates while another thread sends it signals, whose
# handler calls Rattle. Upstream allows no such call (compiler/backend/abi/ffi/README.md, "Calls from foreign
# code"). This checks that it breaks nothing in _call_c, _call_c_in_registers and _enter, and says how many of their instructions a
# signal came before. Then it aims a signal at each of them in turn. A coroutine whose stack lies within ours is
# ruled out there too, and has to panic. The rounds with signals end after 90 s at the latest (cases.c), so exit 142,
# the alarm after 300 s, means that the program hangs. Not for a compiler with the older encoder: it has no _call_c.
set -euo pipefail
program=$1
watch=$(nm -n "$program" | python3 -I -c '
import sys
rows = [(int(l.split()[0], 16), l.split()[-1]) for l in sys.stdin if len(l.split()) == 3]
for (start, name), (end, _) in zip(rows, rows[1:]):
    if name.lstrip("_") in ("call_c", "call_c_in_registers", "enter"):
        print(f"{start:x}-{end:x}", end=" ")')
[[ $watch == *-*-* ]] || { echo "beside-c: no _call_c and _enter in $program" >&2; exit 2; }
within=0
(ulimit -c 0; WITHIN=1 exec "$program") > /dev/null 2>&1 || within=$?
[ $within = 132 ] || { echo "beside-c: a call left suspended within C's stack gave $within, not a panic" >&2; exit 1; }
report() {
  python3 -I -c '
import collections, sys
lines = [l.split() for l in sys.stdin]
print("beside-c passed:", *lines[0])
ranges = collections.defaultdict(list)
for which, at, count in lines[1:]:
    ranges[which].append((int(at), int(count)))
for which, all in ranges.items():
    missed = [at for at, count in all if not count]
    print(f"range {which}: {len(all) - len(missed)} of {len(all)} instructions had a signal; none at {missed}")'
}
# A passing run on GitHub had 138844 signals, and another 170243, in 3000000 rounds that took about 250 s. In 90 s the
# slower one has about 50000. A tenth of that is the floor: below it, it is not that the machine is slow, but that signals
# mostly don't arrive, and the run says little about calls with signals beside them.
floor=5000
for aim in "" 1; do
  output=$(WATCH=$watch ${aim:+env AIM=1} perl -e 'alarm 300; exec @ARGV or die $!' "$program") || { echo "beside-c: exit $?" >&2; exit 1; }
  if [ -z "$aim" ]; then
    read -r _ signals _ rounds _ <<< "${output%%$'\n'*}"
    [ "$signals" -ge $floor ] ||
      { echo "beside-c: too few signals: $signals in $rounds rounds, fewer than $floor" >&2; exit 1; }
  fi
  echo "${aim:+aimed }$output" | report
done
