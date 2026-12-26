# SPDX-License-Identifier: Apache-2.0
"""Expand every upstream test target at the pinned revision and run those that this Mac can run.

Unlike check.py, which counts call sites, this evaluates each BUILD.bazel, so a comprehension gives all
its targets. A program_test gives one row per upstream variant: `baseline` and `dev` run native programs
from the two code generators, `interpret` runs the MIR. Resumable: a row in OUT/verdicts.tsv is kept.

The interpreter models Linux's system calls and not libSystem, so for `interpret` std is compiled with
`--feature std/linux-calls`, as tools/prove/rattle-prove proves it. Native programs get the Mac's std.
"""
import argparse
import collections
import concurrent.futures
import csv
import fnmatch
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/rattle-mac"))
import c_halves  # noqa: E402
import lay_std  # noqa: E402
UPSTREAM = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
BASH = "/opt/homebrew/bin/bash"
PANICKED, OVERFLOWED = 132, 133
DARWIN = Path(__file__).resolve().parent / "darwin"
# Tests that state a fact about Linux. The original still runs and gets its own verdict. The extra variant
# `darwin` runs the same Rattle program with the attribute replaced, or with C sources from darwin/, and
# `darwin-dev` does that with the other code generator.
# What `tests/library/io:extensions` does with abstract names, which the Mac's variant leaves out.
EXTENSIONS_ABSTRACT = """    let address = SocketAddr::from_abstract_name(b"a\\0b")?;
    println!("{:?} {:?} {}", address.as_abstract_name(), address.as_pathname(), address.is_unnamed());
    println!("{:?}", SocketAddr::from_pathname("a")?.as_abstract_name());
    println!("{:?}", SocketAddr::from_abstract_name([1; 108]).map_err(|error| error.to_string()).err());
    println!("{}", SocketAddr::from_abstract_name([1; 107]).is_ok());
"""
ADAPTED = {
    "tests/ffi/callbacks:callbacks": {},
    "tests/ffi/environment:cleared": {},
    "tests/ffi/environment:replaced": {},
    "tests/ffi/late_return:late_return": {},
    "tests/ffi/two_words:two_words": {},
    # XNU reports a guard page as SIGBUS.
    "tests/ffi/overflow:overflow": {"status": 138},
    # Apple's convention passes variadic arguments on the stack, so snprintf has to be declared as variadic.
    "tests/ffi/values:values": {"root": ROOT / "tests/ffi/values/src/main.rt"},
    # APFS refuses a file name that is not UTF-8, so this one is.
    # And a loop of links is error 62 there.
    "tests/library/paths:tree": {"root_text": (r'b"\xff"', r'b"\xc3\xbf"'),
                                 "expected_text": [(r"\xFF", "\u00ff"), ("Err(Some(40))", "Err(Some(62))")]},
    "tests/library/process:variables": {"expected_text": ("x86_64 lib .so so", "aarch64 lib .dylib dylib")},
    # std::os::linux's trait of a file's status becomes macOS's, abstract socket names are Linux's alone, and
    # /dev/null is device 3:2, which macOS numbers 3 << 24 | 2.
    "tests/library/io:extensions": {
        "root_text": [("os::linux::fs::MetadataExt", "os::macos::fs::MetadataExt"),
                      ("use std::os::linux::net::SocketAddrExt;\n", ""),
                      ("use std::os::unix::net::SocketAddr;\n", ""),
                      (EXTENSIONS_ABSTRACT, "")],
        "expected_text": [("259 259", "50331650 50331650"),
                          ('Some([97, 0, 98]) None false\nNone\nSome("abstract socket name must be shorter than SUN_LEN")'
                           '\ntrue\n', "")]},
    # macOS sends to a group from 127.0.0.1 only with IP_MULTICAST_IF, which std has no call for, and by a route that
    # a Mac may not have. So no datagram is sent; joining, leaving and the options are checked.
    "tests/library/net:options": {
        "root_text": [('    sender.send_to(&[1], (group, port))?;\n', ""), ('    sender.send_to(&[2], (group, port))?;\n', ""),
                      ('    let mut received = [0; 1];\n    member.recv(&mut received)?;\n    println!("{received:?}");\n', "")],
        "expected_text": ("[2]\n", "")},
    # std::os::linux's dup2 is macOS's.
    **{f"tests/library/{name}": {"root_text": ("use std::os::linux;", "use std::os::macos as linux;")}
       for name in ("formatting:failed_impl", "formatting:failed_print", "io:failed_writes")},
    # macOS knows 41 and 58.
    "tests/library/io:unknown_codes": {"root_text": ("[41, 58,", "[141, 158,"),
                                       "output_file": ROOT / "tests/library/io/unknown_codes.macos.stdout"},
    # Its limit on addresses finds stacks that are never freed. macOS has none, so this checks only the rest.
    "tests/ffi/threads:threads": {"ulimits": ["-s 8192"]},
    # The system's numbers are macOS's: ECONNREFUSED 61, EADDRINUSE 48, EAGAIN 35, ELOOP 62.
    "tests/library/io:streams": {"root_text": ("from_raw_os_error(111)", "from_raw_os_error(61)"),
                                 "expected_text": ("111", "61")},
    "tests/library/net:sockets": {"expected_text": [("code: 98,", "code: 48,"), ("code: 11,", "code: 35,"),
                                                    ("code: 111,", "code: 61,"),
                                                    ("code: 89,", "code: 39,"), ("code: 107,", "code: 57,"),
                                                    ("Transport endpoint is not connected", "Socket is not connected")]},
    # A Unix socket's path holds 103 bytes on macOS.
    "tests/library/net:unix_names": {"root_text": ("[0, 1, 107, 108]", "[0, 1, 103, 104]"),
                                     "expected_text": [("107", "103"), ("108", "104")]},
    # `custom_flags` takes the system's own numbers, and these are macOS's.
    "tests/library/paths:flags": {"root_text": [("O_CREAT: i32 = 0o100;", "O_CREAT: i32 = 0x200;"),
                                                ("O_DIRECTORY: i32 = 0o200000;", "O_DIRECTORY: i32 = 0x100000;"),
                                                ("O_NOFOLLOW: i32 = 0o400000;", "O_NOFOLLOW: i32 = 0x100;")],
                                  "expected_text": ("Some(Some(40))", "Some(Some(62))")},
    # The message names the host.
    "tests/language/errors:target_test": {"expected_text": ("x86_64-linux", "aarch64-macos")},
}
# These state facts about Linux: their native rows are skipped, and say which variant stands for them on a Mac.
LINUX_ONLY = {
    "tests/library/paths:tree": "a file name that is not UTF-8",
    "tests/library/io:extensions": "std::os::linux, abstract socket names, Linux's device numbers",
    "tests/library/process:variables": "x86-64 Linux's constants",
    "tests/library/io:streams": "Linux's error numbers",
    "tests/library/net:sockets": "Linux's error numbers",
    "tests/library/net:unix_names": "a socket path of 107 bytes",
    "tests/library/paths:flags": "Linux's open flags",
    "tests/library/net:options": "Linux's choice of interface for a multicast from 127.0.0.1",
    "tests/library/io:unknown_codes": "codes that Linux has no name for",
    "tests/library/formatting:failed_impl": "std::os::linux's dup2",
    "tests/library/formatting:failed_print": "std::os::linux's dup2",
    "tests/library/io:failed_writes": "std::os::linux's dup2",
} | {f"tests/programs/linux/{name}:{name}": "calls std::os::linux" for name in
     ("exists", "options", "others", "sockets", "tcp", "unclaimed")}
