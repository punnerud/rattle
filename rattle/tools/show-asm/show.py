#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""show.py TARGET FUNCTION: a function's source, its MIR and the ARM64 assembly that it became.

A viewing aid. Nothing here is checked, and the three parts aren't tied together line by line. README.md says more.
"""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "trace-back"))
import macho  # noqa: E402
import source as text  # noqa: E402
import mir  # noqa: E402

LIBRARY = "core,os,access,heap,global,alloc,std"
GENERATORS = {"baseline": ([], "baseline"), "quick": (["--quick"], "Quick"), "o3": (["--native-o3"], "O3")}


class Refused(Exception):
    pass


class Program:
    """An executable's functions: each symbol in its code, up to the next one."""

    def __init__(self, path):
        self.path = Path(path)
        try:
            self.image = image = macho.Image(path)
        except (OSError, ValueError, StopIteration, KeyError) as error:
            raise Refused(f"{path}: not a program that this can read ({error})")
        places = sorted({at for at, _ in image.names if image.has(at)})
        ends = dict(zip(places, places[1:] + [image.start + image.length]))
        image.functions = {n: (at, ends[at]) for at, n in image.names
                           if image.has(at) and not n.endswith((".thunk", ".shortcut"))}

    def resolve(self, wanted, own):
        names = self.image.functions
        if not any("::" in n for n in names):
            raise Refused(f"{self.path}: it has no symbols of Rattle functions (stripped, or not a Rattle program), "
                          "so no function can be found. Nothing is guessed.")
        if wanted in names:
            return wanted
        found = [n for n in names if n.endswith("::" + wanted)]
        if own:
            found = [n for n in found if n.split("::")[0] in own] or found
        if len(found) == 1:
            return found[0]
        if found:
            raise Refused(f"`{wanted}` names several functions: " + ", ".join(sorted(found)[:10]))
        near = difflib.get_close_matches(wanted, [n for n in names if not own or n.split("::")[0] in own], 5, 0.4)
        raise Refused(f"there is no function `{wanted}` in {self.path.name}" + (": near ones are " + ", ".join(near) if near else "")
                      + ". It may have been inlined, or never compiled because nothing calls it.")

    def shape(self, name):
        """The function's words, with each distance to outside it replaced by what it leads to."""
        image = self.image
        at, end = image.functions[name]
        out = macho.steps(image, name)
        for i, word in enumerate(out):
            if isinstance(word, int) and word >> 26 in (0b000101, 0b100101):
                target = at + 4 * i + 4 * macho.signed(word & 0x3FFFFFF, 26)
                out[i] = (word >> 26, target - at if at <= target < end else image.name_of(target))
        return out

    def disassembly(self, name):
        """[(address, text)] of the function, by `otool`."""
        start, end = (a + self.image.base for a in self.image.functions[name])
        run = subprocess.run(["/usr/bin/otool", "-tvV", str(self.path)], capture_output=True, text=True)
        if run.returncode:
            raise Refused("otool failed: " + run.stderr.strip()[:500])
        out = []
        for line in run.stdout.splitlines():
            m = re.match(r"([0-9a-f]{16})\s+(.*)", line)
            if m and start <= int(m[1], 16) < end:
                out.append((int(m[1], 16), " ".join(m[2].split())))
        return out

    def data_words(self, name):
        """The addresses of words in the code that hold a distance. `otool` prints them as instructions."""
        image = self.image
        return {a + image.base for a in macho.distances(image, name) if image.word(a) >> 26 != macho.BL}

    def calls(self, name):
        """{address: callee}, of the direct calls and of the jumps to other functions."""
        image = self.image
        at, end = image.functions[name]
        out = {a + image.base: to for a, to in macho.calls(image, name)}
        for a in range(at, end, 4):
            word = image.word(a)
            if word >> 26 == macho.BL:
                target = a + 4 * macho.signed(word & 0x3FFFFFF, 26)
                found = image.function_at(target)
                if found:
                    out[a + image.base] = found
        return out


def work_folder(args):
    if args.work:
        return Path(args.work).resolve()
    store = Path(os.environ.get("RATTLE_STORE") or Path.home() / "Library/Caches/rattle-mac")
    return store.resolve() / "show-asm" / hashlib.sha256(str(Path(args.source or args.target).resolve()).encode()).hexdigest()[:12]


