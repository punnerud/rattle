#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# Builds the shim and its C tests with clang for arm64, and runs them. The argument is a
# directory for the build and the tests' files (by default under $TMPDIR).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-${TMPDIR:-/tmp}/rattle-shim-tests}
mkdir -p "$out"

# Every name and number in the runtime's table of system calls, for the coverage test.
sed -nE 's/^ *\("([a-z0-9_]+)", ([0-9]+), [0-9]+\),.*/{"\1", \2},/p' \
  "$here/../../src/calls.rt" > "$out/calls.inc"
test -s "$out/calls.inc"

echo "# compiling Darwin shim"
flags=(-arch arm64 -Wall -Werror -O2 -g)
echo "# the libSystem functions that the proofs call by name"
clang "${flags[@]}" "$here/test_named.c" -o "$out/test_named"
"$out/test_named" "$out" </dev/null
echo "# checking placeholder conversion with a synthetic Darwin reply"
clang "${flags[@]}" "$here/test_peek.c" -o "$out/test_peek"
"$out/test_peek" </dev/null
clang "${flags[@]}" -c "$here/../shim.c" -o "$out/shim.o"
echo "# linking Darwin shim tests"
clang "${flags[@]}" -I"$out" "$here/test_shim.c" "$out/shim.o" -o "$out/test_shim"
echo "# running Darwin shim tests"
# The descriptor-peek check needs an open fd 0 with deterministic flags.
"$out/test_shim" "$out" </dev/null
