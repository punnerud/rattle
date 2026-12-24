# SPDX-License-Identifier: Apache-2.0
"""ci-steps.py ID...: says how each of a job's tests ended, in the job's summary, and fails unless all of them passed.

The tests go on after a fault in another, and one that needs something that failed is skipped. GitHub shows that only as a grey
mark, so this names it. STEPS has GitHub's `toJSON(steps)`, where a step stands by its id. One that isn't there has no result."""
import json, os, sys

WORDS = {"success": "passed", "failure": "FAILED", "skipped": "SKIPPED, so not tested", "cancelled": "CANCELLED, so not tested"}


def table(steps, names):
    # `outcome` is the step's own end. `conclusion` would say success for a failure that the workflow lets pass.
    ends = {n: WORDS.get(steps.get(n, {}).get("outcome"), "NO RESULT, so not tested") for n in names}
    passed = sum(end == "passed" for end in ends.values())
    return passed == len(ends) > 0, "\n".join([f"### {passed} of {len(ends)} tests passed", "", "| Test | End |", "| --- | --- |", *(f"| {n} | {end} |" for n, end in ends.items()), ""])


if __name__ == "__main__":
    good, said = table(json.loads(os.environ["STEPS"]), sys.argv[1:])
    print(said)
    if to := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(to, "a") as f: f.write(said + "\n")
    sys.exit(0 if good else 1)