# Seconds for `rattle interpret` to run a program. `sorts` takes 5 minutes on an M3 Pro, and twice that on a busy one.
INTERPRET_LIMIT = 600
INTERPRET_LIMITS = {"tests/library/sorting:sorts": 1800}
STATUSES = ("pass", "fail", "skip", "unrun")
STD = ["core", "os", "access", "global", "alloc", "heap", "std"]
LIBRARY = STD + ["arena", "bump"]  # the library crates that tests name


# --- evaluating BUILD files ----------------------------------------------------------------------------

class Names(dict):
    """The globals of a BUILD file. Any rule that is not defined here is recorded by its name."""

    def __init__(self, folder, package, targets):
        super().__init__(PANICKED=PANICKED, OVERFLOWED=OVERFLOWED, load=self.load, glob=self.glob,
                         package=lambda **_: None, exports_files=lambda *_, **__: None, Label=str)
        self.folder, self.package, self.targets = folder, package, targets

    def load(self, _file, *names, **renamed):
        for local, name in [(n, n) for n in names] + list(renamed.items()):
            if name not in ("PANICKED", "OVERFLOWED"):
                self[local] = self.rule(name)

    def rule(self, kind):
        def record(name=None, **attributes):
            line = sys._getframe(1).f_lineno
            self.targets[f"{self.package}:{name}"] = dict(attributes, name=name, kind=kind, line=line,
                                                         package=self.package, folder=self.folder)
        return record

    def glob(self, include, exclude=(), **_):
        found = set()
        for pattern in include:
            found |= {str(p.relative_to(self.folder)) for p in self.folder.glob(pattern) if p.is_file()}
        return sorted(f for f in found if not any(fnmatch.fnmatch(f, e) for e in exclude))

    def __missing__(self, key):
        if hasattr(__builtins__, key):
            return getattr(__builtins__, key)
        self[key] = self.rule(key)
        return self[key]


