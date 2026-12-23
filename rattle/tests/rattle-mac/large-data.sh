#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# large-data.sh WORK: Apple's `ld` crashes on more than 1 GiB of data in the file, so the link has to warn of it first.
# With --self-link the same program links, with no warning, and runs. It takes about ten minutes and 5 GB of disk.
# RATTLE_BIN, STORE and JOBS are those of run.sh. See large-programs.md.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/large-data.XXXXXXXX")
export TMPDIR=$work # clang leaves a report here when `ld` crashes.
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")
fail() { cat "$work/log"; echo "large-data: FAIL: $1"; exit 1; }
warning="^warning: the program has 12[0-9]{8} bytes of data in its file, and Apple's \`ld\` can't link more than 1073741824 \(1 GiB\): use \`--self-link\`"

"$here/../../tools/rattle-mac/build.sh" "$here/large-data.crates" -o "$work/own" "${options[@]}" --self-link > "$work/log" 2>&1 ||
  fail "--self-link didn't link it"
! grep -q "Apple's" "$work/log" || fail '--self-link got the warning about ld'
status=0
"$work/own" || status=$?
[ "$status" = 15 ] || fail "the program exited $status"
rm -rf "$work/own" "$work/own.build"

# Whether `ld` crashes is up to its version, so only the warning is checked.
"$here/../../tools/rattle-mac/build.sh" "$here/large-data.crates" -o "$work/apple" "${options[@]}" > "$work/log" 2>&1 || true
grep -qE "$warning" "$work/log" || fail 'there was no warning before ld'
rm -rf "$work"
echo 'large-data: PASS'
