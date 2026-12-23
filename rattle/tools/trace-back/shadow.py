# SPDX-License-Identifier: Apache-2.0
"""A new version beside the running one, on the same input. Neither process here is the user's program.

It starts from the snapshots, repeats the inputs since, and then follows the live input. A second process of the
old version gets the same, so the live one is never asked and never waits. What either wants outside is compared.
"""
from collections import Counter, deque
import json
from pathlib import Path
import queue
import threading

from probe import MARK, Calls
from worker import Died, Pair, Refused, Side, Worker, hidden_view, private_words, quoted
import source

WAITING = 1000  # inputs that may wait before it is dropped
MEMORY = 512 << 20
OTHER_SHAPE = "the data's shape is another one, so it begins again from the running program's data"
STEP = 2.0  # seconds for one answer


def flat(element, out=None):
    out = {} if out is None else out
    name = element["id"]
    while name in out:
        name += "'"
    out[name] = {k: element[k] for k in ("kind", "text", "action")}
    for child in element["children"]:
        flat(child, out)
    return out


def differences(old, new, path=""):
    """[(where, old, new)] of two JSON values."""
    if isinstance(old, dict) and isinstance(new, dict) and old.keys() == new.keys():
        return [d for k in old for d in differences(old[k], new[k], f"{path}.{k}" if path else k)]
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [d for i, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, f"{path}[{i}]")]
    return [] if old == new else [(path, old, new)]