def manifest_of(path, work):
    """A crates file: the given one, or one for a single source file."""
    path = Path(path).resolve()
    if path.suffix == ".crates":
        return path
    name = re.sub(r"\W", "_", path.stem)
    if not re.match(r"[A-Za-z_]", name) or name in LIBRARY.split(","):
        name = "program"
    out = work / "one.crates"
    out.write_text(f"{name} {path} std\n")
    return out


class Build:
    """The source, built by tools/rattle-mac/build.sh with one generator."""

    def __init__(self, source, generator, work, compiler):
        self.work, self.generator = work / generator, generator
        self.work.mkdir(parents=True, exist_ok=True)
        compiler = compiler or os.environ.get("RATTLE_BIN") or shutil.which("rattle")
        if not compiler or not Path(compiler).is_file():
            raise Refused("no compiler: name one with --compiler or RATTLE_BIN")
        self.rattle, self.source = Path(compiler).resolve(), source
        bash = next((b for b in ("/opt/homebrew/bin/bash", "/usr/local/bin/bash") if Path(b).exists()), "bash")
        program = self.work / "program"
        command = ["nice", bash, str(HERE.parent / "rattle-mac/build.sh"), str(manifest_of(source, work)), "-o", str(program),
                   "--work", str(self.work / "build"), "--jobs", "2", *GENERATORS[generator][0]]
        print(f"building with the {GENERATORS[generator][1]} generator (the first time takes some minutes)", file=sys.stderr)
        run = subprocess.run(command, capture_output=True, text=True, env={**os.environ, "RATTLE_BIN": str(self.rattle)})
        if run.returncode:
            raise Refused(f"the {GENERATORS[generator][1]} build failed:\n" + (run.stdout + run.stderr)[-3000:])
        self.program = Program(program)
        rows = [line.split() for line in (self.work / "build/rattle.crates").read_text().splitlines() if line.strip()]
        self.rows = [(r[0], r[1], r[2:]) for r in rows]
        self.own = {n for n, _, _ in self.rows} - set(LIBRARY.split(","))

    def definition(self, name):
        found = text.find("/", self.rows, name)
        if found:
            found["file"] = "/" + found["file"]
        return found

    def mir(self, name):
        """The crate's `mir` file, or why there is none."""
        crate = name.split("::")[0]
        row = next((r for r in self.rows if r[0] == crate), None)
        if row is None:
            raise Refused(f"no source for the crate {crate}")
        built = self.work / "build/last-build.json"
        if not built.exists():
            if self.generator == "baseline":
                raise Refused("the build left no list of the crates' interfaces")
            # Quick's and O3's builds keep none. MIR comes before any generator, so a baseline build's serves.
            return Build(self.source, "baseline", self.work.parent, str(self.rattle)).mir(name)
        stores = json.loads(built.read_text())
        keys = {r["crate"]: r.get("key") for r in stores["crates"]}
        digest = hashlib.sha256(self.rattle.read_bytes()).hexdigest()
        store = Path(os.environ.get("RATTLE_STORE") or Path.home() / "Library/Caches/rattle-mac") / f"store-{digest[:12]}"
        options = []
        for dep in (d for d in dict.fromkeys(["core", *row[2]]) if d != crate):
            where = store / "crates" / dep / str(keys.get(dep))
            options += ["--interface", str(where / f"{dep}.interface"),
                        "--codegen-interface", str(where / f"{dep}.codegen-interface")]
        out = self.work / f"{crate}.mir"
        command = [str(self.rattle), "mir", "--crate-name", crate, "--target", "aarch64-macos", "--library-crates", LIBRARY,
                   *options, "--output", str(out), row[1]]
        run = subprocess.run(["nice", *command], capture_output=True, text=True)
        if run.returncode:
            raise Refused("`rattle mir` failed: " + run.stderr.strip()[:800])
        return out.read_bytes()


def mir_text(build, name):
    try:
        data = build.mir(name)
        number, function = mir.find(data, name)
        return mir.show(name, function, mir.Names(data))
    except (Refused, mir.Unreadable) as why:
        return f"not shown: {why}"


def marks(program, name, definition, path):
    """{address: (line, column)} of the constants in baseline code that read as a place in this definition."""
    lines, out = path.read_text().splitlines(), {}
    for at, line, column in macho.places(program.image, name):
        if definition["first_line"] <= line <= definition["last_line"] and column <= len(lines[line - 1]) + 1:
            out[at + program.image.base] = (line, column)
    return out


