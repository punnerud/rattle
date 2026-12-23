#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# link.sh WORK: what Apple's `ld` does with large objects of data, together or alone. It prints what
# happens and has no pass or fail. It needs about 10 GB of disk. See ../large-programs.md.
set -euo pipefail
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
cd "$1"
export TMPDIR=$PWD # clang leaves a report here when `ld` crashes.
cat > main.c <<'C'
int f1(void); int f2(void); int f3(void);
int main(void) { return f1() + f2() + f3() != 6; }
C
part() { # NUMBER BYTES: bytes of data, then a pointer, which needs a relocation
  cat > "p$1.s" <<S
.text
.globl _f$1
.p2align 2
_f$1: adrp x8, _v$1@PAGE
 ldr x8, [x8, _v$1@PAGEOFF]
 ldr w0, [x8]
 ret
_k$1: .long $1
.data
_room$1: .space $2, 1
.p2align 3
_v$1: .quad _k$1
.subsections_via_symbols
S
  clang -arch arm64 -c "p$1.s" -o "p$1.o"
}
try() { # NAME BYTES BYTES BYTES
  local status=0
  part 1 "$2"; part 2 "$3"; part 3 "$4"
  clang -arch arm64 main.c p1.o p2.o p3.o -o linked > log 2>&1 || status=$?
  echo "$1: the link exited $status"
  { grep -m1 -E '^ld: [^w]|unable to execute' log || true; } | cut -c1-160
  if [ "$status" = 0 ]; then ./linked 2>&1 | head -1 || true; fi
  rm -f linked p?.o
}
try 'one object, just below 1 GiB' 1073000000 1000 1000
try 'one object, just above 1 GiB' 1074000000 1000 1000
try 'three objects, just below 1 GiB' 357000000 357000000 357000000
try 'three objects, just above 1 GiB' 358000000 358000000 358000000
try 'three objects, 3 GiB' 1073741824 1073741824 1073741824
try 'three objects, 3.9 GiB' 1610612736 1610612736 966367641
try 'three objects, 4.5 GiB' 1610612736 1610612736 1610612736
try 'one object with a relocation above 2 GiB' 2415919104 1000 1000
rm -rf main.c log p?.s linker-crash-* ./*.o ./*.sh