class Shadow:
    def __init__(self, live, version, session, when_dropped=lambda: None, first_units=100):
        self.session, self.version, self.when_dropped = session, Path(version).name, when_dropped
        self.pair = Pair(Side(live.active.folder).start(), Side(version).start())
        self.queue, self.known, self.status = queue.Queue(WAITING), set(), "running"
        self.arrived = set()  # of the known ones, those that aren't still in the queue
        self.inputs = self.different = 0
        self.found, self.first, self.words = deque(maxlen=500), None, set()
        self.trail, self.counts = {}, {}
        self.lock = threading.Lock()  # one question to both, or a view for the page
        busy = sorted(list(live.units.items()), key=lambda u: -len(u[1].inputs))[:first_units]
        for key, unit in busy:
            with unit.lock:
                if not unit.is_gone:
                    self.known.add(key)
                    self.queue.put_nowait(("unit", key, unit.saved, list(unit.inputs)))
        self.queue.put_nowait(("caught up",))
        self.caught_up = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def feed(self, key, unit, made):
        """From the live program, with the unit's lock held. It must not wait."""
        try:
            if key not in self.known:
                self.known.add(key)
                self.queue.put_nowait(("unit", key, unit.saved, list(unit.inputs)))
            self.queue.put_nowait(("input", key, made))
        except queue.Full:
            self.drop("it fell behind the live program")

    def feed_life(self, kind, key, clock, argument):
        """A unit was made or removed."""
        if kind == "create" or key in self.known:
            self.known.add(key) if kind == "create" else self.known.discard(key)
            try:
                self.queue.put_nowait((kind, key, clock, argument))
            except queue.Full:
                self.drop("it fell behind the live program")

    def drop(self, why):
        if self.status == "running":
            self.status = f"dropped: {why}"
            self.caught_up.set()
            self.pair.old.stop()
            self.pair.new.stop()
            self.when_dropped()

    def replace(self, version):
        """Goes over to another new version, with the data that the new side has. Gives why it can't, or None.

        It's done in its turn between two inputs, and the live program isn't asked. Later inputs wait meanwhile.
        """
        done, answer = threading.Event(), []
        try:
            self.queue.put_nowait(("replace", version, answer, done))
        except queue.Full:
            self.drop("it fell behind the live program")
        while not done.wait(0.1):
            if self.status != "running":
                return self.status
        return answer[0]

    def go_over(self, version):
        new, before = Side(version), self.pair.new
        try:
            pair = Pair(self.pair.old, new.start())
            if new.shape != before.shape or pair.is_identity != self.pair.is_identity:
                new.stop()
                return OTHER_SHAPE
            states = {key: before.worker.ask_raw("get", key, timeout=STEP) for key in self.arrived}
            for key, state in states.items():
                new.worker.ask("put", key, state, timeout=STEP)
                new.worker.ask("view", key, timeout=STEP)
        except (Died, Refused) as why:
            new.stop()
            return str(why)
        before.stop()
        self.pair, self.version, self.first, self.trail = pair, new.version, None, {}
        for key, state in states.items():
            self.trail[key] = (self.pair.old.worker.ask_raw("get", key, timeout=STEP), [], state)
        return None

    def _run(self):
        try:
            while self.status == "running":
                kind, *rest = self.queue.get()
                if kind == "caught up":
                    self.caught_up.set()
                    continue
                if kind == "replace":
                    version, answer, done = rest
                    with self.lock:
                        answer.append(self.go_over(version))
                    done.set()
                    continue
                with self.lock:
                    if kind == "unit":
                        key, saved, inputs = rest
                        self.pair.old.worker.ask("put", key, saved, timeout=STEP)
                        self.pair.new.worker.ask("put", key, self.pair.forward(saved)[0], timeout=STEP)
                        self.arrived.add(key)
                        self.remember(key, saved, [])
                        self.compare(key, None)
                        for made in inputs:
                            self.step(key, made)
                    elif kind in ("create", "close"):
                        self.life(kind, *rest)
                    else:
                        self.step(*rest)
                if self.inputs % 50 == 1:
                    for side in (self.pair.old, self.pair.new):
                        if side.worker.memory() > MEMORY:
                            raise Died("it uses too much memory")
        except (Died, Refused) as why:
            self.drop(str(why))
        except (AttributeError, ValueError, OSError):  # it was dropped while it worked
            self.drop("it was ended")

    def remember(self, key, saved, inputs):
        """Enough to repeat the first difference with the calls recorded."""
        if self.first is None:
            self.trail[key] = (saved, inputs, None)

    def step(self, key, made):
        self.inputs += 1
        if self.first is None:
            self.trail[key][1].append(made)
            if len(self.trail[key][1]) > 1000:
                state = self.pair.old.worker.ask_raw("get", key, timeout=STEP)
                self.trail[key] = (state, [], self.pair.new.worker.ask_raw("get", key, timeout=STEP))
        clock, action, argument = made
        answers = []
        for side in (self.pair.old, self.pair.new):
            try:
                answers.append(side.worker.ask("event", key, str(clock), action, quoted(argument), timeout=STEP))
            except Refused as why:
                answers.append({"refused": str(why)})
        self.compare(key, made, *answers)

    def life(self, kind, key, clock, argument):
        self.inputs += 1
        sides, answers = (self.pair.old, self.pair.new), []
        for side in sides:
            try:
                answers.append(side.worker.ask(kind, key, str(clock), quoted(argument), timeout=STEP))
            except Refused as why:
                answers.append({"refused": str(why)})
        made = (clock, kind, argument)
        if kind == "create" and all("refused" not in a for a in answers):
            self.arrived.add(key)
            self.remember(key, self.pair.old.worker.ask_raw("get", key, timeout=STEP), [])
            return self.compare(key, made, *answers)
        if answers[0] != answers[1]:
            self.different += 1
            self.found.append({"unit": key, "after": {"clock": clock, "action": kind, "argument": argument},
                               "differences": [{"in": "answer", "old": answers[0], "new": answers[1]}]})
        self.trail.pop(key, None)
        self.arrived.discard(key)
        self.known.discard(key)  # if only one has it, it comes back from the live program at its next input
        for side in sides:
            try:
                side.worker.ask("remove", key, timeout=STEP)
            except Refused:
                pass

    def compare(self, key, made, old=None, new=None):
        out = [{"in": "outside" if old.keys() == new.keys() == {"outside"} else "answer", "old": old, "new": new}] if old != new else []
        views = [side.worker.ask("view", key, timeout=STEP) for side in (self.pair.old, self.pair.new)]
        a, b = map(flat, views)
        for name in [*a, *(n for n in b if n not in a)]:
            if a.get(name) != b.get(name):
                out.append({"in": "view", "element": name, "old": a.get(name), "new": b.get(name)})
        before = self.pair.old.worker.ask_raw("get", key, timeout=STEP)
        after = self.pair.new.worker.ask_raw("get", key, timeout=STEP)
        words = private_words(json.loads(before)) | private_words(json.loads(after))
        if made and made[2]:
            words |= private_words({"private": made[2]})  # nobody says whether a typed text is private
        if self.pair.is_identity:
            back = after
        else:
            back = self.pair.new.worker.ask_raw("inverse", after, self.pair.new.worker.ask("forward", before)["rest"])
        for where, x, y in differences(json.loads(before), json.loads(back)):
            out.append({"in": "state", "field": where, "old": x, "new": y})
        if out:
            self.different += 1
            self.words |= words if len(self.words) < 10000 else set()
            at = {"unit": key, "after": None if made is None else {"clock": made[0], "action": made[1], "argument": made[2]}}
            hidden = [flat(hidden_view(side.worker, key, text, view)) for side, text, view in
                      zip((self.pair.old, self.pair.new), (before, after), views)]
            for d in out:
                self.counts.setdefault(key, Counter())[d.get("element") or d.get("field") or d["in"]] += 1
                if d["in"] == "view":
                    d["hidden"] = [h.get(d["element"]) for h in hidden]
            self.found.append({**at, "differences": out[:30]})
            if self.first is None and not (made and made[1] == "create"):
                saved, inputs, new = self.trail[key]
                self.first = {"unit": key, "saved": saved, "new": new, "inputs": list(inputs), "in_view": old == new}
                self.trail = {}

    def view(self, key):
        with self.lock:
            if self.status != "running" or key not in self.arrived:
                return None
            try:
                return self.pair.new.worker.ask("view", key, timeout=STEP)
            except (Died, Refused):
                return None

    def report(self, may_see_private=True, unit=None):
        """`examples` are the last few. `counts` has all, for each unit and element."""
        examples = []
        for e in [e for e in list(self.found) if unit in (None, e["unit"])][-10:]:
            shown = []
            for d in e["differences"]:
                d = dict(d)
                hidden = d.pop("hidden", None)
                if hidden and not may_see_private:
                    d["old"], d["new"] = hidden
                shown.append(d)
            examples.append({**e, "differences": shown})
        counts = {k: dict(v.most_common(20)) for k, v in list(self.counts.items()) if unit in (None, k)}
        return {"version": self.version, "status": self.status, "pair": self.pair.describe(), "inputs": self.inputs,
                "units": len(self.known), "waiting": self.queue.qsize(), "with_differences": self.different,
                "counts": dict(list(counts.items())[:50]), "examples": examples}


