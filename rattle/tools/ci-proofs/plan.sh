#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# plan.sh [PARTS]: everything that the first job of ci-proofs checks before a proof runs. The workflow runs this very script, so it is also
# what to run on a commit before a run is started on it. It needs no compiler and no AnTT. All checks run, also after one that fails.
set -uo pipefail
cd "$(dirname "$0")/../../.." || exit
parts=${1:-all}
own=rattle/tools/ci-proofs
failed=()
check() {
  local what=$1; shift
  echo "== $what: $*"
  "$@" || { echo "FAILED: $what"; failed+=("$what"); }
}
if [ -n "$(git status --porcelain)" ]; then echo "FAILED: the tree has changes that no commit has, so this would say nothing about one"; exit 1; fi
echo "commit $(git rev-parse HEAD), parts $parts"
check "every reference to a result, a text or a name holds" python3 -B $own/preflight.py
if [ "${PUT_TOGETHER:-no}" = yes ]; then check "the pinned checker is still the one to check this commit with" python3 -B $own/pin.py guard; fi
check "every step that has to have a result" python3 -B $own/ci_proofs.py expected "$parts"
check "the list of crates that depend on the target is right" python3 -B rattle/compiler/backend/arm64/targets.py
check "the jobs together run what prove.py runs" python3 -B $own/test_ci_proofs.py
test=rattle/compiler/backend/arm64/quick/test_prove.py
if [ -e $test ]; then check "what quick/prove.py says that it will run fits together" python3 -B $test; fi
# Two of the original's own checks that concern ARM64 too. The job `x86-original` runs them as well, but that is no part of `all`.
if find --version 2>/dev/null | grep -q GNU; then
  check "the trusted definitions stay apart from the lemmas" python3 -B $own/trusted.py
  check "no spec names a lemma module, on ARM64" python3 -B $own/lemmas.py arm64
fi
if [ ${#failed[@]} -gt 0 ]; then printf 'FAILED: %s\n' "${failed[@]}"; exit 1; fi
[ "$(uname)" = Linux ] || echo "This isn't Linux, so tests that need it may have been skipped above, and they still have to pass there."
echo "all of the plan's checks passed on $(git rev-parse HEAD) with the parts $parts"
