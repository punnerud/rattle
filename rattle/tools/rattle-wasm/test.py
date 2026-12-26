#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""test.py [--mac] [--write-table] [--work FOLDER] [FILTER...]: the fixed test of rattle-wasm. See README.md.

It builds every `program_test` of tests/first_programs and tests/programs with `rattle-wasm build`, runs
the module under Node, and holds status and output against what the test's BUILD.bazel declares. The
result of each is held against its row of expected.tsv. It fails if a row is worse than the table says,
or if a module answers wrongly. It also checks the command's own words and the browser page. FILTER names
test folders; with one, only those run, and the command's own checks are left out.

  --mac          also build each program natively with tools/rattle-mac, and compare status and output
  --write-table  write expected.tsv from this run (not if anything is wrong or failed)
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
TREE = os.path.dirname(os.path.dirname(HERE))
COMMAND = os.path.join(HERE, "rattle-wasm")
HOST = os.path.join(TREE, "third_party", "rattle-wasm", "host", "node.mjs")
TABLE = os.path.join(HERE, "expected.tsv")
LABEL = "experimental, not verified"
LIBRARY_NAMES = ("core", "os", "access", "global", "alloc", "heap", "std")
# The better a result, the lower. `failed`: no module for another reason than a refusal.
RANK = {"same": 0, "refused": 1, "not run": 2, "failed": 3, "wrong": 4}
STATUS = {"PANICKED": 132, "OVERFLOWED": 133}
# Attributes of a rattle_library that don't change what it is compiled to.
PLAIN = {"name", "deps", "visibility", "proves_on_build", "size", "large", "threads", "needs_type_depth"}


class NotRun(Exception):
    pass


def offline(command):
    """On macOS, the command without network access."""
    if shutil.which("sandbox-exec"):
        return ["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"] + command
    return command


def for_browser(command):
    """As `offline`, but Chrome needs Unix sockets on this machine, which count as network."""
    if shutil.which("sandbox-exec"):
        local = "(allow network* (local unix-socket))(allow network* (remote unix-socket))"
        return ["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)" + local] + command
    return command


def sh(command, timeout, env=None, data=b"", cwd=None):
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, env=env, input=data, cwd=cwd)
    except subprocess.TimeoutExpired:
        return "timeout", b"", b""
    return (done.returncode if done.returncode >= 0 else 128 - done.returncode), done.stdout, done.stderr


def rules(package):
    found = []
    for node in ast.parse(open(os.path.join(TREE, package, "BUILD.bazel")).read()).body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            args = {}
            for keyword in node.value.keywords:
                value = keyword.value
                if isinstance(value, ast.Name):
                    args[keyword.arg] = STATUS.get(value.id, "<%s>" % value.id)
                    continue
                try:
                    args[keyword.arg] = ast.literal_eval(value)
                except ValueError:
                    args[keyword.arg] = "<expression>"
            found.append((getattr(node.value.func, "id", ""), args))
    return found


def program_tests():
    found = []
    for top in ("tests/first_programs", "tests/programs"):
        for folder, inner, names in os.walk(os.path.join(TREE, top)):
            inner.sort()
            if "BUILD.bazel" in names:
                package = os.path.relpath(folder, TREE)
                found += [(package, a) for kind, a in rules(package) if kind == "program_test"]
    return sorted(found, key=lambda t: (t[0], t[1]["name"]))


def closure(labels, crates):
    """Adds to crates (name -> (root, direct dependencies), in dependency order) those of these labels."""
    direct = []
    for label in labels:
        package, _, name = label.lstrip("/").partition(":")
        name = name or package.split("/")[-1]
        if package == "library/" + name and name in LIBRARY_NAMES:
            direct.append(name)
            continue
        direct.append(name)
        if name in crates:
            continue
        matching = [(k, a) for k, a in rules(package) if a.get("name") == name]
        if not matching or matching[0][0] != "rattle_library":
            raise NotRun("depends on %s, which is not a plain rattle_library" % label)
        a = matching[0][1]
        if set(a) - PLAIN:
            raise NotRun("%s uses %s" % (label, ", ".join(sorted(set(a) - PLAIN))))
        inner = closure(a.get("deps", []), crates)
        root = os.path.join(TREE, package, "src", "lib.rt")
        if not os.path.exists(root):
            raise NotRun("no src/lib.rt in %s" % package)
        crates[name] = (root, inner)
    return direct


def crates_file(package, a, work):
    name = a["name"].split(".")[0]
    crates = {}
    direct = closure(a.get("deps", []), crates)
    for root in (os.path.join(TREE, package, "src", "main" + ending) for ending in (".rt", ".rs")):
        if os.path.exists(root):
            break
    else:
        raise NotRun("no src/main.rt or src/main.rs")
    path = os.path.join(work, "program.crates")
    with open(path, "w") as f:
        for crate, (lib, below) in list(crates.items()) + [(name, (root, direct))]:
            f.write(" ".join([crate, lib, "core"] + [d for d in below if d != "core"]) + "\n")
    return path


