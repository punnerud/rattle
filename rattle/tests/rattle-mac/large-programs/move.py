# SPDX-License-Identifier: Apache-2.0
"""move.py PROGRAM OUTPUT ADDRESS: moves an arm64 Mach-O executable from 4 GiB to ADDRESS.

It changes only the addresses of the segments and sections, so it suits a program whose code and data hold no other
absolute address. __PAGEZERO keeps its size, since a larger one would cover the system's libraries.
"""
import struct
import sys

LC_SEGMENT_64 = 0x19
data = bytearray(open(sys.argv[1], "rb").read())
distance = int(sys.argv[3], 0) - (1 << 32)


def move(at):
    struct.pack_into("<Q", data, at, struct.unpack_from("<Q", data, at)[0] + distance)


at = 32
for _ in range(struct.unpack_from("<I", data, 16)[0]):
    command, size = struct.unpack_from("<II", data, at)
    if command == LC_SEGMENT_64 and data[at + 8:at + 18] != b"__PAGEZERO":
        move(at + 24)
        for section in range(struct.unpack_from("<I", data, at + 64)[0]):
            move(at + 72 + 80 * section + 32)
    at += size
open(sys.argv[2], "wb").write(data)