def evaluate(top):
    targets = {}
    for build in sorted(top.glob("tests/**/BUILD.bazel")):
        package = str(build.parent.relative_to(top))
        exec(compile(build.read_text(), str(build), "exec"), Names(build.parent, package, targets))
    for t in targets.values():
        if t["kind"] == "genrule" and not t.get("srcs"):  # the inputs of programs/quadratic/solve
            command = re.sub(r"\$\(location (\w+)\)", r"\1", t["cmd"]).replace("$$", "$")
            subprocess.run([BASH, "-c", command], cwd=t["folder"], check=True)
    return targets


def absolute(label, package):
    """//a/b, //a/b:c, :c and c as a/b:c."""
    if label.startswith("//"):
        label = label[2:]
        return label if ":" in label else f"{label}:{label.rsplit('/', 1)[-1]}"
    return f"{package}:{label.lstrip(':')}"


# --- classifying ---------------------------------------------------------------------------------------

def pairs(text):
    """One (old, new) pair of ADAPTED's, or a list of them."""
    return [text] if isinstance(text, tuple) else text


def rows(targets):
    """(suite, label, rule, variant) of every test that Bazel would declare from these files."""
    for label, t in targets.items():
        kind = t["kind"]
        if not kind.endswith("_test"):
            continue
        suite = label.split("/")[1].split(":")[0]
        if label in ADAPTED:
            yield suite, label, kind, "darwin"
            if kind == "program_test":
                yield suite, label, kind, "darwin-dev"
        if kind != "program_test":
            yield suite, label, kind, "-"
            if kind == "sh_test" and has_o3_program(t):
                yield suite, label, kind, "without-o3"
            continue
        yield suite, label, kind, "baseline"
        if not t.get("o3") and not t.get("baseline"):
            yield suite, label, kind, "dev"
        if t.get("interpret", True) and not t.get("input"):
            yield suite, label, kind, "interpret"
            yield suite, label, kind, "interpret-darwin"
        if t.get("optimize_too"):
            yield suite, label, kind, "o3"
            yield suite, label, kind, "o3_crates"


def has_o3_program(t):
    return any(".o3" in d for d in t.get("args", []))


def excluded(t, variant):
    """Why a test cannot say anything about this port, or None. Only facts about the target go here."""
    if str(t.get("processor", "")).startswith("x86-64"):
        return "skip", f"needs an x86 processor ({t['processor']})"
    if t["kind"] == "realigned_test":
        return "skip", "rewrites x86_64-linux ELF objects"
    if t["package"] == "tests/deep":
        return "skip", "its generator targets x86_64-linux"
    if t["kind"] == "joined_test":
        return "skip", "joins an ELF image; tests/rattle-mac/library covers the Mach-O library"
    if t["kind"] == "proves_test":
        return "skip", "reads Bazel's action graph"
    if variant.startswith("o3") or t.get("o3"):
        return "unrun", "the O3 backend is experimental and has its own checks"
    if t["kind"] == "logic_test":
        return "unrun", "see scripts.py"
    if t["kind"] == "theorem_test":
        return "unrun", "only builds a theorem, which this script does not"
    if t["kind"] == "sh_test":
        if t["package"] == "tests/ffi/images":
            return "skip", "joins an ELF image; tests/rattle-mac/library covers the Mach-O library"
        if any(d.startswith("//bazel:") or d.endswith(".dev") for d in t["data"]):
            return "skip", "tests a script of Bazel's rules"
        if variant == "-" and has_o3_program(t):
            return "unrun", "one of its programs is built at -O3; the without-o3 row leaves that one out"
    return None


# --- building and running ------------------------------------------------------------------------------

class Failed(Exception):
    pass


class Unsupported(Exception):
    pass


