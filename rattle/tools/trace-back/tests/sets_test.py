# SPDX-License-Identifier: Apache-2.0
"""Compares sets.py, which works in memory, with merge_check.py itself on git's trees, for each pair of some edits.

Run `RATTLE_MERGE_CHECK=.../tools/arm64-port/graph python3 tests/sets_test.py`. It needs no compiler.
"""
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import build  # noqa: E402
import sets  # noqa: E402

LIB, MAIN, CHANGE = "prices/src/lib.rt", "shop/src/main.rs", "shop/src/change.rs"
# What one session may do, as replacements: (file, old, new)
EDITS = {
    "money's text": [(MAIN, '"{}.{:02}"', '"{},{:02}"')],
    "money's text, in another way": [(MAIN, '"{}.{:02}"', '"{} {:02}"')],
    "money's text, and a comment": [(MAIN, '"{}.{:02}"', '"{},{:02}" /* a comma */')],
    "only a comment": [(MAIN, "struct Shop;", "// The program.\nstruct Shop;")],
    "money's signature": [(MAIN, "fn money(amount: u64)", "fn money(amount: u64, _sign: bool)"), (MAIN, "&money(amount)", "&money(amount, true)"),
                          (MAIN, "money(line.price * line.count)", "money(line.price * line.count, true)")],
    "the title": [(MAIN, '"Order")', '"Your order")')],
    "a new user of member_price": [(MAIN, "else { sum(order) }", "else { prices::member_price(sum(order)) }")],
    "member_price's body": [(LIB, "price / 10", "price / 5")],
    "member_price's contract": [(LIB, "ensures { result ≤ price }", "ensures { result ≤ price + 1 }")],
    "a new function": [(MAIN, "struct Shop;", "fn shipping(order: &Order) -> u64 {\n    sum(order) / 100\n}\n\nstruct Shop;")],
    "a new function of that name": [(MAIN, "fn customer(", "fn shipping(_order: &Order) -> u64 {\n    0\n}\n\nfn customer(")],
    "a new field": [(MAIN, "    is_member: bool,\n", "    is_member: bool,\n    gift: bool,\n"),
                    (MAIN, "lines, is_member, paid_at: None", "lines, is_member, gift: false, paid_at: None")],
    "another new field": [(MAIN, "    is_member: bool,\n", "    is_member: bool,\n    note: u64,\n"),
                          (MAIN, "lines, is_member, paid_at: None", "lines, is_member, note: 0, paid_at: None")],
    "sum": [(MAIN, "        sum += line.price * line.count;", "        sum += line.price * (line.count - line.count / 5);")],
    "customer is gone": [(MAIN, 'fn customer(order: &Order) -> Element {\n    ui::input("name", &order.name.0, "rename")\n}\n\n', ""),
                         (MAIN, "customer(order)]", 'ui::input("name", &order.name.0, "rename")]')],
    "the pair": [(CHANGE, "    old\n}", "    let new = old;\n    new\n}")],
    "nothing": [],
}


def git(repo, *words, **more):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t", "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t"} | more
    return subprocess.run(["git", "--git-dir", repo, *map(str, words)], env=environment, capture_output=True, text=True, check=True).stdout.strip()


def result(r, plain):
    """What matters of a comparison. Without git, a file that both changed is always put together by items, so notes differ."""
    rows = lambda many, *keys: sorted(json.dumps([row[k] for k in keys]) for row in many)
    return {"collisions": rows(r.collisions + r.disputed, "item"), "again": rows(r.again, "item", "of", "promise", "level", "who", "reason"),
            "whole": sorted(r.whole), "text": plain(r.tree) if not r.collisions and not r.disputed else None}


class Same(unittest.TestCase):
    maxDiff = 4000

    def test_against_merge_check(self):
        mc = sets.merge_check
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            build.copy_project(HERE.parent / "shop/shop.crates", work / "base")
            edits = sets.Edits()
            edits.start_from(work / "base")
            memory, trees = edits.memory, {}
            repo = str(work / "repo")
            git(repo, "init", "-q", "--bare")

            def committed(tree, name):
                """The same tree in git."""
                at = work / name
                for path, (_, oid) in memory.files(tree).items():
                    (at / path).parent.mkdir(parents=True, exist_ok=True)
                    (at / path).write_text(memory.text(oid))
                more = {"GIT_INDEX_FILE": str(work / f"{name}.index"), "GIT_WORK_TREE": str(at)}
                git(repo, "add", "-A", "-f", ".", **more)
                return git(repo, "write-tree", **more)

            real = mc.Git(repo, str(work / "objects"))
            base = committed(edits.base, "tree-base")
            for i, (name, changes) in enumerate(EDITS.items()):
                edits.begin(name)
                texts = {}
                for file, old, new in changes:
                    text = texts.get(file) or (work / "base" / file).read_text()
                    self.assertEqual(text.count(old), 1, (name, old))
                    texts[file] = text.replace(old, new)
                for file, text in texts.items():
                    self.assertIsNone(edits.edit(name, file, text))
                trees[name] = committed(edits.copies[name], f"tree-{i}")
            here, there, seen = 0, 0, {"collisions": 0, "again": 0, "free": 0}
            for a, b in itertools.permutations(EDITS, 2):
                began = time.perf_counter()
                x = mc.merge(memory, edits.base, edits.copies[a], a, edits.copies[b], b)
                middle = time.perf_counter()
                y = mc.merge(real, base, trees[a], a, trees[b], b)
                there += time.perf_counter() - middle
                here += middle - began
                x = result(x, lambda t: {p: memory.text(o) for p, (_, o) in memory.files(t).items()})
                y = result(y, lambda t: {p: real.text(o) for p, (_, o) in real.files(t).items()})
                # Two ways to put new items at one place can differ in their order, and in the comments that they keep.
                for r in (x, y):
                    r["text"] = r["text"] and {p: sorted(" ".join(i.tokens) for i in sets.regions.split_items(p, t)) if p.endswith(mc.SPLIT) else t
                                               for p, t in r["text"].items()}
                self.assertEqual(x, y, (a, b))
                seen["collisions" if x["collisions"] else "again" if x["again"] else "free"] += 1
            count = len(EDITS) * (len(EDITS) - 1)
            print(f"\n{count} pairs, the same answers: {seen}. In memory {here / count * 1000:.1f} ms each, with git {there / count * 1000:.0f} ms")
            self.assertTrue(all(seen.values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
