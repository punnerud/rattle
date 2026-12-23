# SPDX-License-Identifier: Apache-2.0
"""Builds a version of a program: its sources, copied, with the executable beside them.

It runs the compiler's own steps with the baseline generator, from a folder with relative paths, so the same
sources give the same code wherever they are. tools/rattle-mac/build.sh makes the standard library once.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
TREE = HERE.parent.parent
LIBRARY = "core os access heap global alloc std".split()
SOURCES = {".rt", ".rs", ".antt"}
FLAGS = ["--target", "aarch64-macos", "--library-crates", "core,os,access,heap,global,alloc,std"]


class Refused(Exception):
    """What a person or an LLM can act on. `next` says how."""

    def __init__(self, message, next=""):
        super().__init__(message)
        self.next = next


def run(command, cwd, timeout=300):
    try:
        done = subprocess.run(["nice", "-n", "10", *map(str, command)], cwd=cwd, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Refused(f"{Path(command[0]).name} took more than {timeout} s", "make the change smaller, or try again")
    return done.returncode, done.stdout.decode(errors="replace")


def digest(*parts):
    h = hashlib.sha256()
    for part in parts:
        h.update(len(part).to_bytes(8, "little") + part)
    return h.hexdigest()


def crates(manifest):
    """[(name, root, dependencies)] of a crates file, as tools/rattle-mac/README.md describes it."""
    rows = [line.split("#")[0].split() for line in Path(manifest).read_text().splitlines()]
    rows = [(name, root, deps) for name, root, *deps in filter(None, rows)]
    for name, root, _ in rows:
        if ":" in root or not re.fullmatch(r"\w+", name):
            raise Refused(f"{manifest}: only Rattle crates are supported, and {name} isn't one")
        if name[0] in "lL":  # Mach-O's linker takes such symbols for its own, and drops them.
            raise Refused(f"{manifest}: the names in crate {name} would be lost, since it starts with an L", "rename it")
    return rows


def files(source):
    return sorted(p for p in Path(source).rglob("*") if p.is_file())


def difference(old, new):
    names = sorted({str(p.relative_to(f)) for f in (old, new) for p in files(f)})
    out = []
    for name in names:
        a, b = ((f / name).read_text().splitlines() if (f / name).exists() else [] for f in (old, new))
        out += difflib.unified_diff(a, b, "old/" + name, "new/" + name, lineterm="")
    return "\n".join(out)


def copy_project(manifest, to):
    """Copies each crate's folder to `to`/NAME. Its root stays in src/."""
    manifest, to, rows = Path(manifest).resolve(), Path(to), []
    for name, root, deps in crates(manifest):
        root = (manifest.parent / root).resolve()
        folder = root.parent.parent
        for path in files(folder):
            relative = path.relative_to(folder)
            if path.suffix in SOURCES and relative.parts[0] in ("src", "specs", "proofs", "lemmas"):
                (to / name / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, to / name / relative)
        rows.append(" ".join([name, f"{name}/src/{root.name}", *deps]))
    (to / "program.crates").write_text("\n".join(rows) + "\n")