class Runner:
    def __init__(self, out, top, targets, rattle, linux_calls=False):
        self.timeout = 1200  # seconds for one step of the compiler, as `main`'s option has it
        self.out, self.top, self.targets, self.rattle = out, top, dict(targets), rattle
        targets = self.targets
        self.store = out / ("crates-linux-calls" if linux_calls else "crates")
        self.crates, self.guard, self.locks = {}, threading.Lock(), collections.defaultdict(threading.Lock)
        # Native programs get the Mac's std, laid from library/std and library/std/macos.
        self.laid = None if linux_calls else out / "mac"
        if self.laid:
            lay_std.lay(str(self.laid / "library"), str(ROOT / "library"))
        for name in LIBRARY:
            folder = ROOT / "library" / name
            if name == "std" and self.laid:
                folder = self.laid / "library" / name
            build = folder / "BUILD.bazel"
            exec(compile(build.read_text(), str(build), "exec"), Names(build.parent, f"library/{name}", targets))
        self.check_std(linux_calls)
        if linux_calls:
            self.targets["library/std:std"]["crate_features"] = ["linux-calls"]
            return
        self.runtime = []
        for name in ("shim", "threads", "entry"):
            source, o = ROOT / "compiler/backend/runtime/darwin" / f"{name}.c", out / f"{name}.o"
            subprocess.run(["clang", "-arch", "arm64", "-O2", "-c", source, "-o", o], check=True)
            self.runtime.append(o)
        self.runtime.pop()

    def check_std(self, linux_calls):
        """Says which std these programs are built with, and stops if it is the other system's."""
        root = self.root(self.targets["library/std:std"]).parent
        macos, linux = (root / "os/macos.rt").exists(), (root / "os/linux.rt").exists()
        print(f"suite: std for {'interpret' if linux_calls else 'native programs'}: {root} "
              f"(os::macos {'yes' if macos else 'no'}, os::linux {'yes' if linux else 'no'})", flush=True)
        if (macos, linux) != ((False, True) if linux_calls else (True, False)):
            sys.exit(f"suite: {root} is not {'Linux' if linux_calls else 'the Mac'}'s std")

    def step(self, log, step, *words, cwd=None):
        command = [str(w) for w in (self.rattle, step, *words)]
        done = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=self.timeout)
        with log.open("ab") as stream:
            stream.write(("$ " + " ".join(command) + "\n").encode() + done.stdout)
        if done.returncode:
            text = done.stdout.decode(errors="replace").strip().splitlines() or [""]
            first = next((x for x in text if x.startswith("error")), text[0])
            raise Failed(f"{step} exited {done.returncode}: {first[:200]}")

    def root(self, t):
        if "root" in t:
            return t["folder"] / t["root"]
        stem = "src/main" if t["kind"] in ("program_test", "rattle_binary") else "src/lib"
        for ending in (".rs", ".rt"):
            if (t["folder"] / (stem + ending)).exists():
                return t["folder"] / (stem + ending)
        raise Failed(f"no {stem}")

    def direct(self, t):
        labels = (["//library/core"] if t.get("uses_core", True) else []) + list(t.get("deps", []))
        return list(dict.fromkeys(absolute(d, t["package"]) for d in labels))

    def words(self, t, name):
        words = ["--crate-name", name]
        if t["package"] == f"library/{name}":
            words += ["--library-crates", name]
        for feature in t.get("crate_features", []):
            words += ["--feature", f"{name}/{feature}"]
        if not t.get("debug_assertions", True):
            words += ["--no-debug-assertions", name]
        if t.get("crate_edition"):
            words += ["--edition", f"{name}/{t['crate_edition']}"]
        for key, value in t.get("crate_env", {}).items():
            words += ["--env", f"{name}/{key}={value}"]
        return words

    def crate(self, label, wants=("interface", "codegen-interface")):
        """The folder of a library crate, with the asked steps' outputs."""
        t = self.targets.get(label)
        if t is None:
            raise Unsupported(f"depends on {label}, which is not a test crate or the standard library")
        folder = self.store / re.sub(r"[^\w.]", "-", label)
        with self.guard:
            lock = self.locks[label]
        with lock:
            folder.mkdir(parents=True, exist_ok=True)
            for want in wants:
                self.compile(t, folder, want, tests=False)
        return folder

    def dependencies(self, t, tests=False):
        labels = self.direct(t)
        if tests:
            labels += [absolute(d, t["package"]) for d in t.get("test_deps", [])]
        return [(self.targets[d]["name"] if d in self.targets else d, d) for d in dict.fromkeys(labels)]

    def compile(self, t, folder, want, tests):
        output = folder / f"{t['name'].split('.')[0]}.{want}"
        if output.exists():
            return output
        name = t["name"].split(".")[0]
        words = self.words(t, name) + (["--tests"] if tests else [])
        deps = [(n, self.crate(d)) for n, d in self.dependencies(t, tests)]
        if want == "dev":
            bodies = self.compile(t, folder, "bodies", tests)
            exports = [self.crate(d, ("export",)) / f"{self.targets[d]['name']}.export" for d in self.below(t, tests)]
            self.step(folder / "build.log", "object", *words, "--output", output, bodies, *exports)
            return output
        if want == "export":
            bodies = self.compile(t, folder, "bodies", tests)
            self.step(folder / "build.log", "export", *words, "--output", output, bodies)
            return output
        for dep, where in deps:
            words += ["--interface", where / f"{dep}.interface"]
            if want not in ("interface", "mir") or t.get("const_eval"):
                words += ["--codegen-interface", where / f"{dep}.codegen-interface"]
        step = ["object", "--baseline"] if want == "object" else [want]
        try:
            root = self.root(t)
            base = self.top if root.is_relative_to(self.top) else ROOT  # The library is the port's.
            if self.laid and root.is_relative_to(self.laid):
                base = self.laid
            if root.is_relative_to(base):  # Bazel names it so, and panics print it.
                self.step(folder / "build.log", *step, *words, "--output", output, root.relative_to(base), cwd=base)
            else:
                self.step(folder / "build.log", *step, *words, "--output", output, root)
        except Failed:
            output.unlink(missing_ok=True)
            raise
        return output

    def below(self, t, tests=False):
        """Every crate below, dependencies first."""
        order = []

        def visit(label):
            if label not in order:
                if label not in self.targets:
                    raise Unsupported(f"depends on {label}, which is not a test crate or the standard library")
                for d in self.direct(self.targets[label]):
                    visit(d)
                order.append(label)
        for _, d in self.dependencies(t, tests):
            visit(d)
        return order

    def foreign(self, t, below, work):
        """The C objects of a program and the crates below it."""
        objects = []
        for target in [t] + [self.targets[d] for d in below]:
            if target.get("rust_deps") is not None:
                raise Unsupported("needs rust_deps; run with build.sh")
            for label in target.get("cc_deps") or []:
                c = self.targets[absolute(label, target["package"])]
                for source in c["srcs"]:
                    path = c["folder"] / source
                    if t.get("darwin"):
                        ours = DARWIN / Path(c["package"]).relative_to("tests") / source
                        path = ours if ours.exists() else path
                    o = work / f"{c['name']}-{Path(source).stem}.o"
                    copts = [x for x in c.get("copts", []) if not x.startswith("-mcmodel")]
                    # Bazel's default is unoptimized, and tests/ffi/overflow depends on that.
                    done = subprocess.run(["clang", "-arch", "arm64", "-O0", *copts, "-c", path, "-o", o],
                                          capture_output=True, text=True)
                    if done.returncode:
                        error = next((x for x in done.stderr.splitlines() if "error:" in x), done.stderr[:200])
                        raise Failed("clang: " + error.split("error:")[-1].strip())
                    objects.append(o)
        return objects

    def link(self, t, name, objects, native, work, exe):
        options = []
        for size in ("stack_size", "table_space", "foreign_stack"):
            if t.get(size):
                options += ["--" + size.replace("_", "-"), t[size]]
        linked = work / "linked.o"
        library = ",".join(STD)
        self.step(work / "build.log", "link", "--unproved", "--library-crates", library, "--crate-name", name,
                  *options, "--output", linked, *objects)
        # As tools/rattle-mac/build.sh does for foreign objects.
        native = [*native, self.out / "entry.o", "-Wl,-e,_rattle_darwin_main"] if native else []
        halves = [str(o) for o in self.runtime if o.name != "entry.o"]
        needed = [dict(zip(c_halves.HALVES, halves))[half]
                  for half, _, _ in c_halves.need(*halves, [str(linked), *map(str, native[:1])])]
        done = subprocess.run(["cc", "-arch", "arm64", linked, *needed, *native, "-o", exe],
                              capture_output=True, text=True)
        if done.returncode:
            raise Failed("ld: " + (done.stderr.strip().splitlines() or [""])[0][:200])
        # A pass says what it is a pass of: read from the finished file.
        (work / "route").write_text(c_halves.route(*halves, str(exe)) + (" own-C" if native else ""))

    def program(self, t, variant, work):
        name = t["name"].split(".")[0]
        if t.get("rust_deps") is not None:
            return self.with_rust(t, name, work)
        below = self.below(t)
        want = "object" if variant == "baseline" else "dev"
        native = self.foreign(t, below, work)
        objects = [self.crate(d, (want,)) / f"{self.targets[d]['name']}.{want}" for d in below]
        objects.append(self.compile(t, work, want, tests=False))
        exe = work / "program"
        self.link(t, name, objects, native, work, exe)
        return exe

    def with_rust(self, t, name, work):
        lines, library = [], {f"library/{n}:{n}" for n in STD}
        for label in [d for d in self.below(t) if d not in library] + [None]:
            crate = self.targets[label] if label else t
            above = []
            for dep in crate.get("rust_deps") or []:
                r = self.targets[absolute(dep, crate["package"])]
                lines.append(f"{r['name']} rust:{r['folder'] / r['srcs'][0]} edition={r.get('edition', '2021')}")
                above.append(r["name"])
            for dep in crate.get("cc_deps") or []:
                c = self.targets[absolute(dep, crate["package"])]
                files = [str(c["folder"] / x) for x in c["srcs"]]
                lines.append(" ".join([c["name"], "c:" + files[0], *files[1:], "cflag=-O0"]))
                above.append(c["name"])
            deps = [self.targets[d]["name"] for d in self.direct(crate)]
            lines.append(" ".join([crate["name"].split(".")[0], str(self.root(crate)), *deps, *above]))
        (work / "case.crates").write_text("\n".join(lines) + "\n")
        exe = work / "program"
        env = dict(os.environ, RATTLE_BIN=str(self.rattle), RATTLE_LIB="none")
        env.setdefault("RATTLE_STORE", str(self.out / "store"))
        with (work / "build.log").open("wb") as log:
            done = subprocess.run([BASH, ROOT / "tools/rattle-mac/build.sh", work / "case.crates", "--jobs", "1", "-o", exe],
                                  stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env)
        if done.returncode:
            raise Failed(f"build.sh exited {done.returncode}")
        return exe

    def run_program(self, t, exe, work):
        for limit in t.get("ulimits", ["-s 8192"]):
            probe = subprocess.run([BASH, "-c", f"ulimit {limit}"], capture_output=True, text=True)
            if probe.returncode:
                raise Unsupported(f"macOS refuses `ulimit {limit}`: " + probe.stderr.strip().rsplit(": ", 1)[-1])
        scratch = work / "scratch"
        scratch.mkdir()
        # The same shell lines as tests/defs.bzl.
        limits = "".join(f"ulimit {x} || exit\n" for x in t.get("ulimits", ["-s 8192"]))
        env = {k: v for k, v in os.environ.items() if k != "ALLOWING"} | t.get("variables", {})
        env["TEST_TMPDIR"] = str(scratch)
        words = t.get("arguments") or [str(scratch)]
        stdin = t["folder"] / t["input"] if t.get("input") else "/dev/null"
        signal = (f' &\nwhile [ ! -s "$out" ] && kill -0 $!; do sleep 0.01; done\nkill -{t["signal"]} $!\nwait $!'
                  if t.get("signal") else "")
        script = f'exe=$1 in=$2 out=$3; shift 3\n{limits}"$exe" "$@" < "$in" > "$out"{signal}\n'
        try:
            done = subprocess.run([BASH, "-c", script, "bash", exe, stdin, work / "stdout", *words], cwd=scratch,
                                  env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=(work / "stderr").open("wb"), timeout=300)
        except subprocess.TimeoutExpired:
            raise Failed("timeout after 300 s")
        status = done.returncode if done.returncode >= 0 else 128 - done.returncode
        if status != t.get("status", 0):
            raise Failed(f"exited with {status}, expected {t.get('status', 0)}")
        self.compare(t, work)
        return f"exit {status}"

    def compare(self, t, work):
        output = t.get("output_file", t.get("output"))
        expected = (t["folder"] / output).read_bytes() if output else b""
        if "expected_text" in t:
            for old, new in pairs(t["expected_text"]):
                expected = expected.decode().replace(old, new).encode()
        if (work / "stdout").read_bytes() != expected:
            raise Failed("stdout differs")

    def shell(self, t, work):
        """A script over built programs, in place of rules_shell's sh_test."""
        scratch = work / "scratch"
        scratch.mkdir()
        programs = []
        for word in t["args"]:
            label = absolute(re.fullmatch(r"\$\(rootpath (.+)\)", word)[1], t["package"])
            if ".o3" in label:
                continue
            program = self.targets[label]
            folder = work / program["name"]
            folder.mkdir()
            programs.append(self.program(program, "baseline" if program.get("baseline") else "dev", folder))
        gnu = "/opt/homebrew/opt/coreutils/libexec/gnubin:"
        with (work / "log").open("wb") as log:
            done = subprocess.run([BASH, t["folder"] / t["srcs"][0], *programs], cwd=self.top, stdin=subprocess.DEVNULL,
                                  env=dict(os.environ, TEST_TMPDIR=str(scratch), PATH=gnu + os.environ["PATH"]),
                                  stdout=log, stderr=subprocess.STDOUT, timeout=300)
        if done.returncode:
            raise Failed(f"the script exited {done.returncode}")
        return f"{len(programs)} programs, exit 0"

    def interpret(self, t, work):
        name = t["name"].split(".")[0]
        below = self.below(t)
        mir = [self.crate(d, ("mir",)) / f"{self.targets[d]['name']}.mir" for d in below]
        mir.append(self.compile(t, work, "mir", tests=False))
        limit = INTERPRET_LIMITS.get(f"{t['package']}:{t['name']}", INTERPRET_LIMIT)
        with (work / "stdout").open("wb") as stdout, (work / "stderr").open("wb") as stderr:
            try:
                done = subprocess.run([self.rattle, "interpret", "--crate-name", name, "--output", work / "outcome", *mir],
                                      stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=limit)
            except subprocess.TimeoutExpired:
                raise Failed(f"timeout after {limit} s")
        if done.returncode:
            raise Failed(f"interpret exited {done.returncode}: " + (work / "stderr").read_text(errors="replace")[:200].replace("\n", " "))
        first = ((work / "outcome").read_text(errors="replace").splitlines() or [""])[0]
        wanted = "aborted" if t.get("status", 0) in (PANICKED, OVERFLOWED) else f"returned {t.get('status', 0)}"
        if not (first.startswith(wanted) if wanted == "aborted" else first == wanted):
            raise Failed(f"outcome `{first[:120]}`, expected `{wanted}`")
        self.compare(t, work)
        return first[:80]

    def errors(self, t, work):
        source = t["folder"] / t["src"]
        const_eval = t.get("const_eval", True)
        words = (["object", "--baseline"] if const_eval else ["interface"]) + ["--crate-name", "app", "--output", "/dev/null"]
        labels = [absolute(d, t["package"]) for d in t.get("deps", [])]
        words += [] if labels else ["--library-crates", "app"]
        for d in labels:
            where, name = self.crate(d), self.targets[d]["name"]
            words += ["--interface", where / f"{name}.interface"]
            if const_eval:
                words += ["--codegen-interface", where / f"{name}.codegen-interface"]
        done = subprocess.run([self.rattle, *words, source.name], cwd=source.parent, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1200)
        (work / "errors").write_bytes(done.stderr)
        if done.returncode != 1:
            raise Failed(f"the compiler exited {done.returncode}: expected 1")
        expected = (t["folder"] / t["expected"]).read_text().replace(*t.get("expected_text", ("", "")))
        if done.stderr != expected.encode():
            raise Failed("errors differ")
        return "errors match"

    def imports(self, t, work):
        d = absolute(t["crate"], t["package"])
        data = (self.crate(d, ("object",)) / f"{self.targets[d]['name']}.object").read_bytes()
        if not re.search(t["has"].encode(), data) or re.search(t["lacks"].encode(), data):
            raise Failed("symbols differ")
        return "symbols match"

    def crate_tests(self, t, work):
        """bazel/rules.bzl's rattle_test, without its verdict."""
        label = absolute(t["crate"], t["package"])
        crate = self.targets[label]
        name = crate["name"]
        for want in ("interface", "codegen-interface", "object", "test-list"):
            self.compile(crate, work, want, tests=True)
        below = self.below(crate, tests=True)
        if "library/std:std" not in below:
            below += [d for d in self.below({"deps": ["//library/std"], "package": "", "uses_core": True}) if d not in below]
        native = self.foreign(crate, below, work)
        exes = []
        for harness in ("plain", "with_io"):
            folder = work / harness
            folder.mkdir()
            words = ["--interface", work / f"{name}.interface", "--codegen-interface", work / f"{name}.codegen-interface"]
            for lib in ("core", "std"):
                where = self.crate(f"library/{lib}:{lib}")
                words += ["--interface", where / f"{lib}.interface", "--codegen-interface", where / f"{lib}.codegen-interface"]
            self.step(folder / "build.log", "object", "--baseline", "--crate-name", "harness", *words,
                      "--output", folder / "harness.object", self.top / "bazel/harness" / f"{harness}.rt")
            objects = [self.crate(d, ("object",)) / f"{self.targets[d]['name']}.object" for d in below]
            self.link({}, "harness", [*objects, work / f"{name}.object", folder / "harness.object"], native, folder, folder / "program")
            exes.append(folder / "program")
        gnu = "/opt/homebrew/opt/coreutils/libexec/gnubin:/opt/homebrew/opt/gnu-sed/libexec/gnubin:"
        with (work / "stdout").open("wb") as stdout, (work / "stderr").open("wb") as stderr:
            done = subprocess.run([BASH, self.top / "bazel/run_tests.sh", *exes, work / f"{name}.test-list"],
                                  env=dict(os.environ, PATH=gnu + os.environ["PATH"]), stdin=subprocess.DEVNULL,
                                  stdout=stdout, stderr=stderr, timeout=1200)
        last = ((work / "stdout").read_text().splitlines() or ["no output"])[-1]
        if done.returncode:
            raise Failed(last)
        return last

    def __call__(self, row):
        _, label, kind, variant = row
        t = self.targets[label]
        if variant.startswith("darwin"):
            t = t | {"darwin": True} | ADAPTED[label]
        elif variant == "interpret-darwin" and set(ADAPTED.get(label, ())) == {"expected_text"}:
            t = t | ADAPTED[label]  # The program prints its target's own names and numbers, interpreted or not.
        reason = excluded(t, variant)
        if reason:
            return reason
        if variant in ("baseline", "dev") and label in LINUX_ONLY:
            has = f"the Mac's variant is darwin{'-dev' if variant == 'dev' else ''}" if label in ADAPTED else "no Mac variant"
            return "skip", f"Linux only ({LINUX_ONLY[label]}); {has}"
        work = self.out / "cases" / re.sub(r"[^\w.]", "-", f"{label}-{variant}")
        subprocess.run(["rm", "-rf", work], check=True)
        work.mkdir(parents=True)
        try:
            if kind == "errors_test":
                return "pass", self.errors(t, work)
            if kind == "imports_test":
                return "pass", self.imports(t, work)
            if kind == "sh_test":
                return "pass", self.shell(t, work)
            if kind == "rattle_test":
                return "pass", self.crate_tests(t, work)
            if variant.startswith("interpret"):
                return "pass", self.interpret(t, work)
            if "root_text" in t:
                root = work / self.root(t).name
                text = self.root(t).read_text()
                for old, new in pairs(t["root_text"]):
                    assert old in text, label
                    text = text.replace(old, new)
                root.write_text(text)
                t["root"] = root
            exe = self.program(t, {"darwin": "baseline", "darwin-dev": "dev"}.get(variant, variant), work)
            detail = self.run_program(t, exe, work)
            if (work / "route").exists():
                detail = f"{detail}; linked: {(work / 'route').read_text()}"
            exe.unlink()  # The sources, objects and logs say how to make it again.
            return "pass", detail
        except Unsupported as e:
            return "skip", str(e)
        except Failed as e:
            # Something outside the test ended a step of the compiler.
            return "unrun" if re.search(r" exited -(9|15|2):", str(e)) else "fail", str(e)
        except subprocess.TimeoutExpired as e:
            return "fail", f"timeout after {e.timeout} s in `{Path(e.cmd[0]).name} {e.cmd[1]}`"


