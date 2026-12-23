# SPDX-License-Identifier: Apache-2.0
"""The program that the user has: its units, the way of each request, and how a new version takes over.

After hotswap/live/live.py: one writer for each unit, and each request keeps the version that it started with.
The steps and the read barrier are those of rattle/docs/HOTSWAP.md.
"""
from collections import deque
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import threading
import time

from journal import Journal, Outside
from shadow import Shadow
from worker import Died, Pair, Refused, Side, quoted

INPUTS = 64  # for one unit, before its snapshot is taken again
INPUT_BYTES = 4 << 20  # for all units
JOURNAL_BYTES = 4 << 20  # before the next dump
JOURNAL_TIME = 60  # seconds, if there was input
ARGUMENT = 4096


class Unit:
    __slots__ = ("lock", "side", "rest", "saved", "inputs", "size", "n", "is_gone")

    def __init__(self, side):
        self.lock, self.side, self.rest = threading.Lock(), side, None
        self.saved, self.inputs, self.size = None, [], 0
        self.n, self.is_gone = 0, False  # `n` is its last record in the journal


class Busy(Exception):
    """Not now, and it will be later."""


class Gate:
    """Requests pass while it's open. `shut` waits for those inside."""

    def __init__(self):
        self.changed, self.inside, self.is_shut = threading.Condition(), 0, False

    @contextmanager
    def passing(self):
        with self.changed:
            self.changed.wait_for(lambda: not self.is_shut)
            self.inside += 1
        try:
            yield
        finally:
            with self.changed:
                self.inside -= 1
                self.changed.notify_all()

    @contextmanager
    def shut(self, timeout=10):
        with self.changed:
            self.is_shut = True
            is_empty = self.changed.wait_for(lambda: self.inside == 0, timeout)
        try:
            if not is_empty:
                raise Refused("a request didn't end, so this isn't a safe point")
            yield
        finally:
            with self.changed:
                self.is_shut = False
                self.changed.notify_all()


def read_dump(path, shape):
    """What a host wrote at its end before there was a journal."""
    head, _, body = Path(path).read_bytes().partition(b"\n")
    try:
        head = json.loads(head)
        is_whole = head["bytes"] == len(body) and head["sha256"] == hashlib.sha256(body).hexdigest()
    except (ValueError, KeyError, TypeError):
        is_whole = False
    if not is_whole:
        raise Refused("the dump is damaged")
    if head["shape"] != shape:
        raise Refused("the dump has another shape")
    return body.decode()


def split(raw):
    """The state of each unit in a dump, as it was written. None if they have counted pointers, whose numbers run on."""
    if '{"id":' in raw:
        return None
    out, at, decoder = {}, 1, json.JSONDecoder()
    while raw[at] != "]":
        key, at = decoder.raw_decode(raw, at + 1 + (raw[at] == ","))
        end = decoder.raw_decode(raw, at + 1)[1]
        out[key], at = raw[at + 1:end], end + 1
    return out


def replay(worker, key, saved, inputs):
    """What it asks for outside has been done, or never will be."""
    worker.ask("put", key, saved)
    for clock, action, argument in inputs:
        try:
            worker.ask("event", key, str(clock), action, quoted(argument))
        except Refused:
            pass


