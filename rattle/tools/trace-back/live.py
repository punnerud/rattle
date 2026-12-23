# SPDX-License-Identifier: Apache-2.0
"""The program that the user has: its units, the way of each request, and how a new version takes over.

After hotswap/live/live.py: one writer for each unit, and each request keeps the version that it started with.
The steps and the read barrier are those of rattle/docs/HOTSWAP.md.
"""
from collections import deque
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import queue
import threading
import time

from worker import Died, Pair, Refused, Side, quoted

INPUTS = 64  # for one unit, before its snapshot is taken again
INPUT_BYTES = 4 << 20  # for all units
ARGUMENT = 4096


class Unit:
    __slots__ = ("lock", "side", "rest", "saved", "inputs", "size")

    def __init__(self, side):
        self.lock, self.side, self.rest = threading.Lock(), side, None
        self.saved, self.inputs, self.size = None, [], 0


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


def write_private(path, data):
    """A new file that only its owner can read, checked, and then renamed."""
    new = Path(f"{path}.new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if new.read_bytes() != data:
        raise Refused("the dump isn't on the disk as it was written")
    new.replace(path)


def write_dump(path, side, state):
    body = state.encode()
    head = {"format": "trace-back.dump/1", "version": side.version, "shape": side.shape,
            "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    write_private(path, json.dumps(head).encode() + b"\n" + body)


def read_dump(path, shape):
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
    def __init__(self, folder, version, state=None):
        """`state` is a dump to start from."""
        self.folder, self.active = Path(folder), Side(version).start()
        if state is None:
            self.active.worker.ask("start")
        else:
            self.active.worker.ask("load", state, timeout=120)
        self.gate, self.control = Gate(), threading.RLock()
        self.pair = None  # the step that can still be undone
        self.stuck, self.shadow, self.clock = {}, None, 0
        self.input_bytes, self.count = 0, threading.Lock()
        self.changes = 0
        self.longest, self.recent = None, deque(maxlen=1000)
        self.outside, self.done_outside = queue.Queue(), 0
        self.units = {}
        for key in self.active.worker.ask("units", timeout=60):
            self.units[key] = Unit(self.active)
            self.save(key, self.units[key])
        threading.Thread(target=self._go_outside, daemon=True).start()

    # The outside world. This is the only place that acts on it, and only the live program's requests come here.

    def _go_outside(self):
        while True:
            unit, text = self.outside.get()
            with open(os.open(self.folder / "outside.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as f:
                f.write(json.dumps({"unit": unit, "action": text}) + "\n")
            self.done_outside += 1
            self.outside.task_done()

    # Requests

    def save(self, key, unit):
        """Takes the unit's snapshot, which the inputs since are counted from. Its lock is held."""
        self.set_saved(unit, unit.side.worker.ask_raw("get", key))

    def set_saved(self, unit, text):
        unit.saved = text
        with self.count:
            self.input_bytes -= unit.size
        unit.inputs, unit.size = [], 0

    @contextmanager
    def unit(self, key):
        """A unit at a safe point, on the active version if its state can go there."""
        began = time.perf_counter()
        with self.gate.passing():
            unit = self.units.get(key)
            if unit is None:
                raise Refused("no such unit")
            with unit.lock:
                if unit.side is not self.active:
                    try:
                        self.move(key, unit)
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
        if len(argument.encode()) > ARGUMENT or len(action) > 200 or set(action + key) & set("\t\n"):
            raise Refused("too long, or no such action")
        with self.unit(key) as unit:
            self.clock = max(self.clock + 1, time.time_ns() // 1_000_000)
            made = (self.clock, action, argument)
            words = ("event", key, str(self.clock), action, quoted(argument))
            shadow = self.shadow
            if shadow:
                shadow.feed(key, unit, made)
            try:
                answer = unit.side.worker.ask(*words)
                refused = None
            except Refused as why:
                answer, refused = {"outside": []}, why
            for text in answer["outside"]:
                self.outside.put((key, text))
            size = 100 + len(action) + len(argument)
            unit.inputs.append(made)
            unit.size += size
            with self.count:
                self.input_bytes += size
            if len(unit.inputs) > INPUTS or self.input_bytes > INPUT_BYTES:
                self.save(key, unit)
            self.changes += 1
            if refused:
                raise refused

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
                for key, unit in self.units.items():
                    if unit.side is side:
                        replay(side.worker, key, unit.saved, unit.inputs)

    def view(self, key):
        with self.healing("showing this unit"), self.unit(key) as unit:
            return unit.side.version, unit.side.worker.ask("view", key)

    def state(self, key):
        with self.healing("reading this unit"), self.unit(key) as unit:
            return unit.side.worker.ask("get", key)

    # Taking over

    def convert(self, unit, text):
        """The state for the active version, checked, with what it leaves behind."""
        if self.active is self.pair.new:
            return self.pair.forward(text)
        return self.pair.inverse(text, unit.rest), None

    def move(self, key, unit):
        text = unit.side.worker.ask_raw("get", key)
        state, rest = self.convert(unit, text)
        self.active.worker.ask("put", key, state)
        unit.side.worker.ask("remove", key)
        unit.side, unit.rest = self.active, rest
        self.set_saved(unit, state)

    def migrate(self):
        """Moves the units that no request has moved, one at a time."""
        for key, unit in self.units.items():
            with unit.lock:
                if unit.side is not self.active:
                    try:
                        self.move(key, unit)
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
        for key, unit in self.units.items():
            with unit.lock:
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
        try:
            return Pair(self.active, new.start())
        except (Died, Refused):
            new.stop()
            raise

    def end_shadow(self, why):
        if self.shadow:
            self.shadow.drop(why)
            self.shadow = None

    def swap(self, version):
        """Takes a new version into use while requests go on."""
        with self.control:
            pair = self.begin(version)
            try:
                self.try_all(lambda unit, text: pair.forward(text))
            except (Died, Refused):
                pair.new.stop()
                raise
            self.end_shadow("another version took over")
            self.stuck, self.longest = {}, None
            self.pair, self.active = pair, pair.new
            self.migrate()
            return {"longest_request_s": self.longest, "stuck": dict(self.stuck), "pair": pair.describe()}

    def undo(self):
        with self.control:
            if not self.pair:
                raise Refused("no swap is open")
            old = self.pair.old.start()
            self.try_all(lambda unit, text: self.pair.inverse(text, unit.rest) if unit.side is self.pair.new else None)
            self.end_shadow("the old version was taken back")
            self.stuck, self.longest = {}, None
            self.active = old
            self.migrate()
            if not self.stuck:
                self.pair = None
            return {"longest_request_s": self.longest, "stuck": dict(self.stuck)}

    def keep(self):
        with self.control:
            if not self.pair or self.stuck:
                raise Refused("no swap is open" if not self.pair else "some units are still on the old version")
            self.pair = None
            for unit in self.units.values():
                with unit.lock:
                    unit.rest = None

    def restart(self, version, keep_dump=False):
        """Stops at a safe point, dumps the state, starts the new version and loads it there.

        The old process waits, unused, until the new one has loaded and answered. If that fails it goes on.
        """
        with self.control:
            pair = self.begin(version)
            path = self.folder / "state.dump"
            try:
                began = time.perf_counter()
                with self.gate.shut():
                    raw = self.active.worker.ask_raw("dump", timeout=120)
                    write_dump(path, self.active, raw)
                    raw, rests = read_dump(path, self.active.shape), {}
                    states = split(raw)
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
                    self.pair, self.active, self.stuck = pair, pair.new, {}
                    for key, unit in self.units.items():
                        unit.side, unit.rest = pair.new, rests.get(key)
                        self.set_saved(unit, states[key])
                    down = time.perf_counter() - began
            except (Died, Refused, OSError):
                pair.new.stop()
                path.unlink(missing_ok=True)
                raise
            pair.old.stop()
            if not keep_dump:
                path.unlink(missing_ok=True)
            return {"down_s": down, "stuck": {}, "pair": pair.describe()}

    def close(self):
        """Dumps the state for the next start, and ends."""
        with self.control:
            if self.stuck:
                raise Refused("some units are on another version than the rest, so there is no one state to dump")
            with self.gate.shut():
                write_dump(self.folder / "state.dump", self.active, self.active.worker.ask_raw("dump", timeout=120))
                self.outside.join()
                self.active.stop()

