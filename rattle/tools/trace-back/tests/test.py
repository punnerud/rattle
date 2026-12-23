# SPDX-License-Identifier: Apache-2.0
"""The whole loop with no person: mark, trace, edit, compare, swap, undo, and what has to be refused.

Run `RATTLE_BIN=... python3 tests/test.py`. It works in $TMPDIR and takes some minutes, most of them for the proofs.
The user's answers are given here through the page's own address, which this test knows since it started the host.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(TOOLS))

import build  # noqa: E402
import journal  # noqa: E402
import mapped  # noqa: E402
import live  # noqa: E402
import macho  # noqa: E402
import sets  # noqa: E402
import shadow  # noqa: E402
import source  # noqa: E402
import worker  # noqa: E402

LIBRARY = "prices/src/lib.rt"
MAIN = "shop/src/main.rs"
SWAPS = int(os.environ.get("TRACE_BACK_SWAPS", "200"))

NAMES = [
    ("    name: Private<String>,\n", "    first: Private<String>,\n    last: Private<String>,\n"),
    ("    Order { name: Private(String::from(name)), lines, is_member, paid_at: None }",
     "    let old = change::Old { name: Private(String::from(name)), lines, is_member, paid_at: None };\n    change::forward(old)"),
    ('    ui::input("name", &order.name.0, "rename")',
     '    ui::row("name", vec![\n        ui::input("first", &order.first.0, "first"),\n        ui::input("last", &order.last.0, "last"),\n    ])'),
    ('    if event.action == "rename" {\n        order.name = Private(String::from(event.argument));\n        return Ok(());\n    }',
     '    if event.action == "first" || event.action == "last" {\n        let text = Private(String::from(event.argument));\n'
     '        if event.action == "first" { order.first = text } else { order.last = text }\n        return Ok(());\n    }'),
]


class Host:
    """The host as its user has it: a process, its page, and the tool beside it."""

    def __init__(self, project, folder, *options):
        self.project, self.folder, self.options, self.python = project, folder, options, ()
        self.start()

    def start(self):
        self.process = subprocess.Popen([sys.executable, "-B", *self.python, TOOLS / "host.py", self.project / "shop/shop.crates", "--folder", self.folder, *self.options],
                                        stdout=subprocess.PIPE, text=True)
        for line in self.process.stdout:
            if line.startswith("http"):
                self.address, _, self.token = line.strip().partition("/?")
                return
        raise RuntimeError("the host didn't start")

    def stop(self):
        self.process.send_signal(signal.SIGTERM)
        self.process.wait(60)
        self.process.stdout.close()

    def kill(self):
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()

    def done_outside(self):
        path = self.folder / "outside.jsonl"
        return [e for e in map(json.loads, path.read_text().splitlines()) if e["what"] == "done"] if path.exists() else []

    def page(self, path, body, token=None, **headers):
        request = urllib.request.Request(self.address + path, json.dumps(body).encode(), {"X-Token": token or self.token, **headers})
        try:
            with urllib.request.urlopen(request, timeout=120) as answer:
                return json.loads(answer.read())
        except urllib.error.HTTPError as error:
            with error:
                return {"status": error.code, **json.loads(error.read())}

    def event(self, unit, action, argument=""):
        return self.page("/event", {"unit": unit, "action": action, "argument": argument})

    def view(self, unit):
        out = {}

        def walk(element, path):
            out[element["id"]] = (element["text"], path)
            for i, child in enumerate(element["children"]):
                walk(child, [*path, i])
        page = self.page("/page", {"unit": unit})
        walk(page["view"], [])
        self.last = page
        return {k: v[0] for k, v in out.items()} if not hasattr(self, "want_paths") else out

    def mark(self, unit, element):
        self.want_paths = True
        path = self.view(unit)[element][1]
        del self.want_paths
        return self.page("/mark", {"unit": unit, "path": path})

    def tool(self, command, **given):
        words = [f"{k}={str(v).lower() if isinstance(v, bool) else v}" for k, v in given.items()]
        done = subprocess.run([sys.executable, "-B", TOOLS / "tool.py", "--folder", self.folder, command, *words],
                              capture_output=True, text=True, timeout=1800)
        return json.loads(done.stdout)

    def edits(self, file, *pairs):
        for old, new in pairs:
            answer = self.tool("edit", file=file, old_text=old, new_text=new)
            assert "edited" in answer, answer

    def answer(self, is_yes=True):
        return self.page("/decide", {"id": self.page("/page", {})["question"]["id"], "yes": is_yes})

    def swap(self, **given):
        asked = self.tool("swap", wait=0, **given)
        assert "id" in asked, asked
        return self.answer()

    def finish(self, action):
        asked = self.tool("finish", action=action, wait=0)
        assert "id" in asked, asked
        return self.answer()

    def memory(self):
        """Of the host, and then each process that it runs, in KiB."""
        rows = [list(map(int, l.split())) for l in
                subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], capture_output=True, text=True).stdout.splitlines()]
        own = [r for r in rows if self.process.pid in r[:2]]
        return [r[2] for r in sorted(own)]


class Loop(unittest.TestCase):
    options = ("--no-trial",)  # trial_test.py has it

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="tb")
        cls.base = Path(cls.temporary.name)
        cls.project = cls.base / "project"
        for name in ("shop", "traceable"):
            shutil.copytree(TOOLS / name, cls.project / name)
        main = cls.project / "shop/app/src/main.rs"  # two more customers, who pay
        text = main.read_text()
        last = '            (String::from("grace"), order("Grace", false)),\n'
        assert last in text
        main.write_text(text.replace(last, last + last.replace("grace", "eve").replace("Grace", "Eve")
                                     + last.replace("grace", "bob").replace("Grace", "Bob")))
        folder = cls.base / "run"
        folder.mkdir()
        for name in ("library", "proved"):  # from an earlier run, if there is one
            if os.environ.get("TRACE_BACK_CACHE") and (Path(os.environ["TRACE_BACK_CACHE"]) / name).exists():
                shutil.copytree(Path(os.environ["TRACE_BACK_CACHE"]) / name, folder / name)
        cls.host = Host(cls.project, folder, *cls.options)

    @classmethod
    def tearDownClass(cls):
        cls.host.stop()
        cls.temporary.cleanup()

    def setUp(self):
        status = self.host.tool("status")
        self.assertNotIn("error", status)
        if status["swap_open"]:  # a test before this one failed
            self.host.finish("undo")
        self.host.tool("edit", start_over=True)

    def total(self, unit):
        return self.host.view(unit)["total-amount"]

    def test_01_walk(self):
        """The derived walk, with shared parts, a cycle and damage."""
        with tempfile.TemporaryDirectory(dir=self.base) as work:
            crates = HERE / "keep/keep.crates"
            build.copy_project(crates, Path(work) / "source")
            builder = build.Builder(self.host.folder)
            builder.compile(Path(work) / "source", work)
            done = subprocess.run([Path(work) / "program"], capture_output=True, text=True, timeout=60)
            self.assertEqual((done.stdout, done.returncode), ("ok\n", 0))
            # What has no walk is refused by its name.
            main = Path(work) / "source/keep/src/main.rs"
            text = main.read_text()
            for kind, name in (("std::fs::File", "File"), ("std::time::Instant", "Instant"), ("*const u8", "*const u8"),
                               ("fn(u8) -> u8", "fn(u8) -> u8"), ("std::sync::Mutex<u8>", "Mutex"),
                               ("std::thread::JoinHandle<()>", "JoinHandle"), ("&'static str", "&"), ("std::net::TcpStream", "TcpStream")):
                main.write_text(text + f"\n#[derive(Keep)]\nstruct Other {{ field: {kind} }}\n")
                with self.assertRaises(build.Refused) as refused:
                    builder.compile(Path(work) / "source", work)
                self.assertIn(name, str(refused.exception))
                self.assertIn("doesn't implement `Keep`", str(refused.exception))

    def test_01_names(self):
        """Apple's linker drops symbols that start with an L, so those crates' items have others."""
        with tempfile.TemporaryDirectory(dir=self.base) as work:
            work = Path(work)
            build.copy_project(self.project / "shop/shop.crates", work / "source")
            (work / "source/prices").rename(work / "source/ledger")
            for path in (work / "source/program.crates", work / "source" / MAIN):
                path.write_text(path.read_text().replace("prices", "ledger"))
            build.Builder(self.host.folder).compile(work / "source", work)
            self.assertIn("ledger::member_price", macho.Image(work / "program").functions)

    def test_02_sandbox(self):
        """The program's process reads what is beside it, and not the user's other files. It writes nothing."""
        own, other = self.base / "own", self.base / "other"
        own.mkdir()
        for path in (own / "text", other):
            path.write_text("words")
        run = lambda *command: subprocess.run(["sandbox-exec", "-D", f"OWN={own.resolve()}", "-p", worker.RULES, *command], cwd="/", capture_output=True, text=True)
        self.assertEqual(run("/bin/cat", own / "text").stdout, "words")
        for command in (["/bin/cat", other], ["/bin/ls", self.base], ["/usr/bin/touch", own / "new"], ["/usr/bin/nc", "-z", "127.0.0.1", self.host.address.rsplit(":", 1)[1]],
                        ["/bin/sh", "-c", "/bin/ls / & wait"]):
            done = run(*command)
            self.assertNotEqual((done.returncode, done.stderr), (0, ""), command)
            self.assertEqual(done.stdout, "")
        self.assertFalse((own / "new").exists())

    def test_02_doors(self):
        page = {"unit": "ada"}
        self.assertEqual(self.host.page("/page", page, token="wrong")["status"], 403)
        self.assertEqual(self.host.page("/page", page, Host="evil.example")["status"], 403)
        self.assertEqual(self.host.page("/page", page, Origin="http://evil.example")["status"], 403)
        with self.assertRaises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(self.host.address + "/", timeout=10)
        refused.exception.close()
        # Only the page can say yes: not another origin, and not the tool, by any of its ways.
        self.host.edits(MAIN, ('"Order")', '"Your order")'))
        self.host.tool("build")
        number = self.host.tool("swap", wait=0)["id"]
        before = self.host.tool("status")["version"]
        yes = {"id": number, "yes": True}
        self.assertEqual(self.host.page("/decide", yes, Origin="http://evil.example")["status"], 403)
        self.assertEqual(self.host.page("/decide", yes, Origin="null")["status"], 403)
        self.assertEqual(self.host.page("/decide", yes, token="x" * len(self.host.token))["status"], 403)
        import tool as local
        attached = local.Tool(self.host.folder)
        attached.attach()
        for op in ("decide", "act", "swap", "allow", "activate"):
            with self.assertRaises(build.Refused):
                attached.ask(op, id=number, yes=True)
            self.assertIn("no command", self.host.tool(op)["error"]) if op != "swap" else None
        attached.ask("end")
        self.assertNotIn(self.host.token, json.dumps([self.host.tool("status"), self.host.tool("look")]))
        self.assertEqual(self.host.tool("status")["version"], before)
        self.host.answer(False)
        self.assertEqual(self.host.page("/decide", yes)["error"], "that question is gone")
        self.assertEqual((self.host.folder / "socket").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.host.folder.stat().st_mode & 0o777, 0o700)
        listening = subprocess.run(["lsof", "-nP", "-a", "-p", str(self.host.process.pid), "-iTCP", "-sTCP:LISTEN"],
                                   capture_output=True, text=True).stdout
        self.assertEqual(re.findall(r"TCP (\S+):", listening), ["127.0.0.1"])

    def test_03_trace(self):
        self.host.mark("ada", "total-amount")
        found = self.host.tool("trace")
        main = (self.project / "shop/app/src/main.rs").read_text().splitlines()
        lines = [(f["function"], main[f["line"] - 1].strip()) for f in found["chain"] if f["line"]]
        self.assertEqual(lines[:2], [("shop::amount_row", 'ui::text(&format!("{}-amount", id), &money(amount)),'),
                                     ("shop::view", 'rows.push(amount_row("total", "Total", total(order)));')])
        self.assertEqual(found["source"], "the project's source")
        self.assertEqual(len(found["certain"]), 1)
        self.assertTrue(all(f["code"]["same_bytes"] for f in found["chain"]))
        self.assertTrue(all(f["mir"]["bytes"] > 0 for f in found["chain"]))
        gave = [c for f in found["chain"] for c in f.get("had_called", []) if c["function"] == "shop::total"]
        self.assertEqual(gave[-1]["gave"], 11000 * 9 // 10 + 1200 * 9 // 10)

    def test_04_ordinary_build(self):
        """The marks leave nothing in an ordinary build: it's the same as if their source weren't there."""
        builder, programs = build.Builder(self.host.folder), []
        for has_marks in (True, False):
            work = self.base / f"ordinary-{has_marks}"
            build.copy_project(self.project / "shop/shop.crates", work / "source")
            if not has_marks:
                for path in (work / "source/traceable/src/ui.rs",):
                    text = re.sub(r' *#\[cfg_attr\(feature = "dev", track_caller\)\]\n', "", path.read_text())
                    while (at := text.find('#[cfg(feature = "dev")]')) >= 0:
                        after = at + len('#[cfg(feature = "dev")]')
                        brace = text.find("{", after)
                        end = text.find("\n", after + 1)
                        block = text[after:end].strip().endswith("{")
                        end = source.close(source.blank(text), brace) if block else end
                        text = text[:at] + text[end:]
                    self.assertNotIn("mark", re.sub(r"//.*", "", text))
                    path.write_text(text)
            builder.compile(work / "source", work, is_dev=False)
            programs.append(macho.Image(work / "program"))
        with_marks, without = programs
        self.assertEqual(with_marks.code(with_marks.start, with_marks.start + with_marks.length),
                         without.code(without.start, without.start + without.length))
        self.assertFalse([n for _, n in with_marks.names if "trace_back" in n or "ui::mark" in n])
        view = worker.Worker(self.base / "ordinary-True/program")
        view.ask("start")
        self.assertNotIn("place", view.ask_raw("view", "ada"))
        view.stop()

    def test_05_refused_edits(self):
        before = self.host.tool("status")["version"]
        self.host.edits(LIBRARY, ("price - price / 10", "price - prise / 10"))
        answer = self.host.tool("build")
        self.assertIn("prise", answer["error"])
        self.assertTrue(answer["next"])
        self.host.tool("edit", start_over=True)
        self.host.edits(LIBRARY, ("price - price / 10", "price + price / 10"))
        answer = self.host.tool("build")
        self.assertIn("a contract isn't proved", answer["error"])
        self.assertIn("result ≤ price", answer["error"])
        self.assertIn("isn't built", self.host.tool("swap", wait=0)["error"])
        for file in ("traceable/src/keep.rs", "../../project/shop/app/src/main.rs", "/etc/hosts"):
            self.assertIn("error", self.host.tool("edit", file=file, new_text=""))
        self.assertEqual(self.host.tool("status")["version"], before)
        self.assertEqual(self.host.event("ada", "add-2"), {})

    def test_06_compare_swap_undo(self):
        old = self.host.view("ada")
        self.host.edits(LIBRARY, ("price / 10", "price / 5"))
        self.assertIn("version", self.host.tool("build"))
        compared = self.host.tool("compare")
        self.assertEqual({e for c in compared["comparison"]["counts"].values() for e in c}, {"discount-amount", "total-amount"})
        changed = {d.get("element", d["in"]) for e in compared["comparison"]["examples"] for d in e["differences"]}
        self.assertEqual(changed, {"discount-amount", "total-amount"})
        self.assertEqual(compared["first_function_that_differs"]["function"], "prices::member_price")
        # The shadow follows the live input, and the page shows it.
        inputs = compared["comparison"]["inputs"]
        self.host.event("ada", "add-1")
        time.sleep(0.5)
        self.host.view("ada")
        self.assertEqual(self.host.last["shadow"]["inputs"], inputs + 1)
        self.assertEqual(self.host.last["shadow"]["view"]["children"][3]["children"][0]["text"], "2 x Bun")
        # The user says no, and then yes.
        self.host.tool("swap", wait=0)
        self.host.answer(False)
        self.assertEqual(self.host.view("ada")["line-1-item"], "2 x Bun")
        self.assertNotIn("error", self.host.swap(note="20 %"))
        self.assertIn("version", self.host.tool("status"))
        view = self.host.view("ada")
        self.assertEqual((view["line-1-item"], view["name"]), ("2 x Bun", old["name"]))
        self.assertEqual(view["total-amount"], "153.60")
        self.host.event("ada", "add-1")
        self.assertNotIn("error", self.host.finish("undo"))
        view = self.host.view("ada")
        self.assertEqual((view["line-1-item"], view["total-amount"]), ("3 x Bun", "201.60"))
        self.assertIn("the version before runs again", self.host.tool("status")["your_last_question"]["next"])

    @staticmethod
    def until(holds):
        """For what happens beside the answer. A busy disk can take a second for each write. The caller checks the result."""
        end = time.monotonic() + 30
        while not holds() and time.monotonic() < end:
            time.sleep(0.05)

    def test_07_outside(self):
        self.host.edits(MAIN, ('format!("pay {} {}"', 'format!("PAY {} {}"'))
        self.host.tool("build")
        self.assertEqual(self.host.tool("compare")["comparison"]["status"], "running")
        self.assertEqual(self.host.event("eve", "pay"), {})

        def outside():
            self.host.view("eve")
            return [d for e in self.host.last["shadow"]["examples"] for d in e["differences"] if d["in"] == "outside"]
        self.until(lambda: outside() and self.host.tool("status")["outside_actions_done"])
        compared, found = self.host.tool("status"), outside()
        self.assertEqual([(d["old"]["outside"], d["new"]["outside"]) for d in found], [(["pay eve 12200"], ["PAY eve 12200"])])
        self.assertEqual([e["action"] for e in self.host.done_outside()], ["pay eve 12200"])
        self.assertEqual(compared["outside_actions_done"], 1)
        self.assertEqual(self.host.event("eve", "pay")["error"], "already paid")
        # The shadow has paid too, and now it takes over. Then it goes back. Nothing is paid again.
        self.assertNotIn("error", self.host.swap())
        self.assertNotIn("error", self.host.finish("undo"))
        # A shadow that repeats the payment, and then crashes.
        self.host.tool("edit", start_over=True)
        self.host.edits(MAIN, ("        order.paid_at = Some(event.clock);", '        order.paid_at = Some(event.clock);\n        panic!("after paying");'))
        self.host.tool("build")
        self.host.tool("compare")
        self.host.event("bob", "pay")
        self.until(lambda: self.host.view("bob") and "dropped" in self.host.last["shadow"]["status"])
        self.assertIn("dropped", self.host.last["shadow"]["status"])
        # That version takes over. The payments that it has in its data aren't made again.
        self.assertNotIn("error", self.host.swap())
        self.assertEqual(self.host.event("bob", "pay")["error"], "already paid")
        self.assertNotIn("error", self.host.finish("undo"))
        self.until(lambda: len(self.host.done_outside()) > 1)
        self.assertEqual([e["unit"] for e in self.host.done_outside()], ["eve", "bob"])
        # A program that goes past the queue is stopped by macOS.
        self.host.tool("edit", start_over=True)
        self.host.edits(MAIN, ("        order.paid_at = Some(event.clock);",
                               '        let _ = std::fs::write("%s", "x");\n        order.paid_at = Some(event.clock);' % (self.base / "escaped")))
        self.host.tool("build")
        self.host.tool("compare")
        self.assertFalse((self.base / "escaped").exists())

    def test_08_stale_source(self):
        path = self.project / "shop/app/src/main.rs"
        text = path.read_text()
        try:
            path.write_text(text.replace("fn money(amount: u64) -> String {", "fn money(amount: u64) -> String {\n    let amount = amount + 0;"))
            self.host.mark("ada", "total-amount")
            found = self.host.tool("trace")
        finally:
            path.write_text(text)
        self.assertEqual(found["source"], "the source recorded with the running version")
        self.assertIn("isn't what is running", found["not_certain"][0])
        self.assertEqual(found["chain"][0]["line"], 65)
        # Neither source gives what runs: the trace is refused, with no lines.
        import tool as local
        import trace
        attached = local.Tool(self.host.folder)
        attached.attach()
        mark = attached.ask("mark")["mark"]
        wrong = self.base / "wrong"
        build.copy_project(self.project / "shop/shop.crates", wrong)
        main = wrong / MAIN
        main.write_text(main.read_text().replace("amount % 100)", "amount % 10)"))
        found = trace.trace(mark, lambda at, size: bytes.fromhex(attached.ask("code", version=mark["program"]["version"], at=at, size=size)["code"]),
                            attached.builder(), [("another source", wrong)])
        attached.ask("end")
        self.assertIn("other code than the running program", found["refused"])
        self.assertEqual((found["chain"], found["certain"]), ([], []))

    def names(self):
        self.host.edits(MAIN, *NAMES)
        self.assertIn("edited", self.host.tool("edit", file="shop/src/change.rs", new_text=(HERE / "names/change.rs").read_text()))
        answer = self.host.tool("build")
        self.assertIn("version", answer, answer)

    def test_09_shape(self):
        self.host.event("ada", "rename", "Ada ")
        self.names()
        compared = self.host.tool("compare")["comparison"]
        # The new version has no `rename`, so that recorded input is refused there. Through the pair, all other data is the same.
        others = [d for e in compared["examples"] for d in e["differences"] if e["unit"] != "ada"]
        self.assertEqual({d["in"] for d in others}, {"view"}, compared)
        for mode in ("live", "restart"):
            with self.subTest(mode):
                self.host.event("ada", "rename", "Ada ")
                self.assertNotIn("error", self.host.swap(mode=mode))
                self.assertEqual(self.host.view("ada")["first"], "Ada")
                self.host.event("ada", "last", "Byron")
                self.host.event("ada", "add-2")
                bought = self.host.view("ada")["line-2-item"]
                self.host.event("ada", "first", "Ada Augusta")
                refused = self.host.finish("undo")
                self.assertIn("ada: a first name with a space", refused["error"])
                self.assertEqual(self.host.view("ada")["first"], "Ada Augusta")
                self.host.event("ada", "first", "Augusta")
                self.assertNotIn("error", self.host.finish("undo"))
                view = self.host.view("ada")
                self.assertEqual((view["name"], view["line-2-item"]), ("Augusta Byron", bought))
        self.assertFalse((self.host.folder / "state.dump").exists())
        self.host.event("ada", "rename", "Ada Lovelace")

    def test_09_left_change(self):
        """A change.rs for a change that has been kept."""
        self.host.tool("edit", file="shop/src/change.rs", new_text=(HERE / "names/same.rs").read_text())
        built = self.host.tool("build")
        self.assertIn("is left from an earlier change", built["warning"])
        self.assertIn("edited", self.host.tool("plain_change"))
        self.assertNotIn("warning", self.host.tool("build"))

    def test_10_failing_versions(self):
        before, view = self.host.tool("status")["version"], self.host.view("ada")
        change = "shop/src/change.rs"
        cases = [(change, "    old\n}", '    if old.lines.len() > 0 { panic!("no") }\n    old\n}'),  # it ends as it loads
                 (change, "    Ok(order)", "    let mut order = order;\n    order.is_member = false;\n    Ok(order)")]  # it loses something
        for file, old, new in cases:
            for mode in ("live", "restart"):
                with self.subTest(new[:40], mode=mode):
                    self.host.tool("edit", start_over=True)
                    self.host.edits(file, (old, new))
                    self.host.tool("build")
                    self.assertIn("error", self.host.swap(mode=mode))
                    self.assertEqual(self.host.tool("status")["version"], before)
                    self.assertEqual(self.host.view("ada"), view)
        # A type that changed, with no pair for it.
        self.host.tool("edit", start_over=True)
        self.host.edits(MAIN, ("    is_member: bool,\n", "    is_member: bool,\n    gift: bool,\n"),
                        ("Private(String::from(name)), lines, is_member,", "Private(String::from(name)), lines, is_member, gift: false,"))
        self.host.tool("build")
        self.assertIn("change.rs doesn't start from the running version's", self.host.swap()["error"])
        # A type that can't hold the data: a price in a byte.
        self.host.tool("edit", start_over=True)
        self.host.tool("edit", file=change, new_text=(HERE / "names/narrow.rs").read_text())
        self.host.edits(MAIN, ("    price: u64,\n", "    price: u8,\n"), ("Line { item: String::from(item), price, count }", "Line { item: String::from(item), price: price as u8, count }"),
                        ("        sum += line.price * line.count;", "        sum += line.price as u64 * line.count;"), ("money(line.price * line.count)", "money(line.price as u64 * line.count)"))
        self.assertIn("version", self.host.tool("build"))
        for mode in ("live", "restart"):
            self.assertIn("doesn't give back", self.host.swap(mode=mode)["error"])
            self.assertEqual((self.host.tool("status")["version"], self.host.view("ada")), (before, view))
        # It takes over, and then fails on one action. That action is refused, and the rest goes on.
        self.host.tool("edit", start_over=True)
        self.host.edits(MAIN, ("            line.count += 1;", '            if index == Some(0) { panic!("no") }\n            line.count += 1;'))
        self.host.tool("build")
        self.assertNotIn("error", self.host.swap())
        self.host.event("ada", "add-1")
        count = self.host.view("ada")["line-1-item"]
        self.assertIn("the program failed on that action", self.host.event("ada", "add-0")["error"])
        self.assertEqual(self.host.view("ada")["line-1-item"], count)
        self.assertNotIn("error", self.host.finish("undo"))
        self.assertEqual(self.host.view("ada")["line-1-item"], count)

    def test_11_dump(self):
        path = self.base / "dump"
        body = b'[["k",{}]]'
        path.write_bytes(json.dumps({"shape": "s", "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}).encode() + b"\n" + body)
        self.assertEqual(live.read_dump(path, "s"), '[["k",{}]]')
        with self.assertRaises(worker.Refused):
            live.read_dump(path, "another")
        whole = path.read_bytes()
        for damaged in (whole[:-1], whole[:-3] + b"x" + whole[-2:], whole + b" ", b"", b"{}\n"):
            path.write_bytes(damaged)
            with self.assertRaises(worker.Refused):
                live.read_dump(path, "s")
        # The journal's own files: a line that a kill cut short goes, and any other damage is refused and left.
        folder = self.base / "journal"
        folder.mkdir()
        first = journal.Journal(folder)
        first.rotate()
        first.write_dump(lambda: {"n": 0}, [["ada", "the state"]])
        first.append(["input", 1])
        first.append(["input", 2])
        first.close()
        (folder / "journal.new").unlink()  # as after a loss of power
        log, dump = folder / "journal-1", folder / "dump-1"
        self.assertEqual([p.stat().st_mode & 0o777 for p in (log, dump)], [0o600, 0o600])
        whole, state = log.read_bytes(), dump.read_bytes()
        self.assertEqual(journal.Journal(folder).read()[1:], ([["ada", "the state"]], [[1, "input", 1], [2, "input", 2]]))
        log.write_bytes(whole[:-3])
        self.assertEqual(journal.Journal(folder).read()[2], [[1, "input", 1]])
        for path, damaged in ((log, whole.replace(b'"input",1', b'"input",7')), (dump, state.replace(b"the state", b"the stale")),
                              (dump, state[:-5]), (dump, state.split(b"\n", 1)[1]), (dump, b"")):
            log.write_bytes(whole)
            dump.write_bytes(state)
            path.write_bytes(damaged)
            with self.assertRaises(worker.Refused):
                journal.Journal(folder).read()
            self.assertEqual(path.read_bytes(), damaged)

    def test_11_life(self):
        """Units come and go: before a swap, beside a shadow, under the new version, and across the undo."""
        page = self.host.page
        early = page("/create", {"argument": "Early Bird"})["unit"]
        self.assertEqual(self.host.view(early)["name"], "Early Bird")
        self.assertIn("needs a name", page("/create", {"argument": ""})["error"])
        self.assertIn("there is one", page("/create", {"unit": "ada", "argument": "x"})["error"])
        self.host.event("eve", "pay")
        self.assertIn("a paid order stays", page("/remove", {"unit": "eve"})["error"])
        self.names()
        self.host.tool("compare")
        beside = page("/create", {"argument": "Beside It"})["unit"]
        self.host.event(beside, "add-2")
        page("/remove", {"unit": early})
        time.sleep(0.5)
        self.host.view(beside)
        self.assertEqual(self.host.last["shadow"]["status"], "running")
        self.assertIn("first", json.dumps(self.host.last["shadow"]["view"]))
        self.assertIn("no such unit", self.host.event(early, "add-1")["error"])
        self.assertNotIn("error", self.host.swap())
        late = page("/create", {"argument": "Late Riser"})["unit"]
        self.assertEqual((self.host.view(late)["first"], self.host.view(late)["last"]), ("Late", "Riser"))
        self.host.event(late, "add-1")
        gone = page("/create", {"argument": "Soon Gone"})["unit"]
        page("/remove", {"unit": gone})
        self.assertNotIn("error", self.host.finish("undo"))
        for unit, name, count in ((late, "Late Riser", "2 x Bun"), (beside, "Beside It", "1 x Bun")):
            view = self.host.view(unit)
            self.assertEqual((view["name"], view["line-1-item"]), (name, count))
            self.assertEqual(page("/remove", {"unit": unit}), {})
        self.assertEqual(self.host.page("/page", {})["units"], ["ada", "bob", "eve", "grace"])

    def test_12_slow_shadow(self):
        """A new version that hangs is dropped, and the live program never waits for it."""
        self.host.edits(MAIN, ("            line.count += 1;", "            if index == Some(0) { loop {} }\n            line.count += 1;"))
        self.host.tool("build")
        self.host.tool("compare")
        began = time.monotonic()
        self.host.event("ada", "add-0")
        for _ in range(20):
            self.host.event("ada", "add-1")
        self.assertLess(time.monotonic() - began, 1.5)
        time.sleep(3)
        self.host.view("ada")
        self.assertIn("dropped", self.host.last["shadow"]["status"])

    def test_13_private(self):
        self.host.event("ada", "rename", "Ada Lovelace")
        seen = json.dumps(self.host.tool("look", unit="ada"))
        self.assertNotIn("Lovelace", seen)
        self.assertIn("[private]", seen)
        self.host.mark("ada", "name")
        self.assertNotIn("Lovelace", json.dumps([self.host.tool("mark"), self.host.tool("trace")]))
        # Digits in a private value hide themselves, and no amount that happens to have them.
        amounts = {k: v for k, v in self.host.view("ada").items() if "amount" in k or "price" in k}
        for name in ("Ada 7", "Ada 1", amounts["total-amount"], "Ada 2 x Bun"):
            self.host.event("ada", "rename", name)
            looked = self.host.tool("look", unit="ada")
            flat = shadow.flat(looked["view"])
            self.assertEqual({k: flat[k]["text"] for k in amounts}, amounts)
            self.assertNotIn(name, flat["name"]["text"])
            self.assertGreaterEqual(looked["places_hidden"], 2)
        self.host.event("ada", "rename", "Ada Lovelace")
        # A version that shows the name elsewhere doesn't get it past the mask.
        self.host.edits(MAIN, ('ui::title("title", "Order")', 'ui::title("title", &format!("for {}", order.name.0.to_uppercase()))'))
        self.host.tool("build")
        self.assertNotIn("lovelace", json.dumps(self.host.tool("compare")).lower())
        # Nor one that shows it backwards, since what depends on it is hidden, and not only its letters.
        self.host.tool("edit", start_over=True)
        self.host.edits(MAIN, ('ui::title("title", "Order")', 'ui::title("title", &order.name.0.chars().rev().collect::<String>())'))
        self.host.tool("build")
        self.assertNotIn("ecalevol", json.dumps(self.host.tool("compare", unit="ada")).lower())
        session = (self.host.folder / "cli-session").read_text()
        self.host.page("/allow", {"session": session, "yes": True})
        self.assertIn("Ada Lovelace", json.dumps(self.host.tool("look", unit="ada")))
        self.host.page("/allow", {"session": session, "yes": False})
        self.assertNotIn("Lovelace", json.dumps(self.host.tool("look", unit="ada")))

    def test_14_mcp_and_crash(self):
        def start():
            return subprocess.Popen([sys.executable, "-B", TOOLS / "tool.py", "--folder", self.host.folder, "mcp"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def ask(tool, method, **params):
            tool.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n")
            tool.stdin.flush()
            return json.loads(tool.stdout.readline())["result"]

        def call(tool, name, **given):
            answer = ask(tool, "tools/call", name=name, arguments=given)
            return json.loads(answer["content"][0]["text"]), answer["isError"]
        import tool as local
        tool = start()
        self.assertEqual(ask(tool, "initialize", protocolVersion="2025-06-18")["serverInfo"]["name"], "trace-back")
        self.assertEqual({t["name"] for t in ask(tool, "tools/list")["tools"]}, set(local.TOOLS))
        self.host.mark("ada", "discount-amount")
        self.assertEqual(call(tool, "trace")[0]["chain"][0]["function"], "shop::amount_row")
        self.assertTrue(call(tool, "source", function="shop::nothing")[1])
        self.assertFalse(call(tool, "edit", file=LIBRARY, old_text="price / 10", new_text="price / 4")[1])
        self.assertFalse(call(tool, "build")[1])
        self.assertFalse(call(tool, "compare")[1])
        before = self.host.view("ada")
        self.assertEqual(self.host.last["shadow"]["status"], "running")
        sessions, beside = len(self.host.last["sessions"]), len(self.host.last["beside"])  # the shell's own may be there too
        tool.kill()  # in the middle of an edit
        tool.communicate()
        time.sleep(0.5)
        self.assertEqual(self.host.view("ada"), before)
        self.assertEqual((len(self.host.last["sessions"]), len(self.host.last["beside"])), (sessions - 1, beside - 1))

    def test_15_many_swaps(self):
        """Swaps and undos in one run, with requests all the while."""
        self.names()
        built = str(self.host.folder / "versions" / self.host.tool("build")["version"])
        stop, slow, failed, mode, turns = threading.Event(), {"live": [], "restart": []}, [], "restart", 0

        counts = lambda: [int(self.host.view("grace")[f"line-{i}-item"].split()[0]) for i in range(3)]
        clicks = [0, 0, 0]

        def requests():
            while not stop.is_set():
                line = next((i for i in range(3) if before[i] + clicks[i] < 1000), None)
                if line is None:
                    return
                began, during = time.perf_counter(), mode
                answer = self.host.event("grace", f"add-{line}")
                slow[during].append(time.perf_counter() - began)
                if answer:
                    failed.append(answer)
                else:
                    clicks[line] += 1
                time.sleep(0.005)
                while sum(clicks) >= 12 * (turns + 1) and not stop.is_set():  # so there are some to the end: a line holds 1000
                    time.sleep(0.001)
        before = counts()

        import tool as local
        attached = local.Tool(self.host.folder)
        attached.attach()

        def turn(action, **given):
            number = attached.ask("ask", action=action, **given)["id"]
            result = self.host.page("/decide", {"id": number, "yes": True})
            self.assertNotIn("error", result)
        state = self.host.view("ada")
        thread = threading.Thread(target=requests)
        thread.start()
        start = time.monotonic()
        try:
            sizes = []
            for i in range(SWAPS):
                mode = "live" if i % 2 else "restart"
                turn("swap", version=built, mode=mode)
                turn("undo")
                turns += 1
                if i % 10 == 9:
                    sizes.append(self.host.memory())
        finally:
            took = time.monotonic() - start
            stop.set()
            thread.join()
            attached.ask("end")
        self.assertEqual(failed, [])
        self.assertEqual(self.host.view("ada"), state)
        self.assertEqual(counts(), [a + b for a, b in zip(before, clicks)])
        print(f"\n{SWAPS} swaps and undos in {took:.0f} s. KiB of the host and the program after each 10: {sizes}. "
              f"{sum(clicks)} clicks, all counted; ms of a click, median and longest: "
              + ", ".join(f"{k} {sorted(v)[len(v) // 2] * 1000:.1f} and {max(v) * 1000:.0f}" for k, v in slow.items()))
        self.assertGreater(sum(clicks), SWAPS)
        self.assertEqual({len(s) for s in sizes}, {2})
        self.assertLess(sum(sizes[-1]) - sum(sizes[0]), 20_000)

    def session(self, name):
        import tool as local
        os.environ["TRACE_BACK_NAME"] = name
        attached = local.Tool(self.host.folder)
        attached.attach()
        del os.environ["TRACE_BACK_NAME"]
        self.addCleanup(lambda: attached.ask("end"))
        return lambda command, **given: self.outcome(local, attached, command, given)

    @staticmethod
    def outcome(local, attached, command, given):
        try:
            return local.call(attached, command, given)
        except build.Refused as why:
            return {"error": str(why)}

    def test_11_slow_disk(self):
        """A record is answered at once while the disk takes a second, and it's there after a kill all the same."""
        folder = self.base / "slow"
        folder.mkdir()
        code = """if True:
            import os, sys, time
            sys.path.insert(0, sys.argv[1])
            import journal
            from pathlib import Path
            j = journal.Journal(Path(sys.argv[2]))
            j.rotate()
            j.write_dump(lambda: {"n": 0}, [])
            j.append(["input", 0])
            j.sync()
            write = os.write
            def slow(handle, data):
                time.sleep(1)
                return write(handle, bytes(data)[:9])  # and in pieces
            os.write = slow
            longest = 0
            for i in range(1, 500):
                began = time.perf_counter()
                j.append(["input", i])
                longest = max(longest, time.perf_counter() - began)
            j.rotate()
            j.append(["input", 500])
            print(longest, flush=True)
            time.sleep(1.5)
            os.kill(os.getpid(), 9)
        """
        done = subprocess.run([sys.executable, "-B", "-c", code, TOOLS, folder], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (-9, ""))
        self.assertLess(float(done.stdout), 0.5)
        self.assertLess((folder / "journal-1").stat().st_size, 200)
        for _ in range(2):  # reading changes nothing
            again = journal.Journal(folder)
            self.assertEqual(again.read()[2], [[i + 1, "input", i] for i in range(501)])
        # No space: what was answered stays, and nothing new is taken until there is.
        again.rotate()
        write, os.write = os.write, lambda *_: (_ for _ in ()).throw(OSError(28, "No space left on device"))
        try:
            again.append(["input", 501])
            self.until(lambda: again.mapped.trouble)
            with self.assertRaisesRegex(worker.Refused, "can't be saved, so it wasn't done: No space"):
                again.append(["input", 502])
        finally:
            os.write = write
        self.until(lambda: not again.mapped.trouble)
        again.append(["input", 502])
        again.close()
        self.assertEqual([r[2] for r in journal.Journal(folder).read()[2]], list(range(503)))

    def test_11_lease(self):
        """A developer who waits for a long proof keeps the copy."""
        import host
        one = types.SimpleNamespace(connected={"mcp"}, edits=types.SimpleNamespace(base="b", copies={"mcp": "e", "gone": "e", "shell": "e", "idle": "b"}))
        over = lambda name, is_bound, silence: bool(host.Host.is_over(one, name, {"base": "v", "is_bound": is_bound}, silence))
        self.assertEqual([over("mcp", True, 10**6), over("gone", True, 1000), over("shell", False, 1000), over("shell", False, 10**5), over("idle", False, 1000)],
                         [False, True, False, True, True])

    def test_11_mapped(self):
        """What was done is never taken for something that wasn't, also when the halves have been filled many times."""
        path, done = self.base / "mapped", []
        one = mapped.Mapped(path, 300)
        one.start(lambda value, more: done.append(value))
        for i in range(200):
            one.put(["x" * (i % 50), i])
        one.settle()
        self.assertEqual([v[1] for v in done], list(range(200)))
        left = [v[1] for v in mapped.Mapped(path, 300).left()]
        self.assertEqual(left, list(range(200 - len(left), 200)))
        self.assertGreater(len(left), 2)
        with self.assertRaises(OSError):
            one.put("x" * 300)

    def test_11_forget(self):
        """Nothing private is left once the program has ended for good, and nothing that waits is forgotten."""
        folder = self.base / "forget"
        folder.mkdir()
        run = lambda: subprocess.run([sys.executable, "-B", TOOLS / "host.py", "--folder", folder, "--forget"], capture_output=True, text=True)
        self.assertIn("no host has run", run().stderr)
        lock = open(folder / "lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
        self.assertIn("a host is running", run().stderr)
        lock.close()
        kept = journal.Journal(folder)
        kept.rotate()
        kept.write_dump(lambda: {"n": 0, "outside": {}}, [["ada", "Ada Lovelace"]])
        n = kept.append(["input", "ada", "v", 1, "pay", "", ["pay 7"]])
        kept.close()
        (folder / "versions").mkdir()
        (folder / "history.jsonl").write_text("Ada Lovelace")
        self.assertIn("1 not begun, 0 in doubt", run().stderr)
        ledger = journal.Outside(folder, None, None)
        ledger.write("began", f"{n}.0", "ada", "pay 7")
        self.assertIn("0 not begun, 1 in doubt", run().stderr)
        self.assertTrue((folder / "dump-1").exists())
        handle = journal.private_file(folder / "outside.lock", 0)
        fcntl.flock(handle, fcntl.LOCK_EX)
        self.assertIn("still going on", run().stderr)
        os.close(handle)
        ledger.write("done", f"{n}.0", "ada", "pay 7")
        done = run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual({p.name for p in folder.iterdir()}, {"lock", "versions"})

    def test_11_looked_too_early(self):
        """A payment outlives its host, and ends between the user's look and the answer. It isn't done twice."""
        folder = self.base / "early"
        folder.mkdir()
        done = []
        old = journal.Outside(folder, None, None)
        old.write("began", "1.0", "ada", "pay 7")
        handle = journal.private_file(folder / "outside.lock", 0)
        fcntl.flock(handle, fcntl.LOCK_EX)  # what the payment has
        new = journal.Outside(folder, lambda name, *_: done.append(name), types.SimpleNamespace(sync=lambda: None))
        new.add(2, "ben", ["pay 8"])  # this waits for the same lock
        new.start()
        looked = new.shown()
        self.assertEqual([d["has_ended"] for d in looked], [False])
        os.close(handle)  # now it has ended
        with self.assertRaisesRegex(worker.Refused, "when you looked"):
            new.settle("1.0", False, looked[0]["has_ended"])
        until = time.monotonic() + 10
        while (new.done < 1 or not new.shown()[0]["has_ended"]) and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(done, ["2.0"])
        new.settle("1.0", False, new.shown()[0]["has_ended"])
        while new.done < 2 and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual((done, new.shown()), (["2.0", "1.0"], []))

    def test_12_two_developers(self):
        """The check at each edit, and what the other is told. sets_test.py compares its rule with merge_check.py's."""
        self.assertIsNone(sets.MISSING)
        ann, ben = self.session("ann"), self.session("ben")
        kinds = lambda answer: [n["kind"] for n in answer.get("notices", [])]
        # Different functions of one file.
        got = ann("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{},{:02}"')
        self.assertTrue(got["is_free"], got)
        got = ben("edit", file=MAIN, old_text='"Order")', new_text='"Your order")')
        self.assertEqual((got["is_free"], got["others"], got["changed_here"]), (True, [], ["shop/src/main.rs: fn view"]))
        self.assertLess(got["milliseconds"], 100)
        self.assertNotIn("notices", ann("status"))
        # The same function twice, and then no longer.
        got = ben("edit", file=MAIN, old_text='"{}.{:02}"', new_text='"{} {:02}"')
        self.assertFalse(got["is_free"])
        self.assertIn("COLLISION with ann: shop/src/main.rs: fn money", got["others"][0])
        told = ann("watch", wait=5)
        self.assertEqual(kinds(told), ["collision"])
        self.assertIn("ben", told["notices"][0]["text"])
        self.assertTrue(ben("edit", file=MAIN, old_text='"{} {:02}"', new_text='"{}.{:02}"')["is_free"])
        self.assertEqual(kinds(ann("status")), ["free"])
        # A contract that the other's code uses, and a body that it calls.
        ben("edit", file=MAIN, old_text="else { sum(order) }", new_text="else { prices::member_price(sum(order)) }")
        got = ann("edit", file=LIBRARY, old_text="ensures { result ≤ price }", new_text="ensures { result ≤ price + 1 }")
        self.assertEqual((got["is_free"], got["others"]), (True, ["ben's shop/src/main.rs: fn total uses prices/src/lib.rt: fn member_price, whose contract you changed"]))
        self.assertIn("your shop/src/main.rs: fn total uses prices/src/lib.rt: fn member_price, whose contract ann changed", json.dumps(ben("status"), ensure_ascii=False))
        ann("edit", file=LIBRARY, old_text="price / 10", new_text="price / 5")
        self.assertRegex(ben("watch", wait=5)["notices"][0]["text"], r"^your .*fn total calls .*fn member_price, whose body ann changed at \d\d:")
        # Half-finished code is nobody else's concern.
        got = ben("edit", file=MAIN, old_text="fn customer(order: &Order) -> Element {", new_text="fn customer(order: &Order) -> Element { if {")
        self.assertIn("doesn't parse yet", got["private"])
        self.assertNotIn("notices", ann("status"))
        ben("edit", file=MAIN, old_text="-> Element { if {", new_text="-> Element {")
        # A claim, and several replacements at once, which are all made or none.
        ann("claim", functions="shop::sum")
        self.assertIn("ann means to change shop::sum", json.dumps(ben("status")))
        got = ben("edit", file=MAIN, replacements=[["let mut sum = 0;", "let mut sum = 0u64;"], ["not there", ""]])
        self.assertIn("occurs 0 times", got["error"])
        self.assertNotIn("0u64", ben("diff")["diff"])
        got = ben("edit", file=MAIN, replacements=[["let mut sum = 0;", "let mut sum = 0u64;"]])
        self.assertIn("ann means to change shop::sum", got["others"])
        self.assertIn("+    let mut sum = 0u64;", ben("diff")["diff"])
        # Ann's version takes over. Ben's copy gets it under his edits, and gives it back at the undo.
        ann("edit", file=LIBRARY, old_text="result ≤ price + 1", new_text="result ≤ price")
        self.assertIn("version", ann("build"))
        self.assertIn("id", ann("swap", wait=0))
        self.assertNotIn("error", self.host.answer())
        self.assertIn("follows", kinds(ben("watch", wait=5)))
        diff = ben("diff")["diff"]
        self.assertIn("0u64", diff)
        self.assertNotIn("price / ", diff)
        self.assertIn("price / 5", ben("source", file=LIBRARY)["rest"] + json.dumps(ben("source", function="prices::member_price")))
        self.assertNotIn("error", self.host.page("/finish", {"action": "undo"}))
        self.assertNotIn("price / ", ben("diff")["diff"])
        self.assertIn("price / 5", ann("diff")["diff"])  # her edits are still hers
        # A killed host starts again with their copies, but with nobody allowed to see private data.
        sessions = {s["id"] for s in self.host.page("/page", {})["sessions"]}
        for session in sessions:
            self.assertNotIn("error", self.host.page("/allow", {"session": session, "yes": True}))
        self.assertTrue(all(s["may_see_private"] for s in self.host.page("/page", {})["sessions"]))
        self.assertTrue(ben("edit", file=MAIN, old_text='"Your order"', new_text='"Ben\'s order"')["is_free"])
        before = ann("diff")
        self.host.kill()
        self.host.start()
        self.assertIn("ended", ben("diff")["error"])
        self.assertIn("ended", ann("diff")["error"])
        self.assertIn("Ben's order", ben("diff")["diff"])
        self.assertEqual(ann("diff")["diff"], before["diff"])
        self.assertIn("COLLISION with ben", str(ann("edit", file=MAIN, old_text='"Order")', new_text='"Ann\'s order")')["others"]))
        after = self.host.page("/page", {})["sessions"]
        self.assertLessEqual({s["id"] for s in after}, sessions)
        self.assertFalse(any(s["may_see_private"] for s in after))

    def test_16_keep_and_restart(self):
        self.host.edits(LIBRARY, ("price / 10", "price / 5"))
        version = self.host.tool("build")["version"]
        self.host.swap()
        self.host.tool("finish", action="keep", wait=0)
        self.host.answer()
        done = self.host.tool("status")["your_last_question"]
        self.assertEqual(done["project"]["written"], [LIBRARY])
        self.assertIn("price / 5", (self.project / "shop/prices/src/lib.rt").read_text())
        view = self.host.view("ada")
        self.host.stop()
        self.host.start()
        self.assertEqual(self.host.tool("status")["version"], version)
        self.assertEqual(self.host.view("ada"), view)
        self.assertFalse((self.host.folder / "state.dump").exists())
        history = [json.loads(l) for l in (self.host.folder / "history.jsonl").read_text().splitlines()]
        self.assertEqual([h["what"] for h in history[-4:]], ["swap", "keep", "stop", "start"])
        self.assertTrue(all(h["compiler"] and h["version"] for h in history))


if __name__ == "__main__":
    unittest.main(verbosity=2, failfast="-f" in sys.argv)