def side_by_side(left, right, width=56):
    clip = lambda s: s if len(s) <= width else s[:width - 1] + ">"
    rows = max(len(left), len(right))
    left, right = left + [""] * (rows - len(left)), right + [""] * (rows - len(right))
    return "\n".join(f"{clip(a):<{width}} | {b}".rstrip() for a, b in zip(left, right))


def report(program, name, build, is_mapped, about):
    """The text for one function. `build` has its source, or is None."""
    out = ["A viewing aid. Nothing here is checked, so read it as a hint.", f"function:  {name}", *about]
    definition = build.definition(name) if build else None
    found, calls = {}, program.calls(name)
    if definition and is_mapped:
        found = marks(program, name, definition, Path(definition["file"]))
    data = program.data_words(name)
    listing = []
    for address, word in program.disassembly(name):
        note = []
        if address in data:
            note.append("data, not an instruction: a distance")
        if address in calls and calls[address] not in word:
            note.append("call " + calls[address])
        if address in found:
            note.append("reads as source line %d, column %d" % found[address])
        listing.append(f"{address:x}  {word}" + (("   ; " + "; ".join(note)) if note else ""))
    out.append("calls:     " + (", ".join(dict.fromkeys(calls.values())) or "no direct ones"))
    if not is_mapped:
        out.append("NOT MAPPED: no line of the source is tied to any instruction.")
    elif found:
        out.append("mapped:    only the instructions with a `;` note about a source line. Every other line and instruction isn't mapped.")
    else:
        out.append("mapped:    nothing. This code holds no source position, so no line is mapped to any instruction.")
    out.append("")
    if definition:
        lines = definition["text"].rstrip().splitlines()
        marked = {line for line, _ in found.values()}
        left = [f"{n:>4}{'*' if n in marked else ' '} {line.expandtabs(4)}" for n, line in enumerate(lines, definition["first_line"])]
        out.append(f"source: {definition['file']} (found by scanning the text, not by the compiler)")
        out.append("The two columns run on their own: a row does not pair a source line with an instruction.")
        out.append("")
        out.append(side_by_side(left, listing))
    else:
        out.append("source: not shown" + ("" if not build else " (no single definition of this name was found)"))
        out.append("")
        out += listing
    if build:
        out += ["", "MIR, as `rattle mir` writes it for this source. It isn't tied to the assembly line by line.", "",
                mir_text(build, name)]
    return "\n".join(out)


def is_program(path):
    with open(path, "rb") as f:
        return f.read(4) == b"\xcf\xfa\xed\xfe"


def run(args):
    target = Path(args.target)
    if not target.is_file():
        raise Refused(f"there is no file {target}")
    work = work_folder(args)
    work.mkdir(parents=True, exist_ok=True)
    if not is_program(target):
        build = Build(target, args.generator, work, args.compiler)
        name = build.program.resolve(args.function, build.own)
        label = GENERATORS[args.generator][1]
        about = [f"generator: {label} (this tool built the program from the source, with {build.rattle})"]
        is_mapped = args.generator == "baseline"
        if not is_mapped:
            about.append(f"           {label}'s code can't be mapped: it moves and joins code, and the MIR below is what it "
                         "started from, not what it compiled.")
        return report(build.program, name, build, is_mapped, about)
    program = Program(target)
    if not args.source:
        name = program.resolve(args.function, None)
        return report(program, name, None, False,
                      ["generator: not known. Give the program's source with --source to see source and MIR."])
    build = Build(args.source, "baseline", work, args.compiler)
    name = program.resolve(args.function, build.own)
    if name in build.program.image.functions and program.shape(name) == build.program.shape(name):
        return report(program, name, build, True,
                      [f"generator: baseline (the function's code is the same as a new baseline build of {args.source})"])
    return report(program, name, None, False,
                  ["generator: not known. A new baseline build of the source has other code for this function, so the program "
                   "comes from another source, another compiler, Quick or O3. Its source and MIR aren't shown."])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="show.py", description="A viewing aid: source, MIR and ARM64 assembly of a function.")
    parser.add_argument("target", help="a source file, a crates file, or a built program")
    parser.add_argument("function", help="such as `shop::total`, or `total` if only one function has that name")
    parser.add_argument("--source", help="for a built program: its source file or crates file")
    parser.add_argument("--generator", choices=GENERATORS, default="baseline", help="for a source: what builds it")
    parser.add_argument("--compiler", help="the native rattle (default: RATTLE_BIN, or on PATH)")
    parser.add_argument("--work", help="where builds are kept")
    args = parser.parse_args(argv)
    try:
        print(run(args))
    except Refused as why:
        print(f"show-asm: {why}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
