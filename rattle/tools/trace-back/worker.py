# SPDX-License-Identifier: Apache-2.0
"""One running version of a program: a process of its own that owns the state, and answers one line at a time."""
from collections import deque
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import threading
import time

# All that a program wants done outside goes through the host's queue, and macOS holds it to that.
# An LLM can write the program, and see what it shows. So it can't read the user's files either.
RULES = """(version 1)(allow default)(deny network*)(deny file-write*)(deny process-fork)(deny signal (target others))
(deny file-read-data (subpath "/Users") (subpath "/Volumes") (subpath "/private/var/folders") (subpath "/private/tmp"))
(allow file-read-data (subpath (param "OWN")))"""
LIMIT = 1 << 30


class Refused(Exception):
    """The program said no, and its state is as it was."""


class Died(Exception):
    """The process ended, or took too long and was ended."""


class Worker:
    def __init__(self, program, calls=None):
        command = [str(program)]
        if not shutil.which("sandbox-exec"):
            raise Died("sandbox-exec is missing, and a program only runs inside it")
        environment = {"PATH": "/usr/bin:/bin"}
        if calls:
            environment["TRACE_BACK_CALLS"] = str(calls.fd)
        self.process = subprocess.Popen(["sandbox-exec", "-D", f"OWN={Path(program).resolve().parent}", "-p", RULES, *command], cwd="/", stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, env=environment,
                                        pass_fds=[calls.fd] if calls else [])
        self.lock, self.rest, self.errors = threading.Lock(), b"", deque(maxlen=20)
        self.reader = threading.Thread(target=self._read_errors, daemon=True)
        self.reader.start()

    def _read_errors(self):
        for line in iter(lambda: self.process.stderr.readline(400), b""):
            self.errors.append(line.decode(errors="replace").rstrip())

    def ask_raw(self, *words, timeout=10):
        """The answer's JSON as the program wrote it."""
        question = "\t".join(words).encode() + b"\n"
        if question.count(b"\n") != 1:
            raise Refused("a question has one line")
        with self.lock:
            until = time.monotonic() + timeout
            try:
                view = memoryview(question)
                while view:
                    # A big question and a big answer can't both wait, as the program reads all of its line first.
                    if not select.select([], [self.process.stdin], [], max(0, until - time.monotonic()))[1]:
                        raise TimeoutError
                    view = view[os.write(self.process.stdin.fileno(), view[:512]):]
                parts = [self.rest]
                while b"\n" not in parts[-1]:
                    if not select.select([self.process.stdout], [], [], max(0, until - time.monotonic()))[0]:
                        raise TimeoutError
                    part = os.read(self.process.stdout.fileno(), 1 << 20)
                    if not part:
                        raise BrokenPipeError
                    parts.append(part)
            except TimeoutError:
                self.stop()
                raise Died(f"no answer to `{words[0]}` in {timeout} s")
            except (OSError, ValueError):
                self.stop()
                self.reader.join(1)
                raise Died(f"the program ended at `{words[0]}`. " + " ".join(self.errors)[-600:])
            answer, self.rest = b"".join(parts).split(b"\n", 1)
        text = answer.decode()
        if text.startswith('{"ok":'):
            return text[6:-1]
        raise Refused(json.loads(text)["error"])

    def ask(self, *words, timeout=10):
        return json.loads(self.ask_raw(*words, timeout=timeout))

    def code(self, at, size):
        """The program's own code, from its memory."""
        out = b""
        while len(out) < size:
            part = bytes.fromhex(self.ask("code", str(at + len(out))))
            if not part:
                break
            out += part
        return out[:size]

    def memory(self):
        """In bytes."""
        done = subprocess.run(["ps", "-o", "rss=", "-p", str(self.process.pid)], capture_output=True, text=True)
        return int(done.stdout or 0) * 1024

    def stop(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        for pipe in (self.process.stdin, self.process.stdout):
            try:
                pipe.close()
            except OSError:
                pass


def quoted(text):
    """As the program writes a string."""
    out = []
    for c in text:
        out.append("\\" + c if c in '"\\' else f"\\u{ord(c):04x}" if ord(c) < 32 or ord(c) == 127 else c)
    return '"' + "".join(out) + '"'


class Side:
    """A version that can serve units."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.facts = json.loads((self.folder / "version.json").read_text())
        self.version = self.facts["version"]
        self.worker = None

    def start(self):
        if self.worker is None or self.worker.process.poll() is not None:
            self.worker = Worker(self.folder / "program")
            try:
                facts = self.worker.ask("shape")
            except Refused as why:
                raise Died(str(why))
            self.shape, self.old_shape = facts["shape"], facts["old"]
        return self

    def stop(self):
        if self.worker:
            self.worker.stop()
            self.worker = None


class Pair:
    """The rRETL pair between two versions, checked on each state that it moves."""

    def __init__(self, old, new):
        self.old, self.new = old, new
        # With the same shape on both sides and a pair for an older one, the state goes over as it is.
        self.is_identity = new.old_shape != old.shape and new.shape == old.shape
        if not self.is_identity and new.old_shape != old.shape:
            raise Refused("the state's shape changed, and change.rs doesn't start from the running version's: that is "
                          f"`{old.shape}`, and `Old` there is `{new.old_shape}`")

    def describe(self):
        return {"kind": "identity" if self.is_identity else "pair", "from": self.old.shape, "to": self.new.shape}

    def forward(self, text):
        if self.is_identity:
            return text, None
        moved = self.new.worker.ask("forward", text)
        if self.new.worker.ask_raw("inverse", moved["state"], moved["rest"]) != text:
            raise Refused("`inverse` doesn't give back what `forward` and `rex` took")
        return moved["state"], moved["rest"]

    def inverse(self, text, rest):
        if self.is_identity:
            return text
        if rest is None:  # the new version made this unit
            rest = self.new.worker.ask_raw("rest_of_new", text)
        old = self.new.worker.ask_raw("inverse", text, rest)
        if self.new.worker.ask("forward", old)["state"] != text:
            raise Refused("the old shape can't hold this edit, and it would be lost")
        return old


HIDDEN = "[private]"


def private_words(value, out=None, inside=False):
    """The strings and numbers inside each `Private` of a state, and the words of those strings."""
    out = set() if out is None else out
    if isinstance(value, dict):
        for key, part in value.items():
            private_words(part, out, inside or (key == "private" and len(value) == 1))
    elif isinstance(value, list):
        for part in value:
            private_words(part, out, inside)
    elif inside and isinstance(value, str):
        word = ""
        for c in value + " ":
            if c.isalnum():
                word += c
            else:
                if len(word) > 1:
                    out.add(word.lower())
                word = ""
        if value.strip():
            out.add(value.lower())
    elif inside and isinstance(value, int) and not isinstance(value, bool) and value > 9:
        out.add(value)
    return out


def written(value):
    """JSON in the one form that the program reads and writes."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{quoted(k)}:{written(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(written, value)) + "]"
    return quoted(value) if isinstance(value, str) else json.dumps(value)


