#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# large-link.sh FILE...: prints the option that `ld` needs to link these files, or nothing if it needs none.
# `ld`'s chained fixups count the pages of a segment in 16 bits, and it crashes on more than 1,073,725,440 bytes of
# data. Its older format has no such limit, but its manual doesn't mention the option for it. So a small program is
# linked first, and if `ld` refuses the option or ignores it, this exits with 3.
# CC is the command that links (default cc). RATTLE_LD_BYTES replaces the limit in tests.
set -euo pipefail
# The files' sizes are at least their data's, and this leaves 73 MB for what isn't counted.
bytes=$(/usr/bin/stat -L -f %z "$@" | awk '{ n += $1 } END { printf "%.0f", n }')
[ "$bytes" -gt "${RATTLE_LD_BYTES:-1000000000}" ] || exit 0
option=-Wl,-no_fixup_chains
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo 'static int x; int *volatile p = &x; int main(void) { return *p; }' > "$tmp/a.c"
if ${CC:-cc} -arch arm64 -mmacosx-version-min=13.0 $option "$tmp/a.c" -o "$tmp/a" > "$tmp/log" 2>&1; then
  otool -l "$tmp/a" > "$tmp/commands"
  if grep -q LC_DYLD_INFO_ONLY "$tmp/commands"; then echo "$option"; exit 0; fi
  echo "\`ld\` ignored the option -no_fixup_chains" > "$tmp/log"
fi
echo "there are $bytes bytes to link, and this \`ld\` can't link 1 GiB of data without -no_fixup_chains, which it doesn't take:" >&2
tail -3 "$tmp/log" >&2
exit 3
