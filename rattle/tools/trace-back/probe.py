# SPDX-License-Identifier: Apache-2.0
"""Makes an executable that records its calls, from one that was linked with traceable/probe.c."""
import mmap
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from macho import Image

CALL = struct.Struct("<4I4Q")
CAPACITY = 1 << 16
MARK = "traceable::ui::mark::mark"


def instrument(path, crates):
    """Redirects the functions of these crates, and gives their names in the order of their slots."""
    image = Image(path)
    where = {name: at for at, name in image.names}
    slots, entry = where["_trace_back_slots"], where["_trace_back_entry"]
    chosen = [n for n in sorted(image.functions) if n.split("::")[0] in crates or n == MARK][:4096]

    def write(at, word):
        struct.pack_into("<I", image.data, image.offset + at - image.start, word & 0xFFFFFFFF)

    def branch(at, target):
        write(at, 0x14000000 | (target - at) // 4 & 0x3FFFFFF)

    for i, name in enumerate(chosen):
        at, slot = image.functions[name][0], slots + 16 * i
        write(slot, 0x52800000 | i << 5 | 16)  # mov w16, #i
        branch(slot + 4, entry)
        write(slot + 8, at + 4 - slot)
        branch(at, slot)
    # A new file, since the system remembers the signature of the old one.
    new = Path(str(path) + ".new")
    new.write_bytes(image.data)
    new.chmod(0o700)
    subprocess.run(["codesign", "-f", "-s", "-", new], check=True, capture_output=True)
    new.replace(path)
    return chosen


class Calls:
    """The record that such a program shares with us."""

    def __init__(self, names):
        self.names = names
        self.file = tempfile.TemporaryFile()
        self.file.truncate(16 + CALL.size * CAPACITY)
        self.map = mmap.mmap(self.file.fileno(), 0)
        self.map[:16] = struct.pack("<QQ", 0, CAPACITY)
        self.fd = self.file.fileno()
        os.set_inheritable(self.fd, True)

    def restart(self):
        self.map[:8] = bytes(8)

    def read(self):
        """(name, is a return, depth, words) for each call and return since `restart`, and whether that is all."""
        count = struct.unpack_from("<Q", self.map)[0]
        out = []
        for i in range(min(count, CAPACITY)):
            slot, is_return, depth, _, *words = CALL.unpack_from(self.map, 16 + CALL.size * i)
            out.append((self.names[slot], bool(is_return), depth, words))
        return out, count <= CAPACITY