def summary(verdicts):
    counts = collections.defaultdict(collections.Counter)
    for (suite, _, _, variant), (status, _) in verdicts.items():
        counts[suite][status] += 1
        counts["Total"][status] += 1
    print("| Suite | Pass | Fail | Skip | Unrun |\n| --- | ---: | ---: | ---: | ---: |")
    for suite in sorted(counts, key=lambda s: (s == "Total", s)):
        print("|", suite, "|", " | ".join(str(counts[suite][s]) for s in STATUSES), "|")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="folder for sources, crates, logs and verdicts.tsv")
    parser.add_argument("--inventory", action="store_true", help="only list the targets, with their exclusions")
    parser.add_argument("--only", action="append", default=[], help="a label pattern, as 'tests/ffi/*' (repeatable)")
    parser.add_argument("--variant", action="append", help="baseline, dev, interpret or - (default: all)")
    parser.add_argument("--again", action="store_true", help="run rows that have a verdict")
    parser.add_argument("--failed", action="store_true", help="run rows that failed or were skipped")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=1200, help="seconds for one step of the compiler")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    top = out / "source"
    if not top.exists():
        top.mkdir()
        archive = subprocess.run(["git", "archive", UPSTREAM, "tests", "third_party/*/tests/*", "bazel"],
                                 cwd=ROOT, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-xf", "-"], cwd=top, input=archive, check=True)
    targets = evaluate(top)
    every = list(rows(targets))
    path = out / "verdicts.tsv"
    known = {}
    if path.exists():
        with path.open(newline="") as stream:
            known = {tuple(r[:4]): (r[4], r[5]) for r in csv.reader(stream, delimiter="\t") if r[0] != "suite"}

    def save():
        with path.with_suffix(".new").open("w", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(["suite", "label", "rule", "variant", "status", "detail"])
            for row in every:
                status, detail = known.get(row) or excluded(targets[row[1]], row[3]) or ("unrun", "not selected")
                writer.writerow([*row, status, detail])
        path.with_suffix(".new").replace(path)

    if not args.inventory:
        if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
            sys.exit("run natively on Apple Silicon")
        rattle = Path(os.environ.get("RATTLE_BIN") or sys.exit("set RATTLE_BIN")).resolve()
        os.nice(10)
        os.environ.setdefault("MACOSX_DEPLOYMENT_TARGET", "13.0")
        native, modelled = Runner(out, top, targets, rattle), Runner(out, top, targets, rattle, linux_calls=True)

        native.timeout = modelled.timeout = args.timeout

        def run(row):
            return (modelled if row[3] == "interpret" else native)(row)

        open_rows = ("unrun", "fail", "skip") if args.failed else ("unrun",)
        todo = [r for r in every if (args.again or known.get(r, ("unrun",))[0] in open_rows)
                and (not args.only or any(fnmatch.fnmatch(r[1], p) for p in args.only))
                and (not args.variant or r[3] in args.variant)]
        todo.sort(key=lambda r: "no-cache" in targets[r[1]].get("tags", []))  # these take the longest
        saved = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            futures = {pool.submit(run, r): r for r in todo}
            for future in concurrent.futures.as_completed(futures):
                row = futures[future]
                known[row] = future.result()
                if known[row][0] != "unrun" or " exited -" in known[row][1]:
                    print(*row[1:], *known[row], flush=True)
                if time.monotonic() - saved > 30:
                    save()
                    saved = time.monotonic()
    save()
    with path.open(newline="") as stream:
        verdicts = {tuple(r[:4]): (r[4], r[5]) for r in csv.reader(stream, delimiter="\t") if r[0] != "suite"}
    summary(verdicts)
    return int(any(s == "fail" for s, _ in verdicts.values()))


if __name__ == "__main__":
    sys.exit(main())