def declared(package, a):
    """(status, output or None, input, arguments)"""
    status = a.get("status", 0)
    arguments = a.get("arguments", [])
    if not isinstance(status, int) or not isinstance(arguments, list):
        raise NotRun("status or arguments that can't be read from BUILD.bazel")
    if package == "tests/programs/quadratic/solve":  # a genrule makes them: x*x - 5x + 6, and its root 3
        doubles = lambda *tops: b"".join(b"\0\0\0\0\0\0" + bytes(top) for top in tops)
        return status, doubles((0xF0, 0x3F), (0x14, 0xC0), (0x18, 0x40)), None, arguments, doubles((0x08, 0x40))
    given = lambda key: open(os.path.join(TREE, package, a[key]), "rb").read() if isinstance(a.get(key), str) else None
    return status, given("input"), None, arguments, given("output")


def one(package, a, work, mac):
    status, data, _, arguments, output = declared(package, a)
    data = data or b""
    crates = crates_file(package, a, work)
    module = os.path.join(work, "program.wasm")
    code, _, said = sh(offline([sys.executable, COMMAND, "build", crates, "-o", module]), 900)
    said = said.decode(errors="replace")
    if not said.startswith("rattle-wasm: %s\n" % LABEL):
        return "wrong", "the first line of the command's output isn't its label"
    if code != 0:
        if "error: not supported on wasm:" in said:
            return "refused", reason(said)
        return "failed", " ".join(said.split())[-600:]
    clean = dict({"PATH": "/usr/bin:/bin"}, **a.get("variables", {}))
    run = os.path.join(work, "run-wasm")
    os.mkdir(run)
    got = sh(offline([shutil.which("node"), HOST, module] + arguments), 120, clean, data, run)
    wanted = [("status", status, got[0])]
    if output is not None:
        wanted.append(("output", output, got[1]))
    if mac:
        native = os.path.join(work, "native")
        env = dict(os.environ, MACOSX_DEPLOYMENT_TARGET="13.0")
        env.setdefault("RATTLE_BIN", shutil.which("rattle") or "")
        store = os.path.join(os.environ.get("RATTLE_WASM_CACHE") or os.path.expanduser("~/Library/Caches/rattle-wasm"), "store")
        code, _, said = sh(offline(["bash", os.path.join(TREE, "tools", "rattle-mac", "build.sh"), crates, "-o", native,
                                    "--store", store, "--jobs", "2", "--work", native + ".build"]), 900, env)
        if code != 0:
            return "failed", "no native build: " + " ".join(said.decode(errors="replace").split())[-600:]
        os.mkdir(os.path.join(work, "run-mac"))
        there = sh(offline([native] + arguments), 120, clean, data, os.path.join(work, "run-mac"))
        wanted += [("status of the native program", there[0], got[0]), ("output of the native program", there[1], got[1])]
    for what, want, have in wanted:
        if want != have:
            return "wrong", "%s: wanted %r, got %r; stderr %r" % (what, want[-200:] if isinstance(want, bytes) else want,
                                                                 have[-200:] if isinstance(have, bytes) else have, got[2][-300:])
    return "same", ""


def reason(said):
    """What a refusal is for, in a few words, from its lines `  FUNCTION: what: why`."""
    calls, other = set(), set()
    for line in said.splitlines():
        if not line.startswith("  "):
            continue
        if "the system call " in line:
            calls.add(line.split("the system call ", 1)[1].split(",")[0])
        elif "a thread:" in line:
            other.add("threads")
        else:
            other.add(line.strip())
    if calls:
        shown = sorted(calls)[:4]
        other.add("system calls the host doesn't have (%s%s)" % (", ".join(shown), ", ..." if len(calls) > 4 else ""))
    return "; ".join(sorted(other)) or "not supported"


def table():
    rows = {}
    if os.path.exists(TABLE):
        for line in open(TABLE):
            if line.strip() and not line.startswith("#"):
                package, name, result, why = (line.rstrip("\n").split("\t") + [""])[:4]
                rows[package, name] = (result, why)
    return rows