def record(program, names, put, inputs, question):
    """The calls of the last question."""
    calls = Calls(names)
    worker = Worker(program, calls)
    try:
        key, state = put
        worker.ask("put", key, state)
        for clock, action, argument in inputs:
            calls.restart()
            try:
                worker.ask("event", key, str(clock), action, quoted(argument))
            except Refused:
                pass
        if question == "view":
            calls.restart()
            worker.ask("view", key)
        return calls.read()
    finally:
        worker.stop()


def first_function(shadow, old, new):
    """Runs both versions again, with their calls recorded, up to the first difference that the shadow saw.

    `old` and `new` are (program, names, source folder). It compares the order of the calls, and those arguments
    and results that are plain numbers. Pointers, texts and structs are not compared.
    """
    import build
    first = shadow.first
    state = first["new"]  # after the new side went over to another version, or else from the same state as the old one
    if state is None:
        state = first["saved"] if shadow.pair.is_identity else shadow.pair.new.start().worker.ask("forward", first["saved"])["state"]
    question = "view" if first["in_view"] else "event"
    runs, kinds = [], []
    for (program, names, folder), text in ((old, first["saved"]), (new, state)):
        calls, is_all = record(program, names, (first["unit"], text), first["inputs"], question)
        runs.append([c for c in calls if c[0] != MARK])
        rows, known = build.crates(Path(folder) / "program.crates"), {}
        for name in names:
            found = source.find(folder, rows, name)
            known[name] = source.scalars(found["header"]) if found else (0, None)
        kinds.append(known)
    bits = {"u8": 8, "i8": 8, "bool": 1, "u16": 16, "i16": 16, "u32": 32, "i32": 32, "char": 32}
    stack = []
    for a, b in zip(*runs):
        name, is_return, depth, words = a
        if a[:3] != b[:3]:
            inside = stack[-1] if stack else None
            return {"function": inside, "how": "it makes other calls", "old": a[0] + (" returns" if a[1] else ""),
                    "new": b[0] + (" returns" if b[1] else ""), "calls_compared": len(runs[0])}
        if not is_return:
            stack.append(name)
            for i in range(min(kinds[0][name][0], kinds[1][name][0])):
                if words[i] != b[3][i]:
                    return {"function": stack[-2] if len(stack) > 1 else name, "old": words[i], "new": b[3][i],
                            "how": f"it calls {name} with another argument {i + 1}"}
        else:
            stack.pop()
            kind = kinds[0][name][1]
            if kind and kind == kinds[1][name][1]:
                x, y = (w[0] & ((1 << bits.get(kind, 64)) - 1) for w in (words, b[3]))
                if x != y:
                    return {"function": name, "how": "it returns another number", "old": x, "new": y, "called_by": stack[-1] if stack else None}
    if len(runs[0]) != len(runs[1]):
        return {"function": None, "how": "one version makes more calls at the end"}
    return {"function": None, "how": "the calls and numbers are the same, so the difference is in a text, a struct or a constant"}


def before_element(program, names, key, state, made):
    """The functions that were running when an element was made, and what they had called by then."""
    calls, is_all = record(program, names, (key, state), [], "view")
    stack, marks = [], 0
    for name, is_return, depth, words in calls:
        if name == MARK:
            if not is_return:
                if marks == made:
                    return [{"function": f, "arguments": w, "had_called": c[-20:]} for f, w, c in stack]
                marks += 1
        elif is_return:
            stack.pop()
            if stack:
                stack[-1][2].append((name, words))
        else:
            stack.append((name, words, []))
    return []
