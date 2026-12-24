# SPDX-License-Identifier: Apache-2.0
"""Tests ci-steps.py, and that each workflow that uses it names all of its tests."""
import importlib.util, pathlib, re, unittest

here = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ci_steps", here / "ci-steps.py")
ci_steps = importlib.util.module_from_spec(spec); spec.loader.exec_module(ci_steps)


class Steps(unittest.TestCase):
    def test_only_a_pass_is_a_pass(self):
        self.assertTrue(ci_steps.table({"a": {"outcome": "success"}}, ["a"])[0])
        for end, word in (("failure", "FAILED"), ("skipped", "SKIPPED"), ("cancelled", "CANCELLED"), ("another", "NO RESULT")):
            good, said = ci_steps.table({"a": {"outcome": "success"}, "b": {"outcome": end, "conclusion": "success"}}, ["a", "b"])
            self.assertFalse(good); self.assertIn("1 of 2 tests passed", said); self.assertRegex(said, rf"\| b \| {word}")
        self.assertIn("| b | NO RESULT", ci_steps.table({}, ["b"])[1])
        self.assertFalse(ci_steps.table({}, [])[0])

    def test_the_workflows_name_all_of_their_tests(self):
        """A test is a step that goes on after a fault. The last of them is the one that calls ci-steps.py."""
        for name, jobs in (("arm64-quick", 1), ("arm64-macos", 2), ("arm64-darwin", 1)):
            text = (here.parents[2] / f".github/workflows/{name}.yml").read_text()
            found = 0
            for job in re.split(r"(?m)^  (?=[\w-]+:\n)", text.split("\njobs:\n")[1]):
                if "release/ci-steps.py" not in job: continue
                found += 1
                steps = [re.sub(r"(?m)^ *#.*\n", "", s) for s in re.split(r"(?m)^      - ", job)[1:]]
                self.assertIn("ci-steps.py", steps[-1], name)
                self.assertIn("if: ${{ !cancelled() }}\n", steps[-1], name)
                on = [s for s in steps[:-1] if "if: ${{ !cancelled()" in s]
                ids = [i[1] if (i := re.search(r"(?m)^\s*id: ([\w-]+)$", s)) else "no id: " + s.splitlines()[0] for s in on]
                self.assertEqual(ids, steps[-1].split("ci-steps.py")[1].replace("\\\n", " ").split(), name)
                known = set(re.findall(r"(?m)^\s*id: ([\w-]+)$", job))
                self.assertLessEqual(set(re.findall(r"steps\.([\w-]+)\.", job)), known, name)
            self.assertEqual(found, jobs)


if __name__ == "__main__": unittest.main()
