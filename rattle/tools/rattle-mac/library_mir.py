#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""library_mir.py STORE NAME OUT RATTLE mir OPTION... ROOT: writes a library crate's MIR to OUT, for
build.sh --unproved-o3. It copies what an earlier build kept in STORE/mir/NAME, or else runs the command
(which is given without --output) and keeps its output. It prints which of the two it did.

An entry's name is a hash of the command and of all that it reads: the compiler, the two interfaces of
each dependency and every file below ROOT's folder. ROOT's path counts too, since the MIR of a `.rs` file
gives its path in panic messages. An entry starts with a hash of its name and its MIR, and gets its name
only once it is whole. So a damaged one is made again, and builds need no lock. If the store can't be
written, the build goes on without it.
"""
import hashlib
import os
import subprocess
import sys

FORMAT = "rattle-mac library MIR 1"


def inputs(command):
    """The hash that names the command's entry, and the state of the files that it covers. It is None for a
    folder with a link to another folder, whose files the hash would miss."""
    h, state = hashlib.sha256(), []

    def text(s):
        h.update(repr(s).encode("utf-8", "backslashreplace") + b"\n")

    def stat(path):
        s = os.stat(path)
        state.append((path, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns))

    def file(path):
        stat(path)
        with open(path, "rb") as f:
            text(hashlib.sha256(f.read()).hexdigest())

    def fail(error):
        raise error

    text(FORMAT)
    file(command[0])
    for option, word in zip(command, command[1:]):
        if option in ("--interface", "--codegen-interface"):
            file(word)
        else:
            text(word)
    top = os.path.dirname(command[-1]) or "."
    for folder, folders, names in os.walk(top, onerror=fail):
        folders.sort()
        if any(os.path.islink(os.path.join(folder, name)) for name in folders):
            return None, None
        stat(folder)
        for name in sorted(names):
            path = os.path.join(folder, name)
            text(os.path.relpath(path, top))
            if os.path.isfile(path):
                file(path)
            else:
                text(None)
    return h.hexdigest(), state


def seal(key, mir):
    return hashlib.sha256(key.encode() + mir).hexdigest().encode()


def kept(entry, key):
    """The entry's MIR, or None if there is none or it is damaged."""
    try:
        with open(entry, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data[64:] if data[:64] == seal(key, data[64:]) else None


def keep(entry, key, mir):
    made = "%s.%d.tmp" % (entry, os.getpid())
    try:
        os.makedirs(os.path.dirname(entry), exist_ok=True)
        with open(made, "wb") as f:
            f.write(seal(key, mir) + mir)
        os.replace(made, entry)
    except OSError as e:
        print("library MIR: not kept: %s" % e)
        if os.path.exists(made):
            os.remove(made)


def main():
    store, name, out, command = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    key, state = inputs(command)
    entry = os.path.join(store, "mir", name, "%s.mir" % key)
    mir = kept(entry, key) if key else None
    how = "kept"
    if mir is None:
        how = "made"
        code = subprocess.call(command[:-1] + ["--output", out, command[-1]])
        if code:
            sys.exit(code if code > 0 else 1)
        with open(out, "rb") as f:
            mir = f.read()
        # Nothing is kept if a file changed meanwhile, as the MIR may not be of what was hashed.
        if key and (key, state) == inputs(command):
            keep(entry, key, mir)
    else:
        with open(out, "wb") as f:
            f.write(mir)
    print("library MIR: %s %s" % (name, how))


if __name__ == "__main__":
    main()
