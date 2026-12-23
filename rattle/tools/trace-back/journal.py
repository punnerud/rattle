# SPDX-License-Identifier: Apache-2.0
"""What a killed host is started again from: a dump, and each input since.

`dump-N` has each unit's snapshot and the inputs since it. `journal-N` has what came after that dump began. A line is
in `journal.new`, which is mapped in memory, before its request is answered, so what the user saw happen is there. One
thread writes it to `journal-N`. A line that a kill cut short had no answer yet. A new dump is complete before the older
files go.

`outside.jsonl` has what was done outside. An action is written down before it starts and after it ended. One with
only the first line is in doubt: nobody here knows whether it happened, so it is never repeated without the user.
"""
import fcntl
import json
import os
from pathlib import Path
import queue
import re
import threading
import time

from mapped import Mapped, sealed, unsealed
from worker import Refused

FORMAT = "trace-back.dump/2"


def private_file(path, flags):
    return os.open(path, os.O_WRONLY | os.O_CREAT | flags, 0o600)


def sync_folder(folder):
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def write_all(handle, data):
    view = memoryview(data)
    while view:
        view = view[os.write(handle, view):]


class Journal:
    def __init__(self, folder):
        self.folder, self.lock = Path(folder), threading.Lock()
        self.number, self.size, self.handle, self.n = 0, 0, None, 0
        self.is_dirty, self.is_started = False, False
        self.mapped = Mapped(self.folder / "journal.new")

    def numbers(self, kind):
        found = (re.fullmatch(kind + r"-(\d+)", p.name) for p in self.folder.iterdir())
        return sorted(int(m[1]) for m in found if m)

    # Writing

    def append(self, record, then=None):
        """Writes a record, with the next number. `then(n)` runs before any later one is written."""
        with self.lock:
            value = [self.n + 1, *record]
            try:
                self.mapped.put(value, self.handle)
            except OSError as why:
                raise Refused(f"it can't be saved, so it wasn't done: {why.strerror}")
            self.size += len(sealed(value))
            self.n += 1
            self.is_dirty = True
            if then:
                then(self.n)
            return self.n

    def _write(self, value, handle):
        """In the writer's thread. `handle` is [the file, how much of it is right], and a value of None closes it."""
        if value is None:
            os.close(handle[0])
            return
        line = sealed(value)
        try:
            write_all(handle[0], line)
        except OSError:
            os.ftruncate(handle[0], handle[1])
            raise
        handle[1] += len(line)

    def sync(self):
        """For a loss of power. A killed host needs none, since macOS has the line already."""
        self.mapped.settle()
        with self.lock:
            if not self.is_dirty:
                return
            self.is_dirty, handle = False, os.dup(self.handle[0])
        try:
            os.fsync(handle)  # with no lock, since it can take a second
        finally:
            os.close(handle)

    def rotate(self, snapshot=lambda: None):
        """Later records go to the next file. `snapshot` is taken between the two."""
        number = max([self.number, *self.numbers("dump"), *self.numbers("journal")]) + 1
        handle = private_file(self.folder / f"journal-{number}", os.O_EXCL | os.O_APPEND)
        if not self.is_started:
            self.is_started = True
            self.mapped.start(self._write)  # `read` has put what was left there in its file
        with self.lock:
            if self.handle is not None:
                self.mapped.then(self.handle)
            self.number, self.handle, self.size = number, [handle, 0], 0
            return snapshot()

    def write_dump(self, head, lines):
        """The dump that goes with the current journal."""
        path = self.folder / f"dump-{self.number}"
        new = Path(f"{path}.new")
        count = 0
        with os.fdopen(private_file(new, os.O_EXCL), "wb") as f:
            for line in lines:
                f.write(sealed(line))
                count += 1
            f.write(sealed({"format": FORMAT, "units": count, **head()}))
            f.flush()
            os.fsync(f.fileno())
        self.sync()  # the dump has the result of later records too, so they mustn't be missing beside it
        new.replace(path)
        sync_folder(self.folder)
        for kind in ("dump", "journal"):
            for number in self.numbers(kind):
                if number < self.number:
                    (self.folder / f"{kind}-{number}").unlink()

    def close(self):
        self.sync()
        with self.lock:
            self.mapped.then(self.handle)
            self.handle = None
        self.mapped.close()

    # Reading

    def read(self):
        """(head, units, records) of the last dump and what came after it, or None if there is no dump."""
        for path in self.folder.glob("dump-*.new"):
            path.unlink()
        dumps = self.numbers("dump")
        if not dumps:
            if self.numbers("journal"):  # killed before the first dump was whole: nothing was answered yet
                for number in self.numbers("journal"):
                    (self.folder / f"journal-{number}").unlink()
            return None
        path = self.folder / f"dump-{dumps[-1]}"
        with open(path, "rb") as f:
            lines = [unsealed(line) for line in f]
        head = lines.pop() if lines else None
        if None in lines or not isinstance(head, dict) or head.get("format") != FORMAT or head["units"] != len(lines):
            raise Refused(f"{path} is damaged. It is left as it is")
        records, journals = [], [n for n in self.numbers("journal") if n >= dumps[-1]]
        for number in journals:
            path, good = self.folder / f"journal-{number}", 0
            with open(path, "rb") as f:
                for line in f:
                    record = unsealed(line)
                    if record is None:
                        break
                    records.append(record)
                    good += len(line)
            rest = path.stat().st_size - good
            if rest:
                with open(path, "rb") as f:
                    f.seek(good)
                    tail = f.read()
                if b"\n" in tail[:-1] or any((self.folder / f"journal-{n}").stat().st_size for n in journals if n > number):
                    raise Refused(f"{path} is damaged at byte {good}, and not at its end. It is left as it is")
                os.truncate(path, good)
        last = max([head["n"], *(r[0] for r in records)])
        new = [r for r in self.mapped.left() if r[0] > last]
        if new and journals:  # answered, and not in the file yet
            handle = private_file(self.folder / f"journal-{journals[-1]}", os.O_APPEND)
            try:
                write_all(handle, b"".join(map(sealed, new)))
                os.fsync(handle)
            finally:
                os.close(handle)
        records += new
        self.n = max([head["n"], *(r[0] for r in records)])
        if [r[0] for r in records] != list(range(head["n"] + 1, head["n"] + 1 + len(records))):
            raise Refused(f"records are missing in {self.folder}/journal-*")
        return head, lines, records


