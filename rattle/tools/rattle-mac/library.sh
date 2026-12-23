#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# library.sh [--dynamic [--catch-panics]] [--prove] NAME PATH/TO/src/lib.rt NEW_OUTPUT_DIRECTORY
set -euo pipefail
dynamic= prove= catch=
while :; do
  case ${1:-} in
    --dynamic) dynamic=1 ;;
    --prove) prove=prove ;;
    --catch-panics) catch=1 ;;
    *) break ;;
  esac
  shift
done
if [[ $# != 3 || ( $catch && ! $dynamic ) ]]; then
  echo "usage: $0 [--dynamic [--catch-panics]] [--prove] NAME PATH/TO/src/lib.rt NEW_OUTPUT_DIRECTORY" >&2
  echo "       $0 [--dynamic [--catch-panics]] [--prove] --crates PATH/TO/library.crates NEW_OUTPUT_DIRECTORY" >&2
  exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
# The oldest macOS that runs what is built. clang, cc, rustc and cargo all read this. The runtime calls functions that
# came with 13.0. A program with an older one in its header would fail at its start there.
case ${MACOSX_DEPLOYMENT_TARGET:=13.0} in
  [0-9] | [0-9].* | 1[0-2] | 1[0-2].*)
    echo "library.sh: MACOSX_DEPLOYMENT_TARGET is $MACOSX_DEPLOYMENT_TARGET, but Rattle needs macOS 13.0, so that is used" >&2
    MACOSX_DEPLOYMENT_TARGET=13.0 ;;
esac
export MACOSX_DEPLOYMENT_TARGET
# The tree with library/ and the runtime. An installed compiler has its own.
RATTLE_SRC=${RATTLE_SRC:-$(cd "$here/../.." && pwd)}
export RATTLE_SRC
if [[ -e $3 || -L $3 ]]; then
  echo "library.sh: output already exists: $3" >&2
  exit 2
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
rustc=${RUSTC:-rustc}
"$rustc" --edition 2021 --crate-type rlib --crate-name rattle_build \
  "$here/../cargo/rattle-build/src/lib.rs" -o "$tmp/librattle_build.rlib"
"$rustc" --edition 2021 "$here/library/driver.rs" \
  --extern "rattle_build=$tmp/librattle_build.rlib" -o "$tmp/driver"
"$tmp/driver" "$1" "$2" "$tmp" $prove >"$tmp/build.log"
# An archive can contain duplicate strong symbols. If the linker takes
# the user's export instead of startup, the runtime is never initialized.
nm -gUj "$tmp/librattle_build_objects.a" >"$tmp/exports"
if grep -Ex '_rattle_(library_.*|build_park)' "$tmp/exports" >&2; then
  echo "library.sh: reserved runtime symbol exported by the crate" >&2
  exit 1
fi
for source in start panic; do
  clang -arch arm64 -Wall -Werror -Werror=unguarded-availability-new -O2 -c "$here/library/$source.c" -o "$tmp/$source.o"
done
# A panic goes through panic.c, which says so if the library hasn't started.
mkdir "$tmp/plain"
(cd "$tmp/plain" && ar x ../librattle_build_objects.a rattle.o)
"$tmp/driver" --panic "$tmp/plain/rattle.o" "$tmp/rattle.o"
ar rcs "$tmp/librattle_build_objects.a" "$tmp/rattle.o" "$tmp/start.o" "$tmp/panic.o"
if [[ $dynamic ]]; then
  name=$1
  # The last crate of a manifest names the library.
  if [[ $1 = --crates ]]; then name=$(awk '{ sub(/#.*/, "") } NF { n = $1 } END { print n }' "$2"); fi
  { nm -gUj "$tmp/librattle_build_objects.a" | awk '/:$/ { own = $0 ~ /rattle\.o\)?:$/; next } own && NF' |
      grep -v '^_rattle_build_'; echo _rattle_library_init; } >"$tmp/public"
  clang -arch arm64 -Wall -Werror -Werror=unguarded-availability-new -O2 -c "$here/library/pin.c" -o "$tmp/pin.o"
  objects=("$tmp/librattle_build_objects.a" "$tmp/pin.o")
  if [[ $catch ]]; then
    # Only the dylib gets this. The archive beside it stays an ordinary one.
    mkdir "$tmp/catch"
    cp "$tmp/librattle_build_objects.a" "$tmp/catch/all.a"
    (cd "$tmp/catch" && ar d all.a rattle.o && ranlib all.a)
    "$tmp/driver" --catch "$tmp/plain/rattle.o" "$tmp/catch/redirected.o"
    awk '$0 != "_rattle_library_init" {
      name = "\"_rattle_catch_call_" substr($0, 2) "\""
      printf ".globl %s\n.p2align 2\n%s:\n  adrp x16, \"%s\"@PAGE\n", name, name, $0
      printf "  add x16, x16, \"%s\"@PAGEOFF\n  b _rattle_catch_enter\n", $0
    }' "$tmp/public" >"$tmp/catch/stubs.s"
    sed 's/^_/_rattle_catch_call_/; /^_rattle_catch_call_rattle_library_init$/d' "$tmp/public" >"$tmp/catch/public"
    printf '%s\n' _rattle_catch_outcome _rattle_catch_poisoned >>"$tmp/catch/public"
    cat "$tmp/catch/public" >>"$tmp/public"
    for source in "$here/library/catch.s" "$tmp/catch/stubs.s"; do
      clang -arch arm64 -c "$source" -o "$tmp/catch/$(basename "$source" .s)-asm.o"
    done
    # Code of the proved encoder enters by way of foreign.c.
    beside=
    case "$(nm -u "$tmp/plain/rattle.o")" in *_rattle_foreign_borrow*) beside=-DRATTLE_BESIDE_C ;; esac
    clang -arch arm64 -Wall -Werror -Werror=unguarded-availability-new -O2 $beside -I"$RATTLE_SRC/compiler/backend/runtime/darwin" \
      -c "$here/library/catch.c" -o "$tmp/catch/catch.o"
    objects=("$tmp/catch/redirected.o" "$tmp/catch/all.a" "$tmp/catch/catch.o" "$tmp/catch/"*-asm.o "$tmp/pin.o")
  fi
  large=$(CC=clang "$here/large-link.sh" "$tmp/librattle_build_objects.a") || {
    echo "library.sh: a dylib needs ld, so this one can't be linked" >&2; exit 1; }
  # The code finds its own start by the header, whose symbol has another name in a dylib.
  clang -arch arm64 -dynamiclib ${large:+"$large"} -Wl,-all_load "${objects[@]}" \
    -Wl,-alias,__mh_dylib_header,__mh_execute_header -Wl,-exported_symbols_list,"$tmp/public" \
    -install_name "@rpath/lib$name.dylib" -o "$tmp/lib$name.dylib"
fi
mkdir -- "$3"
out=$(cd -- "$3" && pwd)
cp "$tmp/build.log" "$tmp/rattle_bindings.rs" "$here/library/rattle.h" "$out/"
cp "$tmp/librattle_build_objects.a" "$out/"
if [[ $dynamic ]]; then cp "$tmp/lib$name.dylib" "$out/"; fi
