#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""std_items.py [LIBRARY]: checks that a portable program sees the same std on a Mac as on Linux.

It reads each public item of std in LIBRARY (this tree's `library` by default) and in the std that `lay_std.py` lays for
a Mac: its path, and its signature without contracts. Outside `std::os::linux`, `std::os::macos` and `std::os::darwin`,
the two must be the same but for what `std_items.txt`, beside this file, lists with a reason. It fails if an item differs
and isn't listed, or if a listed item doesn't differ."""
import os
import re
import sys
import tempfile

import lay_std

SYSTEMS = ("os::linux", "os::macos", "os::darwin")
OWN = ("intrinsics.rt", "sys.rt", "sys.rs", "sys/")  # std's own, which no program can name
CONTRACT = re.compile(r"\s(requires|ensures|always|decreases|panics_only_if|spec)\b")
TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])\'|.', re.S)


def stripped(text):
    """Without comments, and with no braces or semicolons left in literals."""
    out = []
    for m in TOKEN.finditer(text):
        t = m.group()
        if t.startswith("//") or t.startswith("/*"):
            out.append(" ")
        elif len(t) > 1:
            out.append(t[0] + re.sub(r"[{};]", "_", t[1:-1]) + t[-1])
        else:
            out.append(t)
    return "".join(out)


def blocks(text):
    """The text's items: (header, body), where body is None for an item that ends with `;` or `,`."""
    at, start, depth = 0, 0, 0
    while at < len(text):
        c = text[at]
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif c == ";" and depth == 0:
            yield text[start:at], None
            start = at + 1
        elif c == "{":
            close, level = at, 0
            while close < len(text):
                level += {"{": 1, "}": -1}.get(text[close], 0)
                if level == 0:
                    break
                close += 1
            header = text[start:at]
            # A contract's braces belong to the header: the body is the block that no clause opens.
            clause = re.search(r"(\b(requires|ensures)(\s+[a-z_]+)?|\balways\s+[a-z]+|\b(decreases|panics_only_if|spec))\s*$", header)
            if clause or depth:
                at = close + 1
                continue
            yield header, text[at + 1:close]
            start = at = close + 1
            continue
        at += 1


def normal(header):
    header = CONTRACT.split(header)[0]
    # A tuple struct's private fields are no part of what a program sees.
    header = re.sub(r"^(\s*pub struct \w+(<[^(]*>)?)\((?!\s*pub\b).*\)", r"\1", header, flags=re.S)
    return re.sub(r"\s*([(),:<>\[\]&=+])\s*", r"\1", " ".join(header.split())).replace(",)", ")")


def items(text, path, found, in_trait=False):
    for header, body in blocks(text):
        attributes = re.findall(r"#!?\[(?:[^\[\]]|\[[^\]]*\])*\]", header)
        if any('target_os = "macos"' in a for a in attributes) and found.system == "linux":
            continue
        if any('target_os = "linux"' in a for a in attributes) and found.system == "macos":
            continue
        for a in attributes:
            header = header.replace(a, " ")
        words = normal(header)
        public = words.startswith("pub ") or in_trait
        mod = re.match(r"(pub )?mod (\w+)", words)
        if mod and body is not None:
            if mod.group(1):
                found.add(path, words)
            items(body, path + [mod.group(2)], found)
        elif re.match(r"(unsafe )?impl\b", words) and body is not None:
            # A trait's implementation is public through the trait; its own items are the trait's.
            found.add(path, words) if " for " in words else items(body, path + [words], found)
        elif public:
            if body is not None and re.match(r"pub (unsafe )?trait\b", words):
                found.add(path, words)
                items(body, path + [words], found, in_trait=True)
            elif body is not None and re.match(r"pub enum\b", words):
                found.add(path, words + " {" + normal(body) + "}")
            elif body is not None and re.match(r"pub (struct|union)\b", words):
                fields = [normal(f) for f in body.split(",") if normal(f).startswith("pub ")]
                found.add(path, words + (" {" + ",".join(fields) + "}" if fields else ""))
            else:
                found.add(path, words)


class Found:
    def __init__(self, system):
        self.system, self.all = system, set()

    def add(self, path, words):
        self.all.add("::".join(path) + " | " + words if path else words)


def public_items(std, system):
    found = Found(system)
    src = os.path.join(std, "src")
    for at, folders, names in os.walk(src):
        for name in names:
            rel = os.path.relpath(os.path.join(at, name), src)
            if not name.endswith((".rt", ".rs")) or rel.startswith(OWN):
                continue
            path = rel[:-3].split(os.sep)
            if path == ["lib"]:
                path = []
            if "::".join(path).startswith(SYSTEMS):
                continue
            with open(os.path.join(at, name)) as f:
                items(stripped(f.read()), path, found)
    return {i for i in found.all if not re.match(r"os \| pub mod (linux|macos|darwin)$", i)}


def main():
    here = os.path.dirname(os.path.realpath(__file__))
    library = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "../../library")
    with tempfile.TemporaryDirectory() as laid:
        lay_std.lay(laid, library)
        mac = public_items(os.path.join(laid, "std"), "macos")
    with tempfile.TemporaryDirectory() as linux:
        # The same walk for Linux: LIBRARY as it is, without the Mac's folder.
        for f in lay_std.files(os.path.join(library, "std"), ("macos",)):
            os.makedirs(os.path.dirname(os.path.join(linux, f)), exist_ok=True)
            os.symlink(os.path.realpath(os.path.join(library, "std", f)), os.path.join(linux, f))
        other = public_items(linux, "linux")
    differs = {"-" + i for i in other - mac} | {"+" + i for i in mac - other}
    listed = set()
    with open(os.path.join(here, "std_items.txt")) as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                listed.add(line.rstrip("\n"))
    for i in sorted(differs - listed):
        print("differs and isn't listed: " + i)
    for i in sorted(listed - differs):
        print("listed, but doesn't differ: " + i)
    print(f"std's public items: {len(other)} on Linux, {len(mac)} on a Mac, {len(differs & listed)} listed differences")
    sys.exit(1 if differs != listed else 0)


if __name__ == "__main__":
    main()
