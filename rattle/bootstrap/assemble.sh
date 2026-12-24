#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# assemble.sh OUTPUT: compiles the MIR in this folder's module Whole, a `Source`, to an executable.
#
# The program has the statics that it reaches, or those whose ids are in the file `statics`, in order.
# The backend is the one that the folder's antt-project.json mounts as RattleMini. The theorem is only about
# bootstrap/backend, so its premises are checked only when BACKEND is unset or `backend`, and not with
# SKIP_BACKEND_PROOF=1.

set -euo pipefail
if [ "$(uname -s)" = Darwin ]; then source "$(dirname "$0")/mac-env.sh"; fi
if ((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] < 404)); then
  [ -z "${STAGE0_BASH:-}" ] || { echo "error: assemble.sh needs Bash 4.4 or later" >&2; exit 2; }
  STAGE0_BASH=1 exec bash "$0" "$@"
fi
shopt -s inherit_errexit

here=$(dirname "$(realpath "$0")") output=$(realpath "$1")
export imports=$here/imports
source "$here/modules.sh"
rm -f "$output"

# Hints for the backend, which checks them. Each round surveys the items that the last one found.
survey() {
  echo "$2" | evaluate "$1" 'List String' "${@:3}"
  tr ';' '\n' < "$1" | grep -oE '(needs|code|stub|missing|constant|data|zeros|local) [^"]*[^" ]' > "$1.lines" || [ $? = 1 ]
}
survey_batch() { survey "Survey$1" "survey Whole [ $(paste -sd, "$1") ]" Whole; }
export -f survey survey_batch

