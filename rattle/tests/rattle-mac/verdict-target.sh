#!/bin/bash
# SPDX-License-Identifier: Apache-2.0

# A verdict for aarch64-macos writes a program with `--baseline` or `-O3`, and has to be told which. Otherwise it
# must say so before it reads any proof, and must not leave an x86-64 Linux program. RATTLE_BIN is the compiler.
set -euo pipefail
rattle=${RATTLE_BIN:?}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# says MESSAGE OPTION... The theorem and the logic's hashes don't exist, so a step that gets that far names one.
says() {
  local status=0
  "$rattle" verdict --crate-name app --output "$work/app" --logic-hashes "$work/missing" "${@:2}" "$work/app.theorem" \
    2> "$work/errors" || status=$?
  if [ "$status" != 1 ] || ! grep -qF -- "$1" "$work/errors" || [ -e "$work/app" ]; then
    echo "exit $status, should say: $1 (${*:2})"
    cat "$work/errors"
    exit 1
  fi
}

refusal='`verdict` writes a program with `--baseline --executable`'
says "$refusal" --target aarch64-macos
says "$refusal" --target aarch64-macos --baseline
says "$refusal" --target aarch64-macos --executable --fuel 0
says '`--executable` takes no `--image`' --target aarch64-macos --baseline --executable --image "$work/image"
says 'only `link` and `verdict` for aarch64-macos take' --target aarch64-macos --mir --executable
says "$refusal" --sliced --target aarch64-macos --no-fallback
says "$refusal"  # The host is the default.
says 'rattle build --unproved' --target aarch64-macos
# A compiler without native -O3 says so. One with it takes `-O3` where it takes `--baseline`.
no_o3='native -O3 is unavailable'
said=$("$rattle" build -O3 --target aarch64-macos "$work/none.rt" --output "$work/none" 2>&1) || true
if [[ $said = *"$no_o3"* ]]; then
  says "$no_o3" --target aarch64-macos -O3
else
  says "$refusal" --target aarch64-macos -O3
  says "$work/" --target aarch64-macos -O3 --executable --native-object "$work/shim.o"
fi
# These go on to their inputs.
says "$work/" --target aarch64-macos --baseline --executable --native-object "$work/shim.o"
says "$work/" --target aarch64-macos --mir
says "$work/" --target aarch64-macos --mir -O3 --whole-program
# The native compiler has no x86-64 assembler, which it says by itself.
says "can't write code for \`x86_64-linux\`" --target x86_64-linux
echo 'verdict-target: PASS'
