# SPDX-License-Identifier: Apache-2.0
"""The shared trial version, with several developers and no call of `build`.

Run `RATTLE_BIN=... python3 tests/trial_test.py`. It uses the same example and host as test.py.
"""
import concurrent.futures
import json
import pathlib
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import unittest.mock

import test as loop
from test import LIBRARY, MAIN

VIEW = '"Order")'
RIGHT, WRONG = "result ≤ price", "result < price"  # not for a price of 0, but the program runs all the same


class Trial(unittest.TestCase):
    options = ()

    @classmethod
    def setUpClass(cls):
        loop.Loop.options = cls.options
        loop.Loop.setUpClass()
        cls.host = loop.Loop.host

    @classmethod
    def tearDownClass(cls):
        loop.Loop.tearDownClass()

    def session(self, name):
        import os
        import tool
        os.environ["TRACE_BACK_NAME"] = name
        attached = tool.Tool(self.host.folder)
        attached.attach()
        del os.environ["TRACE_BACK_NAME"]

        def end():
            try:
                attached.ask("end")
            except loop.build.Refused as why:  # a host that was started again only knows those with a copy
                self.assertIn("no such session", str(why))
        self.addCleanup(end)
        return lambda command, **given: loop.Loop.outcome(tool, attached, command, given)

    def until(self, ask, holds, seconds=300):
        """Asks `trial` until something holds, and gives the answer and the seconds."""
        began = time.monotonic()
        while True:
            got = ask("trial", wait=10)
            if holds(got):
                return got, time.monotonic() - began
            self.assertLess(time.monotonic() - began, seconds, got)
            time.sleep(0.05)

    def beside(self, unit="ada"):
        page = self.host.page("/page", {"unit": unit})
        return page["shadow"] and page["shadow"]["view"] and loop.shadow.flat(page["shadow"]["view"])

    def setUp(self):
        self.ann, self.ben = self.session("ann"), self.session("ben")

    def tearDown(self):
        self.doCleanups()
        self.assertTrue(self.gone())

    def gone(self):
        end = time.monotonic() + 30
        while self.host.page("/page", {})["shadow"] and time.monotonic() < end:
            time.sleep(0.05)
        return self.host.page("/page", {})["shadow"] is None

    def test_1_two_edits_of_one_file(self):
        """Both are in it, it follows the live input, and nothing that it does goes outside."""
        self.ann("edit", file=MAIN, old_text=VIEW, new_text='"Your order")')
        got, seconds = self.until(self.ann, lambda g: g["your_edits"] == "in it")
        print(f"\n{seconds:.1f} s from an edit until it's in the trial, {got['seconds']}")
        self.assertEqual(self.beside()["title"]["text"], "Your order")
        self.ben("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{},{:02}"')
        got, seconds = self.until(self.ben, lambda g: g["your_edits"] == "in it")
        print(f"{seconds:.1f} s for the next, {got['seconds']}")
        self.assertEqual(sorted(got["has_edits_of"]), ["ann", "ben"])
        said = ""
        while "ben's edits are in the trial version" not in said:  # it may come after another notice
            got = self.ann("watch", wait=20)
            self.assertIn("notices", got, said)
            said += str(got)
        before = self.host.view("ada")
        self.assertEqual(self.host.event("ada", "add-0"), {})
        after = self.until_view(lambda v: v["line-0-item"]["text"].split()[0] == str(int(before["line-0-item"].split()[0]) + 1))
        self.assertEqual(after["title"]["text"], "Your order")
        self.assertIn(",", after["total-amount"]["text"])
        self.assertIn(".", self.host.view("ada")["total-amount"])
        done = len(self.host.done_outside())
        self.assertEqual(self.host.event("eve", "pay"), {})
        time.sleep(1)
        self.assertEqual(len(self.host.done_outside()), done + 1)

    def until_view(self, holds, unit="ada"):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            view = self.beside(unit)
            if view and holds(view):
                return view
            time.sleep(0.05)
        self.fail(view)

    def test_2_same_function_and_errors(self):
        """The first stays in it. An error is only its author's."""
        self.ann("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{},{:02}"')
        self.until(self.ann, lambda g: g["your_edits"] == "in it")
        self.ben("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{} {:02}"')
        got = self.ben("trial", wait=30)
        self.assertEqual((got["your_edits"], got["has_edits_of"]), ("on their way", ["ann"]))
        self.assertIn("they collide with its other edits in shop/src/main.rs: fn money", str(self.ben("watch", wait=5)) + str(got))
        # He takes it back, and then writes something that doesn't compile.
        self.ben("edit", file=MAIN, old_text='"{} {:02}"', new_text='"{}.{:02}"')
        self.ann("watch", wait=1)
        self.ben("edit", file=MAIN, old_text=VIEW, new_text="7u64)")
        got, _ = self.until(self.ben, lambda g: g["your_edits"] == "not in it")
        self.assertIn("main.rs", got["why"])
        self.assertIn("ann", got["has_edits_of"])
        self.assertNotIn("compile", str(self.ann("status").get("notices")))
        self.ben("edit", file=MAIN, old_text="7u64)", new_text='"Mended")')
        self.until(self.ben, lambda g: g["your_edits"] == "in it")
        self.assertEqual(self.beside()["title"]["text"], "Mended")

    def test_3_fit_only_alone(self):
        """Each compiles alone, and not together: the trial goes on without the last one, and both are told."""
        self.ann("edit", file=LIBRARY, old_text="pub fn member_price(price: u64)", new_text="pub fn member_price(price: u64, _more: u64)")
        self.ann("edit", file=MAIN, old_text="prices::member_price(sum(order))", new_text="prices::member_price(sum(order), 0)")
        self.until(self.ann, lambda g: g["your_edits"] != "on their way", 120)
        self.ben("edit", file=MAIN, old_text="struct Shop;", new_text="fn half(price: u64) -> u64 {\n    prices::member_price(price) / 2\n}\n\nstruct Shop;")
        self.ben("edit", file=MAIN, old_text=VIEW, new_text='if half(8) > 0 { "Half" } else { "Order" })')
        got, _ = self.until(self.ben, lambda g: g["your_edits"] == "not in it")
        self.assertIn("your edits compile alone, but not with those of ann", got["why"])
        self.assertEqual(got["has_edits_of"], ["ann"])
        self.assertIn("ben's newest edits compile alone, but not with the trial", str(self.ann("watch", wait=5)))

    def test_4_proof_and_activation(self):
        """It can't take over before it's proved. A failed proof takes its author's edits out, and the data stays."""
        self.ann("edit", file=MAIN, old_text=VIEW, new_text='"Your order")')
        self.until(self.ann, lambda g: g["your_edits"] == "in it")
        self.ben("edit", file=LIBRARY, old_text="price / 10", new_text="price / 9")
        got, _ = self.until(self.ben, lambda g: g["your_edits"] != "on their way")
        self.ben("edit", file=LIBRARY, replacements=[["price / 9", "price / 10"], [RIGHT, WRONG]])
        got, _ = self.until(self.ben, lambda g: g["your_edits"] == "in it")
        self.assertFalse(got["is_proved"])
        self.assertIn("not proved yet", self.ben("swap", trial=True, wait=0)["error"])
        clicked = self.host.view("ada")["line-1-item"]
        self.assertEqual(self.host.event("ada", "add-1"), {})
        got, seconds = self.until(self.ben, lambda g: g["your_edits"] == "not in it", 900)
        print(f"\n{seconds:.0f} s until a failed proof took an edit out")
        self.assertIn("aren't proved", got["why"])
        self.assertEqual(got["has_edits_of"], ["ann"])
        self.assertIn(WRONG, self.ben("diff")["diff"])
        self.assertIn("ben's own copy still has them", str(self.ann("watch", wait=5)))
        view = self.until_view(lambda v: v["title"]["text"] == "Your order")
        self.assertNotEqual(view["line-1-item"]["text"], clicked)
        self.assertEqual(view["line-1-item"]["text"], self.host.view("ada")["line-1-item"])
        # While he mends it, it can stay in, marked.
        self.ben("trial", mend=True)
        got, _ = self.until(self.ben, lambda g: g["your_edits"] == "in it" and "proof_failed" in g, 900)
        self.assertIn("not proved", self.ann("swap", trial=True, wait=0)["error"])
        self.ben("edit", file=LIBRARY, old_text=WRONG, new_text=RIGHT)
        got, seconds = self.until(self.ann, lambda g: g["is_proved"], 900)
        self.assertEqual(got["has_edits_of"], ["ann"])
        # The user activates exactly that version. The trial then has nothing left to try.
        asked = self.ann("swap", trial=True, wait=0)
        question = self.host.page("/page", {})["question"]
        self.assertEqual((question["version"], question["facts"]["proved"]), (got["version"], ["prices"]))
        self.assertNotIn("error", self.host.answer())
        self.assertEqual(self.host.view("ada")["title"], "Your order")
        self.assertTrue(self.gone())
        # An edit is tried while that swap is open. Undo takes back the version, and Ann's edits are still hers.
        self.ben("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{},{:02}"')
        self.until(self.ben, lambda g: g["your_edits"] == "in it")
        self.assertNotIn("error", self.host.page("/finish", {"action": "undo"}))
        got, _ = self.until(self.ann, lambda g: g["your_edits"] == "in it" and len(g["has_edits_of"]) == 2)
        self.assertEqual(self.host.view("ada")["title"], "Order")
        self.assertEqual(self.beside()["title"]["text"], "Your order")

    def test_4_unwanted_proof(self):
        """A proof that nobody needs any more is ended, and leaves no lock for the next one to wait for."""
        cache = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        script = 'until mkdir $0/.lock 2> /dev/null; do sleep 0.1; done; trap \'rmdir "$0/.lock" 2> /dev/null\' EXIT INT TERM; sleep $1 || exit 1; echo done'
        began = time.monotonic()
        with self.assertRaises(loop.build.Unwanted):
            loop.build.run(["bash", "-c", script, cache, "60"], cache, is_wanted=lambda: time.monotonic() < began + 1)
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(loop.build.run(["bash", "-c", script, cache, "0"], cache, 10), (0, "done\n"))

    def test_4_build_beside_the_trial(self):
        """The trial makes the same version while `build` works on it. It's proved all the same, and can take over."""
        build, folder = loop.build, self.host.folder
        with tempfile.TemporaryDirectory(dir=folder) as work:
            source = pathlib.Path(work) / "source"
            shutil.copytree(folder / "versions" / self.host.tool("status")["version"] / "source", source)
            path = source / MAIN
            path.write_text(path.read_text().replace(VIEW, '"Made twice")'))
            builder, other = build.Builder(folder), build.Builder(folder)
            compile = builder.compile

            def slow(*given, **more):
                compile(*given, **more)
                self.assertIn("to_prove", json.loads((other.version(source, is_proved=False) / "version.json").read_text()))
            builder.compile = slow
            facts = json.loads((builder.version(source) / "version.json").read_text())
        self.assertEqual(facts["proved"], ["prices"])
        self.assertNotIn("to_prove", facts)

    def test_4_the_same_at_once(self):
        """Three make the same version at the same moment, with nothing of it there from before. All get it."""
        build, folder = loop.build, self.host.folder
        with tempfile.TemporaryDirectory(dir=folder) as work, concurrent.futures.ThreadPoolExecutor() as pool:
            source = pathlib.Path(work) / "source"
            shutil.copytree(folder / "versions" / self.host.tool("status")["version"] / "source", source)
            path = source / "traceable/src/lib.rs"
            path.write_text(path.read_text() + "\n// so two of the three crates are new\n")
            together = threading.Barrier(3)

            def make(_):
                builder = build.Builder(folder)
                together.wait()
                version = builder.version(source, is_proved=False)
                return version, builder.probed(version)[1]
            real = build.put

            def put(new, final):
                try:
                    together.wait(60)  # so that they meet at each place
                except threading.BrokenBarrierError:
                    pass
                return real(new, final)
            with unittest.mock.patch.object(build, "put", put):
                made = list(pool.map(make, range(3)))
        self.assertEqual(len({(v, tuple(n)) for v, n in made}), 1)
        self.assertEqual([p.name for p in made[0][0].iterdir() if p.name.startswith("tmp")], [])

    def test_5_stops_at_once(self):
        """What a contract would have shown can also show itself: this one can't draw a member's order, so it never comes in."""
        self.ann("edit", file=MAIN, old_text=VIEW, new_text='"Your order")')
        self.until(self.ann, lambda g: g["your_edits"] == "in it")
        self.ben("edit", file=LIBRARY, old_text="price - price / 10", new_text="price + price / 10")
        got, _ = self.until(self.ben, lambda g: g["your_edits"] == "not in it")
        self.assertIn("attempt to subtract with overflow", got["why"])
        self.assertEqual((got["has_edits_of"], got["status"]), (["ann"], "running"))

    def test_5_crash(self):
        """A trial that stops doesn't touch the program, and goes on without the edit that came last."""
        self.ann("edit", file=MAIN, old_text=VIEW, new_text='"Your order")')
        self.until(self.ann, lambda g: g["your_edits"] == "in it")
        self.ben("edit", file=MAIN, old_text="        order.paid_at = Some(event.clock);",
                 new_text='        order.paid_at = Some(event.clock);\n        panic!("after paying");')
        self.until(self.ben, lambda g: g["your_edits"] == "in it")
        self.assertEqual(self.host.event("bob", "pay"), {})
        got, _ = self.until(self.ben, lambda g: g["your_edits"] == "not in it")
        self.assertIn("the trial version stopped after ben's edits came in", got["why"])
        view = self.until_view(lambda v: v["title"]["text"] == "Your order")
        self.until_view(lambda v: "paid" in v, "bob")

    def test_6_own_comparison_beside_it(self):
        """A session can still compare its own copy, and the page can show either."""
        self.ann("edit", file=MAIN, old_text=VIEW, new_text='"Your order")')
        self.until(self.ann, lambda g: g["your_edits"] == "in it")
        self.ben("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{},{:02}"')
        self.assertIn("version", self.ben("build"))
        self.assertEqual(self.ben("compare")["comparison"]["status"], "running")
        self.until(self.ben, lambda g: g["your_edits"] == "in it")
        page = self.host.page("/page", {"unit": "ada"})
        self.assertEqual([b["name"] for b in page["beside"]], ["everybody's edits", "ben"])
        own = self.host.page("/page", {"unit": "ada", "beside": page["beside"][1]["id"]})["shadow"]
        self.assertEqual(loop.shadow.flat(own["view"])["title"]["text"], "Order")
        self.assertEqual(self.beside()["title"]["text"], "Your order")

    def test_7_stop_ends_the_compile(self):
        """What the host started doesn't go on without it."""
        def running():
            lines = subprocess.run(["ps", "-axww", "-o", "command="], capture_output=True, text=True).stdout.splitlines()
            return [l for l in lines if str(self.host.folder) in l and str(loop.build.Builder(self.host.folder).rattle) in l]
        self.ann("edit", file=MAIN, old_text=VIEW, new_text='"Stopped in the middle")')
        until = time.monotonic() + 60
        while not running():
            self.assertLess(time.monotonic(), until)
        self.host.stop()
        self.assertEqual(running(), [])
        self.assertEqual([p.name for p in self.host.folder.glob("tmp*")], [])
        self.host.start()
        for ask in (self.ann, self.ben):
            self.assertIn("the host ended", ask("trial")["error"])  # and the next call finds the new one
        self.until(self.ann, lambda g: g["your_edits"] == "in it")


if __name__ == "__main__":
    unittest.main(verbosity=2, failfast="failfast" in json.dumps(__import__("sys").argv))