class Live:
    def __init__(self, folder, first, find=None, perform=lambda name, action, handle: None):
        """Goes on from the folder's journal, if it has one. `find` gives the folder of a version by its name.

        Otherwise `first()` gives the version to start, and a state to load or None. `perform` acts outside.
        """
        self.folder, self.units = Path(folder), {}
        self.gate, self.control = Gate(), threading.RLock()
        self.making = threading.Lock()  # a unit is made wholly before another version takes over, or wholly after
        self.pair = None  # the step that can still be undone
        self.stuck, self.shadows, self.clock = {}, {}, 0
        self.input_bytes, self.count = 0, threading.Lock()
        self.changes, self.is_closed, self.trouble = 0, False, None
        self.longest, self.recent = None, deque(maxlen=1000)
        self.journal = Journal(folder)
        found = self.journal.read()
        self.outside = Outside(folder, perform, self.journal)
        self.recovered = None  # or the swaps, undos and keeps since the last dump
        if found:
            self._recover(*found, find)
        else:
            version, state = first()
            self.active = Side(version).start()
            if state is None:
                self.active.worker.ask("start")
            else:
                self.active.worker.ask("load", state, timeout=120)
            for key in self.active.worker.ask("units", timeout=60):
                self.units[key] = Unit(self.active)
                self.save(key, self.units[key])
        self.dump()
        self.outside.start()
        threading.Thread(target=self._dump_now_and_then, daemon=True).start()

    # Going on after a stop or a kill

    def dump(self):
        """Writes the snapshots and the inputs since. No request waits for a program or the disk meanwhile."""
        with self.control:
            pending, n = self.journal.rotate(lambda: (dict(self.outside.pending), self.journal.n))
            self.dumped = time.monotonic()

            def lines():
                for key, unit in list(self.units.items()):
                    with unit.lock:
                        if unit.is_gone:
                            continue
                        line = [key, unit.n, unit.side.version, unit.saved, unit.rest, list(unit.inputs)]
                    yield line

            pair = self.pair and [self.pair.old.version, self.pair.new.version]
            self.journal.write_dump(lambda: {"active": self.active.version, "pair": pair, "n": n, "clock": self.clock,
                                             "outside": pending}, lines())

    def _dump_now_and_then(self):
        while not self.is_closed:
            time.sleep(min(1, JOURNAL_TIME))
            try:
                self.journal.sync()
                size = self.journal.size
                if size > JOURNAL_BYTES or size and time.monotonic() - self.dumped > JOURNAL_TIME:
                    self.dump()
                self.trouble = None
            except (OSError, ValueError, TypeError) as why:
                if not self.is_closed:
                    self.trouble = f"the state can't be saved now: {why}"

    def _recover(self, head, units, records, find):
        sides = {}

        def side(name):
            if name not in sides:
                sides[name] = Side(find(name)).start()
            return sides[name]

        self.recovered, self.clock = [], head["clock"]
        self.active = side(head["active"])
        if head["pair"]:
            self.pair = Pair(*map(side, head["pair"]))
        self.outside.restore(head["outside"])
        for key, n, version, saved, rest, inputs in units:
            unit = self.units[key] = Unit(side(version))
            unit.n, unit.rest = n, rest
            replay(unit.side.worker, key, saved, inputs)
            unit.saved = saved
            for made in inputs:
                self.remember(unit, tuple(made))
        removed = {r[2]: r[0] for r in records if r[1] == "remove"}
        for n, kind, *rest in records:
            if kind in ("input", "create", "remove"):
                self._repeat(n, kind, *rest, removed, side)
                continue
            self.recovered.append((n, kind, *rest))
            if kind == "swap":
                self.pair = Pair(self.active, side(rest[0]))
                self.active = self.pair.new
            elif kind == "undo":
                self.active = self.pair.old
            else:  # all units had gone over by then
                for key, unit in self.units.items():
                    if unit.side is not self.active:
                        self.move(key, unit, self.active)
                self.pair = None
        if self.pair:
            self.migrate()
            self.end_undo()
        for one in sides.values():
            if one is not self.active and not any(u.side is one for u in self.units.values()):
                one.stop()

    def _repeat(self, n, kind, key, version, clock, action, argument, outside, removed, side):
        self.outside.add(n, key, outside)
        self.clock = max(self.clock, clock)
        unit = self.units.get(key)
        if unit is None and kind != "create":
            if removed.get(key, 0) >= n:
                return  # it was gone before the dump came to it
            raise Refused(f"the journal has input for {key}, which isn't there")
        if unit and n <= unit.n:
            return
        to = side(version)
        if kind == "create":
            to.worker.ask("create", key, str(clock), quoted(argument))
            unit = self.units[key] = Unit(to)
            self.save(key, unit)
        else:
            if unit.side is not to:
                self.move(key, unit, to)
            words = ("close", key, str(clock), quoted(argument)) if kind == "remove" else ("event", key, str(clock), action, quoted(argument))
            try:
                answer = to.worker.ask(*words)
            except Refused:
                answer = {"outside": []}
            if answer["outside"] != outside:
                raise Refused(f"{key} gives another result than it did before the stop, so the program isn't only its state and input")
            if kind == "remove":
                self.forget(key, unit)
            else:
                self.remember(unit, (clock, action, argument))
        unit.n = n

    # Requests

    def save(self, key, unit):
        """Takes the unit's snapshot, which the inputs since are counted from. Its lock is held."""
        self.set_saved(unit, unit.side.worker.ask_raw("get", key))

    def set_saved(self, unit, text):
        unit.saved = text
        with self.count:
            self.input_bytes -= unit.size
        unit.inputs, unit.size = [], 0

    def remember(self, unit, made):
        size = 100 + len(made[1]) + len(made[2])
        unit.inputs.append(made)
        unit.size += size
        with self.count:
            self.input_bytes += size

    def forget(self, key, unit):
        unit.is_gone = True
        del self.units[key]
        self.stuck.pop(key, None)
        with self.count:
            self.input_bytes -= unit.size

    def tick(self):
        self.clock = max(self.clock + 1, time.time_ns() // 1_000_000)
        return self.clock

    def check_input(self, key, action, argument):
        if len(argument.encode()) > ARGUMENT or len(action + key) > 200 or any(ord(c) < 32 for c in action + key) or not key:
            raise Refused("too long, or no such action")

    @contextmanager
    def unit(self, key):
        """A unit at a safe point, on the active version if its state can go there."""
        began = time.perf_counter()
        with self.gate.passing():
            if self.is_closed:
                raise Refused("the program is being stopped")
            unit = self.units.get(key)
            if unit is None:
                raise Refused("no such unit")
            with unit.lock:
                if unit.is_gone:
                    raise Refused("no such unit")
                if unit.side is not self.active:
                    try:
                        self.move(key, unit, self.active)
                        self.stuck.pop(key, None)
                    except Refused as why:  # it stays with the version that can hold it
                        self.stuck[key] = str(why)
                yield unit
        spent = time.perf_counter() - began
        self.recent.append(spent)
        self.longest = max(self.longest or 0, spent)

    def event(self, key, action, argument):
        with self.healing("that action, and was started again without it"):
            self._event(key, action, argument)

    def _event(self, key, action, argument):
        self.check_input(key, action, argument)
        with self.unit(key) as unit:
            clock = self.tick()
            for shadow in list(self.shadows.values()):
                shadow.feed(key, unit, (clock, action, argument))
            try:
                answer = unit.side.worker.ask("event", key, str(clock), action, quoted(argument))
                refused = None
            except Refused as why:
                answer, refused = {"outside": []}, why
            self.write_down("input", key, unit, clock, action, argument, answer["outside"])
            self.remember(unit, (clock, action, argument))
            if len(unit.inputs) > INPUTS or self.input_bytes > INPUT_BYTES:
                self.save(key, unit)
            self.changes += 1
            if refused:
                raise refused

    def write_down(self, kind, key, unit, clock, action, argument, outside):
        """From here on it has happened, also if the host is killed. What it wants outside goes there after this."""
        try:
            unit.n = self.journal.append([kind, key, unit.side.version, clock, action, argument, outside],
                                         lambda n: self.outside.add(n, key, outside))
        except Refused:
            if kind == "create":
                unit.side.worker.ask("remove", key)
            else:
                replay(unit.side.worker, key, unit.saved, unit.inputs)
            raise

    def create(self, key, argument):
        self.check_input(key, "create", argument)
        with self.healing("making that"), self.gate.passing(), self.making:
            if self.is_closed or key in self.units:
                raise Refused("there is one with that name" if key in self.units else "the program is being stopped")
            clock, unit = self.tick(), Unit(self.active)
            unit.side.worker.ask("create", key, str(clock), quoted(argument))
            self.save(key, unit)
            self.write_down("create", key, unit, clock, "create", argument, [])
            self.units[key] = unit
            self.changes += 1
            for shadow in list(self.shadows.values()):
                shadow.feed_life("create", key, clock, argument)

    def remove(self, key, argument=""):
        self.check_input(key, "remove", argument)
        with self.healing("removing that"), self.unit(key) as unit:
            clock = self.tick()
            answer = unit.side.worker.ask("close", key, str(clock), quoted(argument))
            self.write_down("remove", key, unit, clock, "remove", argument, answer["outside"])
            self.forget(key, unit)
            self.changes += 1
            for shadow in list(self.shadows.values()):
                shadow.feed_life("close", key, clock, argument)

    @contextmanager
    def healing(self, what):
        try:
            yield
        except Died as why:
            self.heal()
            raise Refused(f"the program failed on {what}: {why}")

    def heal(self):
        """Starts a version that ended again, from the snapshots and the inputs since."""
        with self.control, self.gate.shut():
            sides = {id(u.side): u.side for u in self.units.values()} | {id(self.active): self.active}
            for side in sides.values():
                if side.worker and side.worker.process.poll() is None:
                    continue
                side.start()
                for key, unit in list(self.units.items()):
                    if unit.side is side:
                        replay(side.worker, key, unit.saved, unit.inputs)

    def view(self, key):
        with self.healing("showing this unit"), self.unit(key) as unit:
            return unit.side.version, unit.side.worker.ask("view", key)

    def state(self, key):
        with self.healing("reading this unit"), self.unit(key) as unit:
            return unit.side.worker.ask("get", key)

    # Taking over

    def convert(self, unit, text, to):
        """The state for a version of the pair, checked, with what it leaves behind."""
        if to is self.pair.new:
            return self.pair.forward(text)
        return self.pair.inverse(text, unit.rest), None

    def move(self, key, unit, to):
        text = unit.side.worker.ask_raw("get", key)
        state, rest = self.convert(unit, text, to)
        to.worker.ask("put", key, state)
        unit.side.worker.ask("remove", key)
        unit.side, unit.rest = to, rest
        self.set_saved(unit, state)

    def migrate(self):
        """Moves the units that no request has moved, one at a time."""
        for key, unit in list(self.units.items()):
            with unit.lock:
                if unit.side is not self.active and not unit.is_gone:
                    try:
                        self.move(key, unit, self.active)
                    except (Died, Refused) as why:
                        self.stuck[key] = str(why)
        if self.stuck:
            self.heal()
        else:
            for side in (self.pair.old, self.pair.new):
                if side is not self.active:
                    side.stop()  # no request and no unit is left there, and no pointer leads into another process

    def try_all(self, convert):
        """Whether each unit's state can go over. Nothing moves."""
        wrong = {}
        for key, unit in list(self.units.items()):
            with unit.lock:
                if unit.is_gone:
                    continue
                try:
                    convert(unit, unit.side.worker.ask_raw("get", key))
                except Refused as why:
                    wrong[key] = str(why)
        if wrong:
            some = "; ".join(f"{k}: {w}" for k, w in list(wrong.items())[:5])
            raise Refused(f"{len(wrong)} of {len(self.units)} units can't go over, and nothing was changed. {some}")

    def begin(self, version):
        if self.pair:
            raise Refused("the last swap is still open: `keep` or `undo` it first")
        new = Side(version)
        if new.version == self.active.version:
            raise Refused("that version is running already")
        try:
            return Pair(self.active, new.start())
        except (Died, Refused):
            new.stop()
            raise

    def end_shadow(self, why, name=None):
        """The comparison of that name, or all of them."""
        for one in [name] if name else list(self.shadows):
            shadow = self.shadows.pop(one, None)
            if shadow:
                shadow.drop(why)

    def begin_shadow(self, name, version, when_dropped=lambda: None):
        """A comparison with the running version. An earlier swap may still be open, but all units have to have gone over."""
        with self.control:
            if any(unit.side is not self.active for unit in list(self.units.values())):
                raise Busy("units are still going over to the running version")
            self.shadows[name] = Shadow(self, version, name, when_dropped)
            return self.shadows[name]

    def swap(self, version, facts=None):
        """Takes a new version into use while requests go on. `facts` go with it into the journal."""
        with self.control:
            pair = self.begin(version)
            try:
                self.try_all(lambda unit, text: pair.forward(text))
                self.end_shadow("another version took over")
                with self.making:
                    n = self.journal.append(["swap", pair.new.version, {**(facts or {}), "before": pair.old.version, "pair": pair.describe()}])
                    self.stuck, self.longest = {}, None
                    self.pair, self.active = pair, pair.new
            except (Died, Refused):
                pair.new.stop()
                raise
            self.migrate()
            return {"longest_request_s": self.longest, "stuck": dict(self.stuck), "pair": pair.describe(), "n": n}

    def undo(self, facts=None):
        with self.control:
            if not self.pair:
                raise Refused("no swap is open")
            old = self.pair.old.start()
            self.try_all(lambda unit, text: self.pair.inverse(text, unit.rest) if unit.side is self.pair.new else None)
            self.end_shadow("the old version was taken back")
            with self.making:
                n = self.journal.append(["undo", old.version, {**(facts or {}), "before": self.pair.new.version}])
                self.stuck, self.longest = {}, None
                self.active = old
            self.migrate()
            if self.end_undo():
                self.journal.append(["undone", old.version, {}])
            return {"longest_request_s": self.longest, "stuck": dict(self.stuck), "n": n}

    def end_undo(self):
        if self.pair and self.active is self.pair.old and not self.stuck:
            self.pair = None
            return True
        return False

    def keep(self, facts=None):
        with self.control:
            if not self.pair or self.stuck:
                raise Refused("no swap is open" if not self.pair else "some units are still on the old version")
            n = self.journal.append(["keep", self.active.version, facts or {}])
            self.pair = None
            for unit in list(self.units.values()):
                with unit.lock:
                    unit.rest = None
            return n

    def restart(self, version, facts=None):
        """Stops at a safe point, dumps the state, starts the new version and loads it there.

        The dump stays in memory. The journal has the state on the disk already, and a write can wait a second for the
        disk while all requests wait here.

        The old process waits, unused, until the new one has loaded and answered. If that fails it goes on.
        """
        with self.control:
            pair = self.begin(version)
            try:
                began = time.perf_counter()
                with self.gate.shut():
                    raw = self.active.worker.ask_raw("dump", timeout=120)
                    states, rests = split(raw), {}
                    if states is None:
                        states = {key: self.active.worker.ask_raw("get", key) for key in self.units}
                    if not pair.is_identity:
                        for key in self.units:
                            states[key], rests[key] = pair.forward(states[key])
                        raw = "[" + ",".join(f"[{quoted(k)},{v}]" for k, v in states.items()) + "]"
                    pair.new.worker.ask("load", raw, timeout=120)
                    if pair.new.worker.ask_raw("dump", timeout=120) != raw:
                        raise Refused("the new version doesn't write back the state that it loaded")
                    if self.units:
                        pair.new.worker.ask("view", next(iter(self.units)))
                    self.end_shadow("another version took over")
                    n = self.journal.append(["swap", pair.new.version, {**(facts or {}), "before": pair.old.version, "pair": pair.describe()}])
                    self.pair, self.active, self.stuck = pair, pair.new, {}
                    for key, unit in self.units.items():
                        unit.side, unit.rest = pair.new, rests.get(key)
                        self.set_saved(unit, states[key])
                    down = time.perf_counter() - began
            except (Died, Refused, OSError):
                pair.new.stop()
                raise
            pair.old.stop()
            return {"down_s": down, "stuck": {}, "pair": pair.describe(), "n": n}

    def close(self):
        """Dumps the state for the next start, and ends."""
        with self.control, self.gate.shut():
            self.end_shadow("the program was stopped")
            self.is_closed = True
            self.outside.stop()  # what hasn't begun is in the dump
            self.dump()
            self.journal.close()
            for side in ({id(u.side): u.side for u in self.units.values()} | {id(self.active): self.active}).values():
                side.stop()
