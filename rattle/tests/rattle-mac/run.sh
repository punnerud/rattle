#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# run.sh WORK [NAME...]: builds each example of expected.tsv with tools/rattle-mac/build.sh, runs it in a
# fresh folder, and compares its exit status and stdout. Prints one row per example and exits 1 if any
# fails. Without names, a row that needs a compiler with Quick says SKIP when the compiler has none.
# STORE, JOBS, RATTLE_BIN, RUSTC and CARGO go to build.sh; SELF_LINK=1 adds --self-link.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$here/../../tools/rattle-mac/build.sh
[ $# -ge 1 ] || { echo "usage: run.sh WORK [NAME...]" >&2; exit 2; }
work=$1; shift
mkdir -p "$work" && work=$(cd "$work" && pwd)
failed=0
export REMOVED=1  # environment-cleared and environment-replaced must not see it
while IFS=$'\t' read -r name crates status stdout options; do
  case $name in '#'* | '') continue ;; esac
  if [ $# -gt 0 ]; then case " $* " in *" $name "*) ;; *) continue ;; esac; fi
  opts=(--jobs "${JOBS:-2}"); [ -z "${STORE:-}" ] || opts+=(--store "$STORE")
  [ "$options" = - ] || opts+=($options)
  [ "${SELF_LINK:-0}" = 1 ] && opts+=(--self-link)
  start=$(date +%s)
  "$build" "$here/$crates" -o "$work/$name/$name" --work "$work/$name/build" "${opts[@]}" > "$work/$name.build.log" 2>&1
  built=$?
  secs=$(( $(date +%s) - start ))
  if [ $# = 0 ] && [ $built != 0 ] && grep -q 'needs a matching Quick compiler' "$work/$name.build.log"; then
    printf '%-30s SKIP  needs a compiler with Quick\n' "$name"; continue
  fi
  if [ $built != 0 ] && [ $built != 3 ]; then
    printf '%-30s FAIL  build exit %s (%s s), %s\n' "$name" "$built" "$secs" "$work/$name.build.log"; failed=1; continue
  fi
  mkdir -p "$work/$name/run"
  (cd "$work/$name/run" && perl -e 'alarm 60; exec @ARGV' "$work/$name/$name" > stdout 2> stderr < /dev/null); got=$?
  if [ "$stdout" = - ]; then out=same; [ -s "$work/$name/run/stdout" ] && out=differs
  else out=differs; cmp -s "$work/$name/run/stdout" "$here/$stdout" && out=same; fi
  check=; [ -f "$work/$name/build/check.tsv" ] && check="; rustc: $(cut -f 2,3 "$work/$name/build/check.tsv")"
  route=$(sed -n 's/^rattle-mac: route: //p' "$work/$name.build.log" | tail -1)
  check="; linked: ${route:-?}$check"
  must=0; case $name in plain-*) [ "${route:-?}" = plain ] || must=1 ;; esac
  verdict=PASS; [ "$must" = 0 ] && [ "$got" = "$status" ] && [ $out = same ] && [ $built = 0 ] || { verdict=FAIL; failed=1; }
  printf '%-30s %s  status %s (wanted %s), stdout %s, build %s s%s\n' "$name" "$verdict" "$got" "$status" "$out" "$secs" "$check"
done < "$here/expected.tsv"
exit $failed