class Outside:
    """The one way out. `perform(id, text, handle)` does an action, and raises if it doesn't know that it was done.

    `handle` has a lock, and what does the action inherits it. So after a kill it can be seen whether the action is
    still going on, and until it has ended nothing is begun again.
    """

    def __init__(self, folder, perform, journal):
        self.path, self.perform, self.journal = Path(folder) / "outside.jsonl", perform, journal
        self.lock, self.busy, self.queue = threading.Lock(), threading.Lock(), queue.Queue()
        self.opening = threading.Lock()
        self.pending, self.doubts, self.done, self.known, self.handle = {}, {}, 0, {}, None
        if self.path.exists():
            with open(self.path, "rb+") as f:
                data = f.read()
                f.truncate(data.rfind(b"\n") + 1)
            for line in data.splitlines():
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                self.known[entry["id"]] = entry
        self.done = sum(e["what"] == "done" for e in self.known.values())
        for name, entry in self.known.items():
            if entry["what"] in ("began", "failed"):
                self.doubts[name] = {k: entry[k] for k in ("id", "unit", "action", "time") if k in entry} | {
                    "why": entry.get("why", "the host was stopped while it was being done")}
            elif entry["what"] == "again":
                self.pending[name] = [entry["unit"], entry["action"]]
                self.queue.put(name)

    def is_free(self):
        """Whether nothing of an earlier host is still acting."""
        with self.opening:  # two handles of our own would wait for each other
            if self.handle is None:
                handle = private_file(self.path.with_suffix(".lock"), 0)
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    os.close(handle)
                    return False
                self.handle = handle
            return True

    def shown(self):
        """The doubts as the user sees them. Whoever looks before the attempt has ended can see too little."""
        doubts = list(self.doubts.values())
        has_ended = not doubts or self.is_free()
        return [d | {"has_ended": has_ended} for d in doubts]

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def write(self, what, name, unit, action, **more):
        entry = {"what": what, "id": name, "unit": unit, "action": action,
                 "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **more}
        handle = private_file(self.path, os.O_APPEND)
        try:
            write_all(handle, json.dumps(entry).encode() + b"\n")
            os.fsync(handle)
        finally:
            os.close(handle)
        self.known[name] = entry

    def add(self, n, unit, actions):
        """From the record `n`. Those that were begun before are never added again."""
        for i, action in enumerate(actions):
            name = f"{n}.{i}"
            if name not in self.known and name not in self.pending:
                self.pending[name] = [unit, action]
                self.queue.put(name)

    def restore(self, pending):
        for name, (unit, action) in pending.items():
            if name not in self.known and name not in self.pending:
                self.pending[name] = [unit, action]
                self.queue.put(name)

    def stop(self):
        """Waits for the action that is being done, and begins no other."""
        self.busy.acquire()

    def _run(self):
        while True:
            name = self.queue.get()
            self.busy.acquire()
            unit, action = self.pending[name]
            while not self.is_free():
                time.sleep(0.05)
            try:
                self.journal.sync()  # an action that happened must not be without the input that asked for it
                self.write("began", name, unit, action)
                try:
                    self.perform(name, action, self.handle)
                except Exception as why:
                    self.write("failed", name, unit, action, why=str(why)[:300])
                    self.doubts[name] = {"id": name, "unit": unit, "action": action, "why": f"it failed: {why}"[:300]}
                else:
                    self.write("done", name, unit, action)
                    self.done += 1
            except OSError as why:  # nothing can be written down, so nothing more is done
                self.doubts[name] = {"id": name, "unit": unit, "action": action, "why": f"it can't be written down: {why}"}
            self.pending.pop(name, None)
            self.busy.release()

    def settle(self, name, was_done, had_ended):
        """The user has looked. If it didn't happen it's done now, as a new attempt.

        `had_ended` is what `shown` said when the user looked. Without it, an attempt that ends between the look and the
        answer would be done twice."""
        with self.lock:
            doubt = self.doubts.get(name)
            if doubt is None:
                raise Refused("that action isn't in doubt")
            if not was_done and not (had_ended and self.is_free()):
                raise Refused("what the stopped host began was still going on when you looked. Wait until the page says that it has ended, and look again")
            if was_done:
                self.write("done", name, doubt["unit"], doubt["action"], by="the user says so")
                self.done += 1
            else:
                self.pending[name] = [doubt["unit"], doubt["action"]]
                self.write("again", name, doubt["unit"], doubt["action"], by="the user says that it didn't happen")
                self.queue.put(name)
            del self.doubts[name]