rm -f _* Survey* Entries* Piece* Count src/{StepSurvey,StepPiece,Entries}*
sed -Ei '/Survey|Piece|Entries|Compiled/d' src/Lib.antt
survey SurveyRuntime "survey_runtime"
survey SurveyMain "first_need Whole" Whole
[ ! -e statics ] || sed 's/^/needs static_item /' statics > SurveyStatics.lines
: > seen
# Limits for a survey that would never end. A generic function that calls itself with a larger type
# (polymorphic recursion, as in tests/config/tables.rt) needs a new item in every round; Rattle builds
# those at run time from its type tables, but stage0 compiles each one, so it would survey for ever. Stage 1
# (tools/arm64-port/P2.4) takes 43 rounds and 90617 items, and none of its items' types nests more than 12
# deep. A type's depth is that of its Concrete term (instance_of, array_of, simd_of, maybe_uninit_of,
# witness_of; a pointer is a scalar, so this is the depth of what is laid out), and the default limit is the
# compiler's type depth (MAX_TYPE_DEPTH, 128), past which Rattle aborts the program at run time
# (compiler/backend/abi/tables/tests/too_deep). compiler/backend/abi/tables/tests/deep nests 82 deep.
rounds_limit=${SURVEY_ROUNDS:-500} items_limit=${SURVEY_ITEMS:-1000000} depth_limit=${SURVEY_DEPTH:-${MAX_TYPE_DEPTH:-128}}
too_far() {
  echo "error: the survey stops: $1; the program needs more and more items, as polymorphic recursion does," \
    "which stage0 can't compile (it has no runtime type tables). $2 raises the limit." >&2
  exit 1
}
for ((round = 1000; ; round++)); do
  sed -n 's/^needs //p' Survey*.lines | sort -u | comm -23 - seen > new
  [ -s new ] || break
  count=$(wc -l < new) total=$(($(wc -l < seen) + $(wc -l < new)))
  echo "survey: $count items" >&2
  ((round - 1000 < rounds_limit)) || too_far "it has had $rounds_limit rounds and would need another, for $count items" SURVEY_ROUNDS
  ((total <= items_limit)) || too_far "it would have $total items, more than $items_limit" SURVEY_ITEMS
  deepest=$(perl -ne '$d = $m = 0; @s = ();
    while (/(\((C\.(?:instance_of|array_of|simd_of|maybe_uninit_of|witness_of)\b)?)|\)/g) {
      if (defined $1) { push @s, defined $2; $d++ if defined $2; $m = $d if $d > $m } elsif (pop @s) { $d-- }
    }
    ($max, $item) = ($m, $_) if $m > ($max // -1);
    END { print "$max $item" if defined $max }' new)
  ((${deepest%% *} <= depth_limit)) ||
    too_far "an item's type nests ${deepest%% *} deep, more than $depth_limit: $(echo "${deepest#* }" | cut -c 1-300)" SURVEY_DEPTH
  sort -o seen seen new
  lines=$(((count + JOBS - 1) / JOBS))
  split --lines=$((lines < 40 ? 40 : lines > ${BATCH:=300} ? BATCH : lines)) new "_${round}_"
  printf '%s\n' "_${round}_"* | each survey_batch
done

# Each line has an item's kind, hash, size, alignment and count of pointers, and then the item.
cat Survey*.lines | grep -v '^needs' | sort -u | sort -s -k2,2n > items
if grep '^missing' items | cut -d' ' -f6- | sed 's/^/error: the program needs, and has no MIR or layout for, /' | grep . >&2; then exit 1; fi
if cut -d' ' -f2 items | uniq -d | sed 's/^/error: two items have the hash /' | grep . >&2; then exit 1; fi
grep '^stub' items | cut -d' ' -f6- > stubs || :
echo "$(wc -l < stubs) functions aren't compiled, and overflow if they are called; $PWD/stubs lists them" >&2

# The page of the layout, as the backend's Linker/Directory.antt has it: 16 KiB on arm64 macOS, where the
# header page and every section start on a multiple of it.
[ "${BACKEND:-backend}" = backend-a64 ] && page=16384 || page=4096

# Writes a module of entries for each batch, and the term for the hints.
awk -v batch="$BATCH" -v bytes="${BATCH_BYTES:-300000}" -v page="$page" '
  function pages(size) { return (int(size / page) + 1) * page }
  function entries(low, high,   middle) {
    if (low > high) return "no_entries"
    middle = int((low + high) / 2)
    return "(entry " entries(low, middle - 1) " " key[middle] " (at (" item[middle] ") " offset[middle] ") " entries(middle + 1, high) ")"
  }
  function batches(low, high,   middle) {
    if (low == high) return term[low]
    middle = int((low + high + 1) / 2)
    return "(split " batches(low, middle - 1) " " first_key[middle] " " start[middle] " " batches(middle, high) ")"
  }
  function lay(section, cursor,   low, n, i, w, count) {
    low = made + 1
    for (i = 1; i <= lines[section] || made < low; ) {
      start[++made] = cursor; count = 0
      for (n = 0; n < batch && cursor - start[made] < bytes && i <= lines[section]; i++) {
        split(line[section, i], w, " ")
        key[++n] = w[2]; offset[n] = int((cursor + w[4] - 1) / w[4]) * w[4]
        item[n] = substr(line[section, i], length(w[1] w[2] w[3] w[4] w[5]) + 6)
        cursor += slot(w[3], w[4]); count += 24 * w[5]
      }
      first_key[made] = key[1]
      print entries(1, n) > ("Entries" made); close("Entries" made)
      term[made] = "(batch (record { start = " start[made] "; end = " cursor "; pointers = " count "; entries = λ _. Entries" made " }))"
    }
    return batches(low, made)
  }
  function slot(size, align,   room) { room = int((size + align + 14) / 16) * 16; return room < 16 ? 16 : room }
  { section = $1 == "stub" ? "code" : $1; line[section, ++lines[section]] = $0; size[section] += slot($3, $4); pointers += 24 * $5 }
  END {
    rodata = page + pages(pointers); text = rodata + pages(size["constant"]); data = text + pages(size["code"])
    bss = data + pages(size["data"]); locals = bss + pages(size["zeros"]) + page
    printf "record { sizes = record { pointers = %d; rodata = %d; text = %d; variables = %d; bss = %d; locals = %d };",
      pointers, size["constant"], size["code"], size["data"], size["zeros"], size["local"]
    printf " rodata = %s; text = %s;", lay("constant", rodata), lay("code", text)
    printf " variables = %s; bss = %s; locals = %s }\n", lay("data", data), lay("zeros", bss), lay("local", locals)
  }' items > Layout
for entries in Entries*; do define "$entries" Entries < "$entries"; done
define Layout Hints Entries* < Layout
# The ids go in a search tree, which has to be given them out of order.
[ -e statics ] && listed=$(cat statics) || listed=$(sed -n '/ static_item 2001$/d; s/.* static_item //p' items |
  awk '{ print NR * 7919 % 10007, $1 }' | sort -n | cut -d' ' -f2)
list $listed | define Statics 'List ℕ'

if [ "${BACKEND:-backend}" = backend ] && [ "${SKIP_BACKEND_PROOF:-}" != 1 ]; then
  # The theorem's other premise.
  printf '%s\n' 'from Build.Whole use value as Whole' 'from RattleLanguage.Target use x86_64' 'from std.Path use refl, ◌≡◌' \
    'pub value : Whole.declarations.target ≡ x86_64' 'value = refl' > src/Target.antt
  grep -qx 'pub mod Target' src/Lib.antt || echo 'pub mod Target' >> src/Lib.antt
  "$ANTT" check --step-limit 400000000000 --memory-limit 256GiB src/Target.antt > target.log 2>&1 || { cat target.log >&2; exit 1; }

  # The theorem, for the modules that the pieces are computed from, in the same cache.
  cp "$here/Compiled.antt" src
  echo 'pub mod Compiled' >> src/Lib.antt
  "$ANTT" check --step-limit 400000000000 --memory-limit 256GiB src/Compiled.antt > proof.log 2>&1 || { cat proof.log >&2; exit 1; }
else
  rm -f src/Compiled.antt
  echo "note: no theorem covers this program" >&2
fi

# The executable. The backend's theorem is about these pieces, in order, if each has a value.
piece() {
  echo "piece Whole Statics Layout $1" | evaluate "Piece$1" 'Option (List ℕ)' Whole Statics Layout
  [ "$(grep -c '' "Piece$1")" = 1 ] && grep -qxE 'some (\[\]|\(([0-9]+ ∷ )+\[\]\))' "Piece$1" ||
    { echo "error: piece $1 has no value" >&2; return 1; }
}
export -f piece
echo "piece_count Layout" | evaluate Count ℕ Layout
[ "$(grep -c '' Count)" = 1 ]
grep -qxE "[0-9]+" Count
echo "code: $(cat Count) pieces" >&2
seq 0 $(($(cat Count) - 1)) | each piece
for ((index = 0; index < $(cat Count); index++)); do
  { grep -oE '[0-9]+' "Piece$index" || [ $? = 1 ]; } | xargs -r printf '%016X\n'
done | sed -E 's/(..)(..)(..)(..)(..)(..)(..)(..)/\8\7\6\5\4\3\2\1/' | basenc --base16 --decode > executable
if [ "${BACKEND:-backend}" = backend-a64 ]; then
  # Not an executable by itself: the image [0, bss) with its layout record. link.sh splits it into
  # link/text.bin and link/data.bin and has ld wrap them, with the entry stub and the shim, into a Mach-O.
  # With IMAGE_ONLY=1, OUTPUT is the image, for link.sh to link on a Mac.
  if [ "${IMAGE_ONLY:-}" = 1 ]; then mv executable "$output"
  else "$BASH" "$here/backend-a64/container/link.sh" executable "$output"; fi
else
  chmod +x executable
  mv executable "$output"
fi
