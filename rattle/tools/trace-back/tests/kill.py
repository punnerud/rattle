# SPDX-License-Identifier: Apache-2.0
"""Kills the host with SIGKILL at random moments, and checks each time that nothing was lost and nothing was done twice.

Run `RATTLE_BIN=... python3 tests/kill.py [ROUNDS] [SEED] [slow]`. Clients click, pay, and make and remove units, a developer
edits, and versions are swapped and taken back all the while, with a dump about every 0.2 s. After each kill, the host starts
again from its folder. With `slow`, one in ten of the host's writes, flushes and renames takes up to 1 s, as on a busy disk.
"""
import collections
import json
import os
from pathlib import Path
import random
import re
import sys
import threading
import time
import urllib.error

import test as loop

# It says when it starts and when it has ended, so that it can be seen what really happened.
SHOP = """#!/bin/sh
echo "start $1 $2" >> "$0.log"; sleep 0.0$(( $$ % 6 )); echo "end $1 $2" >> "$0.log"
"""
SLOW = """
import os, random, sys, time
import stat
def late(f):
    def g(*a, **k):  # but not what goes to the program through a pipe
        if random.random() < 0.1 and (isinstance(a[0], (str, os.PathLike)) or stat.S_ISREG(os.fstat(a[0]).st_mode)):
            time.sleep(random.random())
        return f(*a, **k)
    return g
os.write, os.fsync, os.replace, os.rename = map(late, (os.write, os.fsync, os.replace, os.rename))
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
import host
host.main()
"""
GONE = (OSError, urllib.error.URLError, ValueError)  # what a client sees when the host is killed


class Client(threading.Thread):
    """Knows what it was told, and the one thing that it asked and got no answer to."""

    def __init__(self, host, random, names):
        super().__init__()
        self.host, self.random, self.names = host, random, names
        self.clicks, self.paid, self.open = collections.Counter(), set(), None
        self.units, self.removed, self.error, self.longest = set(), set(), None, 0

    def run(self):
        try:
            while True:
                self.step()
                time.sleep(self.random.random() * 0.01)
        except GONE:
            pass
        except AssertionError as why:
            self.error = str(why)

    def ask(self, path, **body):
        self.open = (path, body)
        began = time.perf_counter()
        got = self.host.page(path, body)
        self.longest = max(self.longest, time.perf_counter() - began)
        assert "error" not in got, (path, body, got)
        self.open = None
        return got

    def step(self):
        what = self.random.random()
        free = sorted(self.units - self.paid)
        if what < 0.1 or not free:
            name = f"c{next(self.names)}"
            self.ask("/create", unit=name, argument=f"First {name}")
            self.units.add(name)
        elif what < 0.15:
            name = self.random.choice(free)
            self.ask("/remove", unit=name)
            self.units.discard(name)
            self.removed.add(name)
        elif what < 0.25:
            name = self.random.choice(free)
            self.ask("/event", unit=name, action="pay")
            self.paid.add(name)
        else:
            name = self.random.choice(free)
            self.ask("/event", unit=name, action="add-1")
            self.clicks[name] += 1


class Developer(threading.Thread):
    """Edits a number up, and knows the last one that was answered."""

    def __init__(self, host, session, number):
        super().__init__()
        self.host, self.session, self.number, self.open, self.error, self.longest = host, session, number, False, None, 0

    def tool(self):
        import tool
        return tool.Tool(self.host.folder, self.session)

    def run(self):
        attached = self.tool()
        line = "const EDIT: u64 = {};"
        try:
            if not self.session:
                attached.attach()
                self.session = attached.session
                attached.edit(loop.MAIN, "struct Shop;", line.format(0) + "\n\nstruct Shop;")
                self.number = 0
            while True:
                self.open, began = True, time.perf_counter()
                attached.edit(loop.MAIN, line.format(self.number), line.format(self.number + 1))
                self.longest = max(self.longest, time.perf_counter() - began)
                self.number, self.open = self.number + 1, False
                time.sleep(0.01)
        except GONE:
            pass
        except loop.build.Refused as why:
            if "the host ended" not in str(why) and "no program runs" not in str(why):
                self.error = str(why)

    def check(self, seen):
        if self.number is None:  # killed before the first edit was answered
            self.session = None
            return
        text = (self.tool().work / loop.MAIN).read_text()
        found = int(re.search(r"const EDIT: u64 = (\d+);", text)[1])
        assert found == self.number or self.open and found == self.number + 1, f"edit {self.number} was answered, and {found} is there"
        seen["edits with no answer that were made"] += found != self.number
        self.number = found


