#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""mutate.py ANTT, in the laid out logic/macos/calls: makes a row of the table wrong, 16 times, and holds that
rowtest.py refuses each at that row. It shows that rowtest.py can fail, and nothing about the rows."""
import os, sys
sys.dont_write_bytecode = True
import rowtest

X = "RattleCallTable.Linux.External.Signature."
OUT, LESS, IN, SIZE = ("WRITES OUTSIDE", "FILLS LESS THAN CLAIMED",
                             "WRITES TO AN INPUT", "FAILS AT THE ROW'S SIZE")
# The row, what it says, what it says instead, and how rowtest.py then has to end at that row.
WRONG = [
    ("fcntl_getpath", "fixed 1024", "fixed 8", OUT),
    ("ioctl_tiocgeta", "fixed 72", "fixed 8", OUT),
    ("fstat", "fixed 144", "fixed 136", OUT),
    ("fstat", "fixed 144", "fixed 152", LESS),
    ("pread", "items 2 1", "items 3 1", OUT),
    ("fcntl_getfl", X + "small", X + "zero", "RESULT TOO LARGE"),
    ("fstat", "output", "input", IN),
    ("poll", "updated", "input", IN),
    ("poll", "items 1 8", "items 1 4", OUT),
    ("getattrlistbulk", "items 3 1", "items 4 1", OUT),
    ("kevent", "items 4 32", "items 4 16", OUT),
    ("pipe", "fixed 8", "fixed 4", OUT),
    ("utimensat", "fixed 32", "fixed 16", SIZE),
    ("readlinkat", "items 3 1", "items 0 1", OUT),
    ("recvmsg", "fixed 48", "fixed 40", OUT),
    ("sigprocmask_block", "fixed 4", "fixed 2", SIZE),
]

def made_wrong(table, name, old, new):
    start = table.index(f'name = "{name}"')
    end = table.find("record {", start)
    row = table[start:end if end >= 0 else len(table)]
    assert old in row, (name, old, row)
    return table[:start] + row.replace(old, new, 1) + table[start + len(row):]

table = rowtest.table(os.path.abspath(sys.argv[1]))
missed = 0
for name, old, new, expected in WRONG:
    ended, line = rowtest.run(rowtest.parse(made_wrong(table, name, old, new)))[name]
    missed += ended != expected
    print(f"{'caught' if ended == expected else 'MISSED'}: {name}, {old.replace(X, '')} -> {new.replace(X, '')}: {ended}")
print(f"{len(WRONG)} wrong rows, {missed} missed")
sys.exit(1 if missed else 0)
