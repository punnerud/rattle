# SPDX-License-Identifier: Apache-2.0
"""The shared trial version: the running version with every session's edits that compile, beside the running program.

Nobody calls it. After each edit, one thread puts the edits together in memory, compiles what changed, and lets the
trial go over to the result. Another proves the contracts. A newer edit takes the place of one that still waits.
An edit that doesn't compile stays with its author. One that is found wrong later is taken out, and all are told.
"""
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time

import build
import sets
import shadow
from live import Busy
from worker import Died, Refused

NAME = "trial"  # among the comparisons
SETTLE = 0.2  # seconds without an edit before it begins
FAULTS = (Refused, Died, build.Refused, OSError, Busy)


class Trial:
    def __init__(self, host):
        self.host, self.live, self.edits, self.folder = host, host.live, host.edits, host.folder
        self.taken = {}  # {session: tree}, in the order that they came in
        self.bad = {}  # {(session, tree): why it isn't in}
        self.told = {}  # {session: the last reason that it was told}
        self.failed = {}  # {tree: why it doesn't compile}
        self.unproved = {}  # {version: why}
        self.blamed = []  # what the proofs found, for the thread that puts together
        self.mending = set()  # sessions whose failed proof doesn't take them out
        self.version = self.base = self.tree = self.trouble = None
        self.edits.held = lambda: list(self.taken.values())
        self.turn, self.wake, self.is_closed, self.busy = 1, threading.Condition(), False, True
        self.times = {}
        self.threads = [threading.Thread(target=work, daemon=True) for work in (self._run, self._prove)]
        for thread in self.threads:
            thread.start()

    def changed(self):
        with self.wake:
            self.turn += 1
            self.busy = True
            self.wake.notify_all()

    def close(self):
        """Ends a compile or proof that goes on. It could outlive the host, and keep the proofs' lock."""
        self.is_closed = True
        build.STOPPED.set()
        self.changed()
        for thread in self.threads:
            thread.join(20)

    def name(self, session):
        return self.host.sessions.get(session, {}).get("name", "a session that ended")

    def names(self, sessions):
        return ", ".join(self.name(s) for s in sessions)

    def tell(self, session, text, kind="trial"):
        """Once for each new text."""
        if self.told.get(session) != text:
            self.told[session] = text
            self.host.tell(session, kind, text)

    def tell_all(self, text, but=()):
        for session in list(self.host.sessions):
            if session not in but:
                self.tell(session, text)

    def state(self, session):
        """What a session wants to know. `why` is about its own edits only."""
        with self.host.lock:
            copy = self.edits.copies.get(session)
            why = self.bad.get((session, copy))
            is_in = session in self.taken and self.taken[session] == copy
            version = self.version
            beside = self.live.shadows.get(NAME)
            facts = self.facts(version) if version else {}
            return {"version": version, "has_edits_of": [self.name(s) for s in self.taken],
                    "your_edits": "none" if copy in (None, self.edits.base) else "in it" if is_in else
                                  "not in it" if why else "on their way",
                    **({"why": why} if why else {}), **({"trouble": self.trouble} if self.trouble else {}),
                    "is_proved": version is not None and not facts.get("to_prove"),
                    **({"proof_failed": self.unproved[version]} if version in self.unproved else {}),
                    "status": beside.status if beside else "none", "seconds": self.times}

    def facts(self, version):
        try:
            return json.loads((self.folder / "versions" / version / "version.json").read_text())
        except OSError:
            return {"to_prove": ["?"]}

    def mend(self, session):
        """Its author works on a proof that failed, so the edits stay in, marked as failed."""
        with self.host.lock:
            self.mending.add(session)
            self.bad.pop((session, self.edits.copies.get(session)), None)
        self.changed()

    def wait(self, seconds):
        """Until the last edit has been tried."""
        with self.wake:
            self.wake.wait_for(lambda: not self.busy or self.is_closed, seconds)

    # Putting together

    def combine(self, taken):
        """(tree, None), or (None, what collides)."""
        tree = self.base
        for session, copy in taken.items():
            if tree == self.base:
                tree = copy
                continue
            r = sets.merge_check.merge(self.edits.memory, self.base, tree, "the trial", copy, session)
            if r.collisions or r.disputed:
                return None, ", ".join(sorted({sets.shown(c["item"]) for c in r.collisions + r.disputed}))
            tree = r.tree
        return tree, None

    def make(self, tree):
        """(version folder, None), or (None, why it doesn't compile)."""
        if tree in self.failed:
            return None, self.failed[tree]
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            with self.host.lock:
                self.edits.lay_out(tree, work)
            builder = build.Builder(self.folder)
            known = (self.folder / "versions" / builder.key(work)).exists()
            try:
                version = builder.version(work, is_proved=False)
            except build.Refused as why:
                self.failed[tree] = str(why)
                return None, str(why)
            if not known:
                (version / "of-trial").touch()  # it goes when another takes its place
                self.times = {**self.times, "compile": builder.seconds["compile"]}
        return version, None

    def _run(self):
        done = 0
        while True:
            with self.wake:
                self.wake.wait_for(lambda: self.turn != done or self.is_closed)
                while True:  # until nobody is typing
                    turn = self.turn
                    if self.is_closed or not self.wake.wait_for(lambda: self.turn != turn or self.is_closed, SETTLE):
                        break
                if self.is_closed:
                    return
                done = turn
            try:
                while self.step():
                    pass
                self.trouble = None
            except FAULTS as why:
                self.trouble = f"the trial can't go on now: {why}"
                threading.Timer(5, self.changed).start()
            with self.wake:
                self.busy = self.turn != done
                self.wake.notify_all()

    def step(self):
        """One change of the trial. False if there is nothing to do."""
        with self.host.lock:
            base = self.edits.base
            copies = {s: t for s, t in self.edits.copies.items() if t != base}
        beside = self.live.shadows.get(NAME)
        is_new_base = base != self.base
        if is_new_base:
            self.base, self.failed, self.version = base, {}, None
            self.taken = {s: copies[s] for s in self.taken if s in copies}
        if beside and beside.status != "running" and self.version == beside.version and self.taken:
            last = list(self.taken)[-1]
            why = f"the trial version stopped after {self.name(last)}'s edits came in, so they were taken out: {beside.status}"
            self.take_out(last, why)
            return self.rebuild()
        with self.wake:
            blamed, self.blamed = self.blamed, []
        blamed = [(s, why) for s, tree, why in blamed if self.taken.get(s) == tree]
        for session, why in blamed:
            if session in self.mending:
                self.tell(session, why + ". They stay in the trial while you mend them", "error")
            else:
                self.take_out(session, why + ". So they were taken out of the trial")
        gone = [s for s in self.taken if s not in copies]
        if [s for s, _ in blamed if s not in self.mending]:
            return self.rebuild()
        if gone or self.taken and (is_new_base or beside is None):
            for session in gone:
                del self.taken[session]
            return self.rebuild()
        for session, copy in copies.items():
            if self.taken.get(session) == copy or (session, copy) in self.bad:
                continue
            if self.try_one(session, copy):
                return True
        if not self.taken and (self.version or beside):
            return self.rebuild()
        return False

    def try_one(self, session, copy):
        """Takes a session's newest edits in, or says why not."""
        taken = {**{s: t for s, t in self.taken.items() if s != session}, session: copy}
        with self.host.lock:
            tree, clash = self.combine(taken)
        if clash:  # when the other changes, it's tried again
            self.tell(session, f"your newest edits aren't in the trial: they collide with its other edits in {clash}", "collision")
            return False
        version, why = self.make(tree)
        others = [s for s in taken if s != session]
        if why and others:
            alone, own = self.make(copy)
            if own:
                why = own
            else:
                self.bad[session, copy] = why = f"your edits compile alone, but not with those of {self.names(others)}: {why}"
                self.tell(session, why, "error")
                for other in others:
                    self.tell(other, f"{self.name(session)}'s newest edits compile alone, but not with the trial, so they aren't in it")
                return True
        if why:
            self.bad[session, copy] = why
            self.tell(session, f"your edits don't compile, and nobody else sees them: {why}", "error")
            return True
        before, self.taken = self.taken, taken
        why = self.start(version, tree)
        if why:
            self.taken = before
            self.bad[session, copy] = why
            self.tell(session, f"your edits compile, but the trial can't go over to them: {why}", "error")
            return True
        waits = ", not proved yet" if self.facts(self.version).get("to_prove") else ""
        self.tell(session, f"your edits are in the trial version {self.version}{waits}")
        for other in list(self.host.sessions):
            if other != session:
                self.tell(other, f"{self.name(session)}'s edits are in the trial version {self.version}{waits}")
        return True

    def take_out(self, session, why):
        self.bad[session, self.taken.pop(session)] = why
        self.tell_all(why + f". {self.name(session)}'s own copy still has them", but=[session])
        self.tell(session, why + ". Your own copy still has them", "error")

    def rebuild(self):
        """Without what was taken out. What needs that goes too, so that the trial always compiles."""
        while self.taken:
            with self.host.lock:
                tree, clash = self.combine(self.taken)
            version, why = (None, f"it collides in {clash}") if clash else self.make(tree)
            why = why or self.start(version, tree)
            if not why:
                self.tell_all(f"the trial version is {self.version} now, with the edits of {self.names(self.taken)}")
                return True
            last = list(self.taken)[-1]
            self.take_out(last, f"{self.name(last)}'s edits were taken out of the trial, since they need what isn't there any more: {why}")
        with self.live.control:
            self.live.end_shadow("there are no edits to try", NAME)
        self.let_go(None)
        return True

    def start(self, version, tree):
        """The trial goes over to a version, with the data that it has. Gives why not, or None."""
        beside = self.live.shadows.get(NAME)
        try:
            if beside and beside.status == "running":
                why = beside.replace(version)
                if why is None:
                    self.let_go(version.name)
                    self.tree = tree
                if why != shadow.OTHER_SHAPE:
                    return why
            with self.live.control:
                self.live.end_shadow("another version is tried", NAME)
                self.live.begin_shadow(NAME, version, self.changed)
        except (Refused, Died) as why:
            return str(why)
        self.let_go(version.name)
        self.tree = tree
        return None

    def let_go(self, version):
        """The versions that only the trial had aren't kept."""
        before, self.version = self.version, version
        if before and before != version:
            folder, request = self.folder / "versions" / before, self.host.request
            used = {self.live.active.version, *(s.version for s in self.live.shadows.values()),
                    *((self.live.pair.old.version, self.live.pair.new.version) if self.live.pair else ()),
                    *([request["version"]] if request and request["answer"] is None else [])}
            if before not in used and (folder / "of-trial").exists():
                shutil.rmtree(folder, ignore_errors=True)
        with self.wake:
            self.wake.notify_all()

    # Proving

    def _prove(self):
        while True:
            with self.wake:
                self.wake.wait_for(lambda: self.is_closed or self.version and self.version not in self.unproved and self.facts(self.version).get("to_prove"))
                if self.is_closed:
                    return
                version, taken = self.version, dict(self.taken)
            began = time.monotonic()
            try:
                self.prove(version, taken)
                self.times = {**self.times, "prove": round(time.monotonic() - began, 1)}
            except build.Unwanted:
                pass
            except FAULTS as why:  # the folder can go while it is proved, when a newer edit came
                if self.version == version:
                    self.unproved[version] = str(why)

    def prove(self, version, taken):
        builder = build.Builder(self.folder, threads=1)  # the compiler may work beside it
        needs = {version: None}

        def is_wanted(proof):
            """Also for a newer version, if it needs the same."""
            now = self.version
            if now not in needs:
                try:
                    needs[now] = now and builder.proofs(self.folder / "versions" / now / "source").values()
                except OSError:  # it has gone already
                    return True
            return not self.is_closed and (now == version or bool(needs[now]) and proof in needs[now])
        builder.is_wanted = is_wanted
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            source = Path(work) / "source"
            shutil.copytree(self.folder / "versions" / version / "source", source)
            try:
                builder.prove(source)
            except build.Unwanted:
                raise
            except build.Refused as why:
                self.blame(version, taken, builder, getattr(why, "crate", None), str(why))
                return
            folder = self.folder / "versions" / version
            if folder.exists():
                builder.finish(folder)  # it finds the proofs that were just made
        self.mending -= set(taken)
        if self.version == version:
            self.tell_all(f"the trial version {version} is proved")

    def blame(self, version, taken, builder, crate, why):
        """Whose edits have the contract that fails: those that fail alone too, or else the last ones."""
        with self.host.lock:
            touched = [s for s, t in taken.items() if s in self.edits.copies and self.edits.touches(t, crate)] or list(taken)
        guilty = []
        for session in touched if len(touched) > 1 else []:
            with tempfile.TemporaryDirectory(dir=self.folder) as work:
                with self.host.lock:
                    self.edits.lay_out(taken[session], work)
                try:
                    builder.prove(work)
                except build.Unwanted:
                    raise
                except build.Refused:
                    guilty.append(session)
        together = len(touched) > 1 and not guilty
        self.unproved[version] = why
        with self.wake:
            self.blamed += [(s, taken[s], f"{self.name(s)}'s edits" + (
                f" are proved alone, but not with those of {self.names(o for o in touched if o != s)}" if together else " aren't proved") + f": {why}")
                for s in guilty or touched[-1:]]
        self.changed()
