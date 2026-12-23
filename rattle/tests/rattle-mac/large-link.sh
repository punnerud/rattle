#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# large-link.sh WORK: what build.sh, library.sh and rattle-build do if `ld` refuses -no_fixup_chains, or ignores it. A
# stand-in `cc` and `clang` do that, and small programs count as large ones. RATTLE_BIN, STORE and JOBS are those of run.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(cd "$(mktemp -d "$1/large-link.XXXXXXXX")" && pwd)
mac=$here/../../tools/rattle-mac
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || { options+=(--store "$STORE"); export RATTLE_STORE=$STORE; }
fail() { cat "$work/log"; echo "large-link: FAIL: $1"; exit 1; }

mkdir "$work/refuses" "$work/ignores"
for tool in cc clang; do
  cat > "$work/refuses/$tool" <<S
#!/bin/bash
case " \$* " in *no_fixup_chains*) echo 'ld: unknown options: -no_fixup_chains' >&2; exit 1 ;; esac
exec /usr/bin/$tool "\$@"
S
  cat > "$work/ignores/$tool" <<S
#!/bin/bash
words=(); for w in "\$@"; do [ "\$w" = -Wl,-no_fixup_chains ] || words+=("\$w"); done
exec /usr/bin/$tool "\${words[@]}"
S
done
chmod +x "$work"/*/c*

for source in main foreign; do
  sed 's/^const HALF: usize = .*/const HALF: usize = 1000;/' "$here/large-data/$source.rt" > "$work/$source.rt"
done
sed '/catches/d; /^#\[rust_path/,/^}/d; /return 60/,/}/d' "$work/foreign.rt" > "$work/c.rt"
echo "large_data main.rt std" > "$work/main.crates"
printf 'numbers c:%s\nlarge_data c.rt std numbers\n' "$here/large-data/data.c" > "$work/c.crates"
printf 'numbers c:%s\nhelpers rust:%s edition=2024\nlarge_data foreign.rt std numbers helpers\n' \
  "$here/large-data/data.c" "$here/large-data/helpers.rs" > "$work/foreign.crates"

# build PROGRAM TOOLS BYTES: builds it with those stand-ins (none: the real ones), as if ld's limit were BYTES.
build() { PATH=$work/$2:$PATH RATTLE_LD_BYTES=$3 "$mac/build.sh" "$work/$1.crates" -o "$work/$1" "${options[@]}" > "$work/log" 2>&1; }
runs() {
  local status=0
  codesign -v --strict "$work/$1" || fail "$2: its signature is wrong"
  "$work/$1" 2> "$work/errors" || status=$?
  [ "$status" = 42 ] || fail "$2: it exited with $status"
  echo "large-link: $2: ok"
}
says() { grep -qF "$1" "$work/log" || fail "it didn't say: $1"; }
own="linking with Rattle's own linker instead"

build main refuses 1000000000 || fail 'a small program needs no option'
! grep -q 'fixup' "$work/log" || fail 'a small program asked for the option'
runs main 'small'
build foreign none 1000 || fail 'with the option, C and Rust were not built'
says 'ld gets -no_fixup_chains'
otool -l "$work/foreign" > "$work/log"
says LC_DYLD_INFO_ONLY
runs foreign 'with the option, C and Rust'
for tools in refuses ignores; do
  for program in main c; do
    build $program $tools 1000 || fail "$program: it was not built when ld $tools the option"
    says "$own"
    runs $program "$program, when ld $tools the option"
  done
  ! build foreign $tools 1000 || fail "Rust was linked when ld $tools the option"
  says 'the program needs `ld` for its Rust crates'
  [ ! -e "$work/foreign" ] || fail 'a refused build left a program'
  echo "large-link: Rust, when ld $tools the option: refused"
done

mkdir -p "$work/library/src"
sed 's/^const LENGTH: usize = .*/const LENGTH: usize = 1000;/' "$here/large-data/library.rt" > "$work/library/src/lib.rt"
library() {
  PATH=$work/$1:$PATH RATTLE_LD_BYTES=1000 "$mac/library.sh" --dynamic kit "$work/library/src/lib.rt" "$work/$1.library" > "$work/log" 2>&1
}
library none || fail 'with the option, the dylib was not built'
otool -l "$work/none.library/libkit.dylib" > "$work/log"
says LC_DYLD_INFO_ONLY
clang -arch arm64 "$here/large-data/library.c" "$work/none.library/libkit.dylib" -Wl,-rpath,"$work/none.library" -o "$work/user"
runs user 'with the option, a dylib'
! library refuses || fail 'a dylib was linked without the option'
says "which it doesn't take"
echo 'large-link: a dylib, when ld refuses the option: refused'
rm -rf "$work"
echo 'large-link: PASS'
