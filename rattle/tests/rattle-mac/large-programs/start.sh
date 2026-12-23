#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# start.sh WORK [TRIES]: how often macOS starts C programs with one large zeroed array, at `ld`'s load address and at
# higher ones (move.py). It prints numbers and has no pass or fail. See ../large-programs.md.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [TRIES]" >&2; exit 2; }
mkdir -p "$1"
cd "$1"
tries=${2:-40}
cat > room.c <<'C'
static char room[SIZE];
int main(void) { volatile char *last = room + SIZE - 1; *last = 2; return *last - 2; }
C
count() { # PROGRAM
  local started=0 i
  for ((i = 0; i < tries; i++)); do
    if "./$1" 2> /dev/null; then started=$((started + 1)); fi
  done
  echo "$started of $tries"
}
for size in 1950000000 2000000000 2040000000 2060000000 2080000000 2100000000 2130000000 2200000000; do
  clang -arch arm64 -O1 -DSIZE="${size}ul" room.c -o room
  echo "$size bytes at 4 GiB: $(count room)"
done
for base in 0x400000000 0x1000000000; do
  for size in 1000 3221225472 4187593113 6442450944; do
    clang -arch arm64 -O1 -DSIZE="${size}ul" room.c -o room
    python3 -I "$here/move.py" room moved "$base"
    chmod +x moved
    codesign -f -s - moved 2> /dev/null
    echo "$size bytes at $base: $(count moved)"
  done
done 2> /dev/null
rm -f room moved room.c