class Swapper(threading.Thread):
    def __init__(self, host, version, random):
        super().__init__()
        self.host, self.version, self.random, self.what, self.error = host, version, random, None, None

    def run(self):
        import tool
        try:
            attached = tool.Tool(self.host.folder)
            attached.attach()
            while True:
                status = attached.ask("status")
                action = "undo" if status["swap_open"] else "swap"
                more = {"version": str(self.version), "mode": self.random.choice(["live", "restart"])} if action == "swap" else {}
                number = attached.ask("ask", action=action, **more)["id"]
                self.what = more.get("mode", "undo")
                got = self.host.page("/decide", {"id": number, "yes": True})
                self.what = None
                if "error" in got and "pay" not in got["error"]:
                    raise AssertionError(got)
        except (*GONE, loop.build.Refused):
            pass
        except AssertionError as why:
            self.error = str(why)


def check(host, clients, seen, shop):
    """What the clients were told is what is there."""
    status = host.tool("status")
    assert "error" not in status, status
    for name in [d["id"] for d in host.page("/page", {})["doubts"]]:
        seen["payments in doubt"] += 1
        for _ in range(100):  # as a user: the page first, then a look at what happened, then the answer
            had_ended = next(d["has_ended"] for d in host.page("/page", {})["doubts"] if d["id"] == name)
            was_done = any(l.startswith(f"end {name} ") for l in shop.read_text().splitlines())
            time.sleep(0.05)  # what is still going on can end here
            got = host.page("/settle", {"id": name, "was_done": was_done, "had_ended": had_ended})
            if "still going on" not in got.get("error", ""):
                break
            assert not had_ended, got
            seen["answered while it was still going on"] += 1
        assert "error" not in got, got
    units = set()
    for client in clients:
        path, body = client.open or (None, {})
        name = body.get("unit")
        if client.open:
            seen["questions with no answer"] += 1
        for unit in sorted(client.units | ({name} if path == "/create" else set())):
            got = host.page("/page", {"unit": unit})
            is_there = got["unit"] == unit
            if unit == name and path in ("/create", "/remove"):  # it may have happened or not
                (client.units.add if is_there else client.units.discard)(unit)
                if not is_there:
                    client.removed.add(unit)
                    continue
            assert is_there, f"{unit} is lost"
            rows = {r["id"]: r for r in got["view"]["children"]}
            count = int(rows["line-1"]["children"][0]["text"].split()[0]) - 1
            extra = count - client.clicks[unit]
            assert extra == 0 or (extra == 1 and name == unit and path == "/event" and body["action"] == "add-1"), \
                f"{unit}: {client.clicks[unit]} clicks were answered, and {count} are there"
            client.clicks[unit] = count
            is_paid = "paid" in rows
            assert is_paid == (unit in client.paid) or (is_paid and name == unit and body.get("action") == "pay"), f"{unit}: paid is {is_paid}"
            if is_paid:
                client.paid.add(unit)
            units.add(unit)
        for unit in client.removed:
            assert host.page("/page", {"unit": unit})["unit"] != unit, f"{unit} came back"
        client.open = None
    return status


