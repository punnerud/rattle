# SPDX-License-Identifier: Apache-2.0
"""What has been answered and isn't in its file yet. It outlives the process, and no answer waits for the disk.

A file mapped in memory belongs to macOS, not to the process. So what is copied there is still there after SIGKILL,
as it is after a `write`. Neither outlives a loss of power without a flush. One thread then does the slow part.

The file has two halves. One is filled again only when all that it had has been done, so a new process finds
everything that wasn't. It can also find some that was, and it has to be harmless to do that again.
"""
from collections import deque
import ctypes
import errno
import json
import mmap
import os
import threading
import zlib


def sealed(value):
    body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    return b"%08x " % zlib.crc32(body) + body + b"\n"


def unsealed(line):
    """None if it isn't whole."""
    try:
        return json.loads(line[9:]) if line.endswith(b"\n") and int(line[:8], 16) == zlib.crc32(line[9:-1]) else None
    except ValueError:
        return None


class Mapped:
    """`put` gives a value to `do`, which runs in one thread, in order. If `do` raises OSError it is tried again."""

    def __init__(self, path, size=1 << 20):
        self.size, self.changed = size, threading.Condition()  # `size` is of each half
        self.items, self.waiting = deque(), [0, 0]  # what is still to do, in all and of each half
        self.half, self.at, self.number, self.trouble, self.is_closed = 0, 0, 0, None, False
        handle = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.fstat(handle).st_size != 2 * self.size:
                os.ftruncate(handle, 0)
                os.ftruncate(handle, 2 * self.size)
            self.memory = mmap.mmap(handle, 2 * self.size)
        finally:
            os.close(handle)

    def left(self):
        """The last values that were put before the process ended, without a gap."""
        found = {}
        for half in (0, 1):
            last = None
            for line in self.memory[half * self.size:(half + 1) * self.size].splitlines(keepends=True):
                entry = unsealed(line)
                if entry is None or last is not None and entry[0] != last + 1:
                    break  # from here on it's older
                last = entry[0]
                found[last] = entry[1]
        out, number = [], max(found, default=0)
        while number in found:
            out.insert(0, found[number])
            number -= 1
        return out

    def start(self, do):
        """Forgets what was left, so it has to be done and on the disk by now."""
        self.memory[:] = bytes(2 * self.size)
        # The pages stay in memory, so that a copy never waits for one to be read. Without that right, it's only slower.
        ctypes.CDLL(None).mlock(ctypes.c_void_p(ctypes.addressof(ctypes.c_char.from_buffer(self.memory))), ctypes.c_size_t(2 * self.size))
        self.do = do
        threading.Thread(target=self._run, daemon=True).start()

    def put(self, value, more=None):
        """`more` goes to `do` beside the value, and isn't kept."""
        line = sealed([self.number + 1, value])
        with self.changed:
            if self.trouble:
                raise self.trouble
            if len(line) > self.size:
                raise OSError(errno.EFBIG, f"it's larger than {self.size} bytes")
            half = self.half
            if self.at + len(line) > self.size:
                half = 1 - half
                self.changed.wait_for(lambda: not self.waiting[half] or self.trouble)
                if self.trouble:
                    raise self.trouble
                self.half, self.at = half, 0
            begin = half * self.size + self.at
            self.memory[begin:begin + len(line)] = line
            self.at += len(line)
            self.waiting[half] += 1
            self.number += 1
            self.items.append((half, value, more))
            self.changed.notify_all()

    def then(self, more):
        """Something to do in its turn that needs no place."""
        with self.changed:
            self.items.append((None, None, more))
            self.changed.notify_all()

    def settle(self):
        """Waits until all that was put before now has been done."""
        done = threading.Event()
        self.then(done)
        with self.changed:
            self.changed.wait_for(lambda: done.is_set() or self.trouble)
            if not done.is_set():
                raise self.trouble

    def close(self):
        try:
            self.settle()
        finally:
            with self.changed:
                self.is_closed = True
                self.changed.notify_all()

    def _run(self):
        while True:
            with self.changed:
                self.changed.wait_for(lambda: self.items or self.is_closed)
                if self.is_closed:
                    return
                half, value, more = self.items[0]
            try:
                if isinstance(more, threading.Event):
                    more.set()
                else:
                    self.do(value, more)
                trouble = None
            except OSError as why:  # no space, for one
                trouble = why
            with self.changed:
                self.trouble = trouble
                if trouble:
                    self.changed.notify_all()
                    self.changed.wait_for(lambda: self.is_closed, 1)
                    continue
                self.items.popleft()
                if half is not None:
                    self.waiting[half] -= 1
                self.changed.notify_all()
