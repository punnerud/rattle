#!/bin/bash
# build.sh OUT TARGET OPT CRATE.mir...: lowers the program's MIR (the last file is the program's crate)
# to LLVM IR with mir2ll.py, and compiles and links it with the runtime in rt/.
#   TARGET: macos-arm64 (native, linked here), linux-x86_64 or windows-x86_64 (objects only: link there)
#   OPT:    O0, O1, O2 or O3, given to clang
# Writes OUT.ll, OUT.sys.c, OUT.report.json, OUT.o, and OUT (the executable, macOS only).
# MIR2LL_FLAGS adds flags to mir2ll.py (such as --proved). Pass --verdict
# and the program's verified MIR in place of the per-crate MIR files.
# LINK_OBJECTS adds objects to the macOS link, such as compiled C (paths without spaces).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$1 target=$2 opt=$3; shift 3
if [ -z "${LLVM:-}" ]; then
  if [ -x /opt/homebrew/opt/llvm/bin/clang ]; then LLVM=/opt/homebrew/opt/llvm/bin
  else LLVM=$(dirname "$(command -v clang)"); fi
fi
case $target in
  macos-arm64) triple=arm64-apple-macosx13.0.0 sys=sys_darwin.c cpu=apple-m1 ;;
  linux-x86_64) triple=x86_64-unknown-linux-gnu sys=sys_linux_x86_64.c cpu=x86-64 ;;
  linux-arm64) triple=aarch64-unknown-linux-gnu sys=none cpu=generic ;;
  windows-x86_64) triple=x86_64-pc-windows-msvc sys=sys_windows.c cpu=x86-64 ;;
  windows-arm64) triple=aarch64-pc-windows-msvc sys=sys_windows.c cpu=generic ;;
  *) echo "build.sh: unknown target $target" >&2; exit 2 ;;
esac
python3 "$here/mir2ll.py" --target "$triple" --cpu "$cpu" -o "$out.ll" --sys-c "$out.sys.c" --report "$out.report.json" ${MIR2LL_FLAGS:-} "$@"
cflags=(-target "$triple" -"$opt" -fno-strict-aliasing)
# AArch64: MIR's atomics assume one-instruction (LSE) atomics, not LL/SC loops (logic/semantics README).
case $triple in aarch64-*linux*) cflags+=(-march=armv8.1-a -mno-outline-atomics) ;; esac
"$LLVM/clang" "${cflags[@]}" -c "$out.ll" -o "$out.o" -Wno-override-module
if [ "$target" = macos-arm64 ]; then
  # The runtime's objects don't depend on the program: made once per change of their sources, in
  # RT_CACHE (default the work folder's cache/rt-macos-arm64), keyed by the sources' hash.
  rt=$here/rt
  shim=$here/../../compiler/backend/runtime/darwin/shim.c
  key=$(cat "$rt/rt.c" "$rt/$sys" "$shim" | shasum -a 256 | cut -c1-16)
  cache=${RT_CACHE:-$(dirname "$out")/cache/rt-macos-arm64}/$key
  if [ ! -f "$cache/shim.o" ]; then
    tmp=$cache.tmp.$$; mkdir -p "$tmp"
    clang -arch arm64 -mmacosx-version-min=13.0 -O2 -c "$rt/rt.c" -o "$tmp/rt.o"
    clang -arch arm64 -mmacosx-version-min=13.0 -O2 -c "$rt/$sys" -o "$tmp/sys.o"
    clang -arch arm64 -mmacosx-version-min=13.0 -O2 -w -c "$shim" -o "$tmp/shim.o"
    mkdir -p "$(dirname "$cache")"; mv "$tmp" "$cache" 2>/dev/null || rm -rf "$tmp"
  fi
  clang -arch arm64 -mmacosx-version-min=13.0 -O2 -c "$out.sys.c" -o "$out.wrap.o"
  large=$(CC=clang "$here/../rattle-mac/large-link.sh" "$out.o" ${LINK_OBJECTS:-})
  clang -arch arm64 -mmacosx-version-min=13.0 ${large:+"$large"} "$out.o" "$cache/rt.o" "$cache/sys.o" "$out.wrap.o" "$cache/shim.o" \
    ${LINK_OBJECTS:-} -o "$out"
fi
