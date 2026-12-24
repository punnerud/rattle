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
import signal
import subprocess
import tempfile
import threading
import time

from macho import Image

HERE = Path(__file__).resolve().parent
TREE = Path(os.environ.get("TRACE_BACK_TREE") or HERE.parent.parent)  # rattle/ of the compiler's release: its library and build tools
LIBRARY = "core os access heap global alloc std".split()
SOURCES = {".rt", ".rs", ".antt"}
FLAGS = ["--target", "aarch64-macos", "--library-crates", "core,os,access,heap,global,alloc,std"]


class Refused(Exception):
    """What a person or an LLM can act on. `next` says how."""

    def __init__(self, message, next=""):
        super().__init__(message)
        self.next = next


class Unwanted(Refused):
    pass


STOPPED = threading.Event()  # this process ends, so nobody wants any result


def end_group(process):
    """The command and what it started. It gets time to clean up, since rattle-prove holds a lock on its cache."""
    for number in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, number)
        except (ProcessLookupError, PermissionError):  # it has ended
            return
        try:
            process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass


def run(command, cwd, timeout=300, is_wanted=lambda: True):
    """Ends the command, and what it started, after `timeout` seconds or when nobody wants its result any more."""
    end = time.monotonic() + timeout
    with subprocess.Popen(["nice", "-n", "10", *map(str, command)], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as process:
        while True:
            try:
                text, _ = process.communicate(timeout=0.5)
                return process.returncode, text.decode(errors="replace")
            except subprocess.TimeoutExpired:
                is_late = time.monotonic() > end
                if is_late or STOPPED.is_set() or not is_wanted():
                    end_group(process)
                    if is_late:
                        raise Refused(f"{Path(command[0]).name} took more than {timeout} s", "make the change smaller, or try again")
                    raise Unwanted("nobody wants it any more")
            except BaseException:
                end_group(process)
                raise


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
    return rows


def find_manifest():
    """The crates file of the folder that a command is given in."""
    found = sorted(Path.cwd().glob("*.crates"))
    if len(found) != 1:
        raise Refused(f"there {'are several crates files' if found else 'is no crates file'} in this folder", "name the program's crates file")
    return found[0]


def run_folder(manifest):
    """Where a program's versions, state and socket are, unless --folder says otherwise. The path of a socket has to be short."""
    store = Path(os.environ.get("RATTLE_STORE") or Path.home() / "Library/Caches/rattle-mac")
    manifest = Path(manifest).resolve()
    return store.resolve() / "live" / f"{re.sub(r'[^A-Za-z0-9]', '-', manifest.parent.name)[:20]}-{digest(str(manifest).encode())[:8]}"


def files(source):
    return sorted(p for p in Path(source).rglob("*") if p.is_file())


def difference(old, new):
    names = sorted({str(p.relative_to(f)) for f in (old, new) for p in files(f)})
    out = []
    for name in names:
        a, b = ((f / name).read_text().splitlines() if (f / name).exists() else [] for f in (old, new))
        out += difflib.unified_diff(a, b, "old/" + name, "new/" + name, lineterm="")
    return "\n".join(out)


def crate_files(folder):
    return [p for part in ("src", "specs", "proofs", "lemmas") for p in files(folder / part) if p.suffix in SOURCES]


def project_state(manifest):
    """Changes when a file of the project is saved, whatever is in it."""
    found = [Path(manifest)]
    for _, root, _ in crates(manifest):
        found += crate_files((Path(manifest).parent / root).resolve().parent.parent)
    return [(str(p), s.st_mtime_ns, s.st_size) for p in found for s in [p.stat()]]


def copy_project(manifest, to):
    """Copies each crate's folder to `to`/NAME. Its root stays in src/."""
    manifest, to, rows = Path(manifest).resolve(), Path(to), []
    for name, root, deps in crates(manifest):
        root = (manifest.parent / root).resolve()
        folder = root.parent.parent
        for path in crate_files(folder):
            relative = path.relative_to(folder)
            (to / name / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, to / name / relative)
        rows.append(" ".join([name, f"{name}/src/{root.name}", *deps]))
    (to / "program.crates").write_text("\n".join(rows) + "\n")


OBJECTS = 200  # compiled crates that are kept


def put(new, final):
    """Moves a finished folder to its place. False if another session, or the trial, made the same one first."""
    try:
        new.rename(final)
        return True
    except OSError:
        if not final.is_dir():
            raise
        return False


class Builder:
    def __init__(self, folder, threads=2):
        self.folder, self.threads, self.is_wanted = Path(folder), threads, lambda crate: True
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
        keys = {}
        for name, root, deps in rows:
            parts = [p for f in files(source / name) for p in (str(f.relative_to(source)).encode(), f.read_bytes())]
            keys[name] = digest(self.compiler.encode(), " ".join([name, root, *FLAGS, *feature, *deps]).encode(),
                                *(keys[d].encode() for d in deps if d in keys), *parts)[:32]
            kept = self.folder / "objects" / keys[name]
            if kept.is_dir():  # the same crate, on the same ones
                for path in kept.iterdir():
                    shutil.copyfile(path, out / path.name)
                os.utime(kept)
                continue
            common = ["--crate-name", name, *FLAGS, *feature, *self.options(name, deps, out)]
            for step in (["interface", "--codegen-output", out / f"{name}.rtc", "--output", out / f"{name}.rti"],
                         ["object", "--baseline", "--output", out / f"{name}.rto"]):
                status, text = run([self.rattle, *step, *common, root], source)
                if status:
                    raise Refused(text.strip()[:6000], "fix the error with `edit`, then `build` again")
            kept.parent.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=kept.parent) as work:
                new = Path(work) / "new"
                new.mkdir()
                for suffix in ("rti", "rtc", "rto"):
                    shutil.copyfile(out / f"{name}.{suffix}", new / f"{name}.{suffix}")
                put(new, kept)
        for old in sorted((p for p in (self.folder / "objects").iterdir() if len(p.name) == 32), key=lambda p: -p.stat().st_mtime)[OBJECTS:]:
            shutil.rmtree(old, ignore_errors=True)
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
        if not any(n.split("::")[0] in keys for n in Image(out / "program").functions):
            raise Refused("this compiler's code has other stack frames than trace-back reads",
                          "use the compiler that came with this trace-back, or one that build-native.sh makes with no option "
                          "for another encoder")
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

    def proofs(self, source):
        """The name of each proof that a source needs, by crate. It changes when the crate does."""
        out = {}
        for name, _, _ in crates(Path(source) / "program.crates"):
            if (Path(source) / name / "proofs").is_dir():
                parts = [p for f in files(Path(source) / name) for p in (str(f.relative_to(source)).encode(), f.read_bytes())]
                out[name] = digest(self.compiler.encode(), *parts)
        return out

    def prove(self, source):
        """Proves each crate that has a proofs/ folder. Gives those names."""
        proved, given, names = [], [], self.proofs(source)
        for name, root, deps in crates(Path(source) / "program.crates"):
            if name not in names:
                continue
            done = self.folder / "proved" / names[name]
            given.append(f"{name}={Path(source).resolve() / name}" + "".join("," + d for d in deps if d != "core"))
            if not done.exists():
                cache = os.environ.get("RATTLE_PROVE_CACHE") or self.folder / "prove-cache"
                with tempfile.TemporaryDirectory(dir=self.folder) as work:
                    status, text = run(["bash", TREE / "tools/prove/rattle-prove", "--rattle", self.rattle, "--source", TREE,
                                        "--threads", str(self.threads), "--cache", cache, "--work", f"{work}/proofs",
                                        "--target", "aarch64-macos", "--prove-only", *given], work, 1800, lambda: self.is_wanted(done.name))
                if status:
                    text = "\n".join(l for l in text.splitlines() if not l.startswith("rattle-prove: rattle "))
                    fault = Refused("a contract isn't proved:\n" + text.replace(str(Path(source).resolve()) + "/", "")[:5000],
                                  "fix the code so that its contract holds, or its proof, then `build` again")
                    fault.crate = name
                    raise fault
                done.parent.mkdir(exist_ok=True)
                done.touch()
            proved.append(name)
        return proved

    def finish(self, version):
        """Proves what a compiled version still waits for. If that fails, it stays as it is."""
        path = version / "version.json"
        facts = json.loads(path.read_text())
        if facts.pop("to_prove", None):
            began = time.monotonic()
            facts["proved"] = self.prove(version / "source")
            self.seconds["prove"] = round(time.monotonic() - began, 1)
            new = path.with_suffix(".new")
            new.write_text(json.dumps(facts))
            new.replace(path)
        return version

    def version(self, source, is_proved=True):
        """The version of these sources: a folder with source/, program and version.json. Built once.

        With `is_proved` false it's only compiled, and `to_prove` names the crates with contracts that nobody has checked.
        """
        key = self.key(source)
        final = self.folder / "versions" / key
        if (final / "version.json").exists():
            return self.finish(final) if is_proved else final
        final.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=final.parent) as work:
            new = Path(work) / "new"
            shutil.copytree(source, new / "source")
            began = time.monotonic()
            self.compile(new / "source", new)
            compiled = time.monotonic()
            proved = self.prove(new / "source") if is_proved else []
            self.seconds = {"compile": round(compiled - began, 1), "prove": round(time.monotonic() - compiled, 1)}
            waits = [n for n, _, _ in crates(new / "source/program.crates") if (new / "source" / n / "proofs").is_dir()]
            facts = {"version": key, "compiler": self.compiler, "proved": proved, **({} if is_proved or not waits else {"to_prove": waits}),
                     "program": hashlib.sha256((new / "program").read_bytes()).hexdigest()}
            (new / "version.json").write_text(json.dumps(facts))
            if not put(new, final) and is_proved:  # the other one may lack the proof
                seconds = self.seconds
                self.finish(final)  # it finds the proofs that were just made
                self.seconds = seconds
        return final

    def probed(self, version):
        """The same version with its calls recorded, and the names of the recorded functions."""
        import probe
        folder = Path(version) / "probed"
        if not (folder / "calls.json").exists():
            with tempfile.TemporaryDirectory(dir=self.folder) as work:
                new = Path(work) / "new"
                new.mkdir()
                self.compile(Path(version) / "source", new, has_probe=True)
                own = {n for n, _, _ in crates(Path(version) / "source/program.crates")} - {"traceable"}
                (new / "calls.json").write_text(json.dumps(probe.instrument(new / "program", own)))
                put(new, folder)
        return folder / "program", json.loads((folder / "calls.json").read_text())