def browser():
    for found in (os.environ.get("CHROME"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  shutil.which("google-chrome"), shutil.which("chromium")):
        if found and os.access(found, os.X_OK):
            return found
    return None


PAGE_OUTPUT = "Hello from Rattle, as WebAssembly\nThe squares of 1 to 10 add up to 385\n"

# Runs the page's script under Node with a stand-in for its two elements.
STAND_IN = """const fs = require('fs');
const script = fs.readFileSync(process.argv[1], 'utf8').split('<script>')[1].split('</script>')[0];
const elements = { out: { textContent: '' }, status: { textContent: 'running' } };
global.document = { getElementById: (id) => elements[id] };
(0, eval)(script);
const show = () => elements.status.textContent === 'running' ? setTimeout(show, 50)
  : process.stdout.write(JSON.stringify([elements.out.textContent, elements.status.textContent]));
show();
"""


def own_checks(work):
    """The command's words and the page. Returns the faults."""
    faults = []
    help_ = sh([sys.executable, COMMAND, "--help"], 60)
    if help_[0] != 0 or not help_[1].startswith(b"rattle-wasm: " + LABEL.encode()):
        faults.append("--help doesn't start with the label")
    for words in (["verdict"], ["theorem", "x.rt"], ["build", "--prove", "x.rt"]):
        if sh([sys.executable, COMMAND] + words, 60)[0] != 2:
            faults.append("`rattle-wasm %s` isn't refused" % " ".join(words))
    program = os.path.join(HERE, "example", "main.rt")
    module, page = os.path.join(work, "example.wasm"), os.path.join(work, "example.html")
    code, _, said = sh(offline([sys.executable, COMMAND, "build", program, "-o", module, "--html", page]), 3600)
    if code != 0:
        return faults + ["the example wasn't built: " + said.decode(errors="replace")[-2000:]]
    if LABEL.encode() not in open(module, "rb").read()[-80:]:
        faults.append("the module has no section with the label")
    code, out, said = sh(offline([sys.executable, COMMAND, "run", program]), 900)
    if (code, out.decode()) != (0, PAGE_OUTPUT) or not said.startswith(b"rattle-wasm: " + LABEL.encode()):
        faults.append("`run` gave %r, %r, %r" % (code, out, said[-500:]))
    code, out, said = sh(offline([shutil.which("node"), "-e", STAND_IN, page]), 120)
    wanted = [PAGE_OUTPUT, "ended with status 0"]
    if code != 0 or json.loads(out or b"null") != wanted:
        faults.append("the page's script under Node gave %r %r" % (out, said[-500:]))
    found = browser()
    if not found:
        print("page: no Chrome or Chromium here, so no browser was tried")
        return faults
    # Chrome's own sandbox can't start inside sandbox-exec. The page is our own local file.
    command = [found, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
               "--user-data-dir=" + os.path.join(work, "chrome"), "--virtual-time-budget=20000", "--dump-dom",
               "file://" + page]
    code, out, said = sh(for_browser(command), 180)
    dom = out.decode(errors="replace")
    if ('<pre id="out">%s</pre>' % PAGE_OUTPUT) not in dom or '<p id="status">ended with status 0</p>' not in dom:
        faults.append("the page in the browser gave status %r: %s %s" % (code, dom[:600], said[-600:]))
    else:
        version = sh([found, "--version"], 60)[1].decode(errors="replace").strip()
        print("page: ran in %s" % (version or "the browser"))
    return faults


def main(words):
    mac = write_table = False
    top = None
    filters = []
    while words:
        word = words.pop(0)
        if word == "--mac":
            mac = True
        elif word == "--write-table":
            write_table = True
        elif word == "--work":
            top = os.path.abspath(words.pop(0))
        else:
            filters.append(word)
    if not shutil.which("node"):
        sys.exit("error: needs Node")
    top = top or tempfile.mkdtemp(prefix="rattle-wasm-test-")
    os.makedirs(top, exist_ok=True)
    faults = []
    own_faults = 0
    if not filters:
        own = os.path.join(top, "own")
        shutil.rmtree(own, ignore_errors=True)
        os.makedirs(own)
        faults += own_checks(own)
        for fault in faults:
            print("FAULT:", fault, flush=True)
    own_faults = len(faults)
    tests = [t for t in program_tests() if not filters or t[0] in filters]
    rows = table()
    results = []
    print("%d program tests" % len(tests), flush=True)
    for package, a in tests:
        work = os.path.join(top, "program")
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        try:
            result, why = one(package, a, work, mac)
        except NotRun as error:
            result, why = "not run", str(error)
        key = (package, a["name"])
        expected = rows.pop(key, None)
        note = ""
        if result in ("wrong", "failed"):
            note = "FAULT"
        elif expected is None:
            note = "FAULT: no row in expected.tsv" if result == "not run" else "new: no row in expected.tsv"
        elif RANK[result] > RANK[expected[0]]:
            note = "FAULT: worse than the table, which says " + expected[0]
        elif RANK[result] < RANK[expected[0]]:
            note = "better than the table, which says " + expected[0]
        if note.startswith("FAULT"):
            faults.append("%s %s: %s %s" % (package, a["name"], result, why))
        results.append((package, a["name"], result, why))
        print(" ".join(x for x in (package, a["name"], result, why if result != "same" else "", note) if x), flush=True)
    if not filters:
        for package, name in rows:
            faults.append("%s %s: in the table, but there is no such test now" % (package, name))
            print("FAULT:", faults[-1])
    counts = {result: sum(1 for r in results if r[2] == result) for result in RANK}
    print("total %d: %s" % (len(results), ", ".join("%s %d" % c for c in counts.items())))
    with open(os.path.join(top, "results.tsv"), "w") as f:
        f.writelines("\t".join(r) + "\n" for r in results)
    if write_table:
        if filters or own_faults or counts["wrong"] or counts["failed"]:
            sys.exit("error: the table is written only from a whole run with no fault of the command, nothing wrong or failed")
        with open(TABLE, "w") as f:
            f.write("# test folder\tname\tresult\treason. Written by test.py --write-table; see README.md.\n")
            f.writelines("\t".join(r) + "\n" for r in results)
        print("wrote", TABLE)
        return 0
    print("%d faults" % len(faults))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