class Builder:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.rattle = Path(os.environ.get("RATTLE_BIN") or shutil.which("rattle") or "rattle").resolve()
        if not self.rattle.is_file():
            raise Refused("no compiler", "set RATTLE_BIN to the native rattle")
        self.compiler = hashlib.sha256(self.rattle.read_bytes()).hexdigest()
        self.library = self.folder / "library" / self.compiler[:16]
        self.seconds = {"compile": 0, "prove": 0}  # of the last build; nothing if it was built before

    def prepare(self):
        """The library's interfaces and objects, and the C half of the runtime."""
        if (self.library / "done").exists():
            return
        self.library.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            work = Path(work)
            (work / "empty.rt").write_text("fn main() -> u8 { 0 }\n")
            (work / "empty.crates").write_text("empty empty.rt std\n")
            bash = next((b for b in ("/opt/homebrew/bin/bash", "/usr/local/bin/bash") if Path(b).exists()), "bash")
            status, text = run([bash, TREE / "tools/rattle-mac/build.sh", "empty.crates", "-o", "empty", "--jobs", "2"],
                               work, 3600)
            if status:
                raise Refused("the standard library didn't build:\n" + text[-2000:])
            store = Path(re.search(r"store (\S+), work", text)[1])
            built = json.loads((work / "empty.build/last-build.json").read_text())
            keys = {row["crate"]: row["key"] for row in built["crates"]}
            for name in LIBRARY:
                for kind, suffix in (("interface", "rti"), ("codegen-interface", "rtc"), ("object", "rto")):
                    shutil.copyfile(store / "crates" / name / keys[name] / f"{name}.{kind}", self.library / f"{name}.{suffix}")
        runtime = TREE / "compiler/backend/runtime/darwin"
        for path in (*(runtime / f"{n}.c" for n in ("shim", "threads", "entry")), HERE / "traceable/frames.c", HERE / "traceable/probe.c"):
            status, text = run(["cc", "-arch", "arm64", "-O2", "-c", path, "-o", self.library / f"{path.stem}.o"], self.library)
            if status:
                raise Refused(text)
        (self.library / "done").touch()

    def key(self, source):
        parts = [self.compiler.encode(), *(HERE / f"traceable/{n}.c" for n in ("frames", "probe"))]
        parts[1:] = [p.read_bytes() for p in parts[1:]]
        for path in files(source):
            parts += [str(path.relative_to(source)).encode(), path.read_bytes()]
        return digest(*parts)[:16]

    def options(self, name, deps, folder, library_only=False):
        out = []
        for dep in dict.fromkeys(["core", *deps]):
            where = self.library if dep in LIBRARY else folder
            out += ["--interface", where / f"{dep}.rti", "--codegen-interface", where / f"{dep}.rtc"]
        return out

    def compile(self, source, out, is_dev=True, has_probe=False):
        """Writes the program to `out`/program. Paths in messages count from `source`."""
        self.prepare()
        source, out = Path(source).resolve(), Path(out).resolve()
        rows, feature = crates(source / "program.crates"), ["--feature", "traceable/dev"] if is_dev else []
        for name, root, deps in rows:
            common = ["--crate-name", name, *FLAGS, *feature, *self.options(name, deps, out)]
            for step in (["interface", "--codegen-output", out / f"{name}.rtc", "--output", out / f"{name}.rti"],
                         ["object", "--baseline", "--output", out / f"{name}.rto"]):
                status, text = run([self.rattle, *step, *common, root], source)
                if status:
                    raise Refused(text.strip()[:6000], "fix the error with `edit`, then `build` again")
        objects = [self.library / f"{n}.rto" for n in LIBRARY] + [out / f"{n}.rto" for n, _, _ in rows]
        status, text = run([self.rattle, "link", "--unproved", *FLAGS, "--crate-name", rows[-1][0],
                            "--output", out / "program.o", *objects], source)
        if status:
            raise Refused(text.strip()[:6000])
        native = ["shim.o", "threads.o", "entry.o"] + ["frames.o"] * is_dev + ["probe.o"] * has_probe
        status, text = run(["cc", "-arch", "arm64", "program.o", *(self.library / n for n in native),
                            "-Wl,-e,_rattle_darwin_main", "-o", "program"], out)
        if status:
            raise Refused(text.strip()[:6000])
        for path in [*out.glob("*.rt?"), out / "program.o"]:
            path.unlink()

    def mir(self, source, crate, out):
        """Writes one crate's MIR, in the compiler's own format."""
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            rows = crates(Path(source) / "program.crates")
            for name, root, deps in rows:
                common = ["--crate-name", name, *FLAGS, "--feature", "traceable/dev", *self.options(name, deps, Path(work))]
                if name == crate:
                    return run([self.rattle, "mir", *common, "--output", out, root], source)[0] == 0
                run([self.rattle, "interface", "--codegen-output", f"{work}/{name}.rtc", "--output",
                     f"{work}/{name}.rti", *common, root], source)
        return False

    def prove(self, source):
        """Proves each crate that has a proofs/ folder. Gives those names."""
        proved, given = [], []
        for name, root, deps in crates(Path(source) / "program.crates"):
            if not (Path(source) / name / "proofs").is_dir():
                continue
            parts = [p for f in files(Path(source) / name) for p in (str(f.relative_to(source)).encode(), f.read_bytes())]
            done = self.folder / "proved" / digest(self.compiler.encode(), *parts)
            given.append(f"{name}={Path(source).resolve() / name}" + "".join("," + d for d in deps if d != "core"))
            if not done.exists():
                cache = os.environ.get("RATTLE_PROVE_CACHE") or self.folder / "prove-cache"
                with tempfile.TemporaryDirectory(dir=self.folder) as work:
                    status, text = run(["bash", TREE / "tools/prove/rattle-prove", "--rattle", self.rattle, "--source", TREE,
                                        "--threads", "2", "--cache", cache, "--work", f"{work}/proofs",
                                        "--target", "aarch64-macos", "--prove-only", *given], work, 1800)
                if status:
                    text = "\n".join(l for l in text.splitlines() if not l.startswith("rattle-prove: rattle "))
                    raise Refused("a contract isn't proved:\n" + text.replace(str(Path(source).resolve()) + "/", "")[:5000],
                                  "fix the code so that its contract holds, or its proof, then `build` again")
                done.parent.mkdir(exist_ok=True)
                done.touch()
            proved.append(name)
        return proved

    def version(self, source):
        """The version of these sources: a folder with source/, program and version.json. Built once."""
        key = self.key(source)
        final = self.folder / "versions" / key
        if (final / "version.json").exists():
            return final
        final.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=final.parent) as work:
            new = Path(work) / "new"
            shutil.copytree(source, new / "source")
            began = time.monotonic()
            self.compile(new / "source", new)
            compiled = time.monotonic()
            proved = self.prove(new / "source")
            self.seconds = {"compile": round(compiled - began, 1), "prove": round(time.monotonic() - compiled, 1)}
            facts = {"version": key, "compiler": self.compiler, "proved": proved,
                     "program": hashlib.sha256((new / "program").read_bytes()).hexdigest()}
            (new / "version.json").write_text(json.dumps(facts))
            if not final.exists():
                new.rename(final)
        return final

    def probed(self, version):
        """The same version with its calls recorded, and the names of the recorded functions."""
        import probe
        folder = Path(version) / "probed"
        if not (folder / "calls.json").exists():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir()
            self.compile(Path(version) / "source", folder, has_probe=True)
            own = {n for n, _, _ in crates(Path(version) / "source/program.crates")} - {"traceable"}
            (folder / "calls.json").write_text(json.dumps(probe.instrument(folder / "program", own)))
        return folder / "program", json.loads((folder / "calls.json").read_text())