def main():
    is_slow = "slow" in sys.argv
    sys.argv = [a for a in sys.argv if a != "slow"]
    rounds, seed = [int(a) for a in (*sys.argv[1:], "30", str(random.randrange(10**6)))[:2]] if len(sys.argv) < 3 else map(int, sys.argv[1:3])
    print(f"seed {seed}", flush=True)
    chance, seen = random.Random(seed), collections.Counter()
    loop.Loop.setUpClass()
    host = loop.Loop.host
    try:
        host.tool("edit", start_over=True)
        host.edits(loop.MAIN, *loop.NAMES)
        host.tool("edit", file="shop/src/change.rs", new_text=(loop.HERE / "names/change.rs").read_text())
        built = host.tool("build")
        version = host.folder / "versions" / built["version"]
        host.stop()
        shop = loop.Loop.base / "pay.sh"
        shop.write_text(SHOP)
        shop.chmod(0o755)
        log = Path(f"{shop}.log")
        log.touch()
        host.options = ("--no-trial", "--outside", str(shop), "--dump-every", "0.2")
        if is_slow:
            host.python = ("-c", SLOW)
        host.start()
        names = iter(range(10**9))
        clients = [Client(host, random.Random(chance.random()), names) for _ in range(3)]
        developer = Developer(host, None, None)
        longest = [0, 0]
        for number in range(rounds):
            again = []
            for old in clients:
                new = Client(host, old.random, names)
                new.clicks, new.paid, new.units, new.removed = old.clicks, old.paid, old.units, old.removed
                again.append(new)
            clients, swapper = again, Swapper(host, version, random.Random(chance.random()))
            developer = Developer(host, developer.session, developer.number)
            for thread in (*clients, swapper, developer):
                thread.start()
            time.sleep(0.05 + chance.random() * 1.5)
            # Now and then it waits for something short, so that the kill hits it.
            aim, until = chance.choice(["any", "dump", "swap", "payment"]), time.monotonic() + 3
            hits = {"any": lambda: True, "dump": lambda: any(host.folder.glob("dump-*.new")), "swap": lambda: swapper.what,
                    "payment": lambda: log.read_text().count("start ") > log.read_text().count("end ")}
            while not hits[aim]() and time.monotonic() < until:
                pass
            host.process.kill()
            during = swapper.what
            host.kill()
            seen["during a dump"] += any(host.folder.glob("dump-*.new"))
            seen["during a payment"] += log.read_text().count("start ") > log.read_text().count("end ")
            seen[f"during a {during}" if during else "between swaps"] += 1
            for thread in (*clients, swapper, developer):
                thread.join(30)
                assert not thread.is_alive() and thread.error is None, thread.error
            began = time.monotonic()
            host.start()
            seen["longest start, ms"] = max(seen["longest start, ms"], round((time.monotonic() - began) * 1000))
            status = check(host, clients, seen, log)
            developer.check(seen)
            longest = [max(longest[0], *(c.longest for c in clients)), max(longest[1], developer.longest)]
            seen["swap still open after it"] += status["swap_open"]
        until = time.monotonic() + 180  # they wait in line
        while host.tool("status")["outside_actions_done"] < len(set().union(*(c.paid for c in clients))) and time.monotonic() < until:
            time.sleep(0.2)
        check(host, clients, seen, log)
        paid = collections.Counter(l.split()[3] for l in log.read_text().splitlines() if l.startswith("end "))
        wanted = set().union(*(c.paid for c in clients))
        assert set(paid) == wanted, (set(paid) ^ wanted)
        twice = {k: v for k, v in paid.items() if v > 1}
        assert not twice, f"paid twice: {twice}"
        history = [json.loads(l) for l in (host.folder / "history.jsonl").read_text().splitlines()]
        seen["swaps and undos"] = sum(h["what"] in ("swap", "undo") for h in history)
        seen["of them written to the history after a kill"] = sum("written" in h for h in history)
        print(f"{rounds} kills: {sum(sum(c.clicks.values()) for c in clients)} clicks and {len(wanted)} payments, each there once, "
              f"and {developer.number} edits, none lost. Longest answer to a client {longest[0] * 1000:.0f} ms, and to an edit {longest[1] * 1000:.0f} ms")
        for k, v in seen.items():
            print(f"  {k}: {v}")
    except AssertionError:
        import shutil
        kept = Path(os.environ.get("TMPDIR", "/tmp")) / "kill-failed"
        shutil.rmtree(kept, ignore_errors=True)
        shutil.copytree(host.folder, kept, ignore=lambda _, names: [n for n in names if n in ("socket", "library", "proved")])
        print(f"the folder is kept in {kept}")
        raise
    finally:
        loop.Loop.tearDownClass()


if __name__ == "__main__":
    main()