def altered(value, by, inside=False):
    """A state with other private values, of the same kinds and lengths."""
    if isinstance(value, dict):
        return {k: altered(v, by, inside or (k == "private" and len(value) == 1)) for k, v in value.items()}
    if isinstance(value, list):
        return [altered(v, by, inside) for v in value]
    if not inside or value is None:
        return value
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value ^ (by << 50 if value >> 52 else by)
    turn = lambda c, first, size: chr((ord(c) - ord(first) + by) % size + ord(first))
    return "".join(turn(c, "0", 10) if "0" <= c <= "9" else turn(c, "a", 26) if "a" <= c.lower() <= "z" and c.islower()
                   else turn(c, "A", 26) if "A" <= c <= "Z" else "xyz"[by] if c.isalpha() else c for c in value)


def without(text, others):
    """The text with what isn't the same in the others hidden, by whole words."""
    if any(len(o) != len(text) for o in others):
        return HIDDEN
    out, at = "", 0
    for piece in re.findall(r"\w+|\W+", text):
        is_same = all(o[at:at + len(piece)] == piece for o in others)
        out += piece if is_same else HIDDEN
        at += len(piece)
    return re.sub(r"(\[private\])(\W{0,2}\[private\])+", HIDDEN, out)


def hidden_view(worker, key, state, view):
    """The view with all that comes from private values hidden: what changes in it if only they are changed.

    So a price that happens to have the digits of a private value stays as it is.
    """
    try:
        others = [json.loads(worker.ask_raw("view_of", key, written(altered(json.loads(state), by)), timeout=2)) for by in (1, 2)]
    except Refused:  # the program takes no such state, so nothing is known, and nothing is shown
        others = [{"id": None, "text": None, "children": []}]

    def walk(element, same):
        is_known = all(o["id"] == element["id"] and len(o["children"]) == len(element["children"]) for o in same)
        return {**element, "text": without(element["text"], [o["text"] for o in same]) if is_known else HIDDEN if element["text"] else "",
                "children": [walk(c, [o["children"][i] for o in same] if is_known else [{"id": None, "text": None, "children": []}])
                             for i, c in enumerate(element["children"])]}
    return walk(view, others)


def mask(value, words):
    """Hides private values where only their letters are known, such as in a message or another field.

    Digits alone are hidden only as a whole word of five or more, so that amounts stay right.
    """
    if isinstance(value, dict):
        if len(value) == 1 and "private" in value:
            return HIDDEN
        return {k: v if k == "unit" else mask(v, words) for k, v in value.items()}  # a key has to stay usable
    if isinstance(value, (list, tuple)):
        return [mask(v, words) for v in value]
    if isinstance(value, str):
        for word in sorted((str(w) for w in words), key=len, reverse=True):
            if any(c.isalpha() for c in word):
                pattern = re.escape(word) if len(word) > 3 else rf"(?<!\w){re.escape(word)}(?!\w)"
            elif len(re.sub(r"\D", "", word)) > 4:
                pattern = rf"(?<![\w.,]){re.escape(word)}(?![\w]|[.,]\d)"
            else:
                continue
            value = re.sub(pattern, HIDDEN, value, flags=re.I)
        return value
    return HIDDEN if value in words and not isinstance(value, bool) else value


def count_hidden(value):
    return json.dumps(value).count(HIDDEN)
