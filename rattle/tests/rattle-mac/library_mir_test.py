#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""library_mir_test.py: tools/rattle-mac/library_mir.py with a stand-in compiler, in seconds, on any system.

The stand-in's MIR is a list of all that it was given and has read, the root's path too. So an entry that
is used wrongly gives another MIR than the compiler itself, which every step here is compared with.
"""
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tools/rattle-mac/library_mir.py")
COMPILER = """#!%s
import os, sys, time
words = sys.argv[1:]
at = words.index("--output")
out = words[at + 1]
del words[at:at + 2]
if os.environ.get("RUNS"):
    open(os.environ["RUNS"], "a").write("run\\n")
top, seen = os.path.dirname(words[-1]), []
for option, word in zip(words, words[1:]):
    seen.append(open(word).read() if option in ("--interface", "--codegen-interface") else word)
for folder, folders, names in os.walk(top, followlinks=True):
    folders.sort()
    for name in sorted(names):
        path = os.path.join(folder, name)
        seen.append(os.path.relpath(path, top) + ": " + (open(path).read() if os.path.isfile(path) else "none"))
text = "VERSION 1" + repr(seen) + "x" * 100000
with open(out, "w") as f:
    f.write(text[:5000])
    f.flush()
    time.sleep(float(os.environ.get("SLEEP", "0")))
    if os.environ.get("FAIL"):
        sys.exit("error: no")
    if os.environ.get("DIE"):
        os.kill(os.getpid(), 9)
    f.write(text[5000:])
if os.environ.get("NO_OUTPUT"):
    os.remove(out)
""" % sys.executable

work = tempfile.mkdtemp(prefix="library mir ")  # with spaces, as a store may have
here = lambda *parts: os.path.join(work, *parts)
failed = 0


def check(what, holds):
    global failed
    print("%s %s" % ("PASS" if holds else "FAIL", what))
    failed += not holds


def write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(text)


def read(path):
    with open(path, "rb") as f:
        return f.read()


def command(root=None, name="std", target="aarch64-macos", deps=("core", "os"), more=()):
    words = [here("rattle"), "mir", "--library-crates", "core,std", "--crate-name", name, "--target", target] + list(more)
    for d in deps:
        words += ["--interface", here("deps", d + ".interface"), "--codegen-interface", here("deps", d + ".rtc")]
    return words + [root or here("a", "std", "src", "lib.rt")]


def start(words, name="std", out="out.mir", **env):
    return subprocess.Popen([sys.executable, TOOL, here("store"), name, here(out)] + words, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=dict(os.environ, RUNS=here("runs"), **env))


def build(words, name="std", **env):
    """made or kept, or its exit status if it failed, and None if the MIR isn't the compiler's own."""
    if os.path.exists(here("out.mir")):
        os.remove(here("out.mir"))
    before = os.path.getsize(here("runs")) if os.path.exists(here("runs")) else 0
    p = start(words, name, **env)
    said = p.communicate()[0].decode()
    if p.returncode:
        return p.returncode
    subprocess.check_call(words[:-1] + ["--output", here("fresh.mir"), words[-1]])
    how = said.split()[-1]
    ran = os.path.getsize(here("runs")) != before
    return how if read(here("out.mir")) == read(here("fresh.mir")) and ran == (how == "made") else None


def entries(name="std"):
    folder = here("store", "mir", name)
    return sorted(os.path.join(folder, e) for e in os.listdir(folder)) if os.path.isdir(folder) else []


def wait_for_run():
    size = os.path.getsize(here("runs"))
    p = yield
    while os.path.getsize(here("runs")) == size and p.poll() is None:
        time.sleep(0.01)
    time.sleep(0.2)
    yield


def during(change, words):
    """Runs change while the compiler is at work."""
    wait = wait_for_run()
    next(wait)
    p = start(words, SLEEP="1")
    wait.send(p)
    change(p)
    p.communicate()
    return p.returncode


src = here("a", "std", "src")
write(here("rattle"), COMPILER)
os.chmod(here("rattle"), 0o755)
for d in ("core", "os"):
    write(here("deps", d + ".interface"), d)
    write(here("deps", d + ".rtc"), d + " code")
write(here("third_party", "vec.rt"), "vec")
write(os.path.join(src, "lib.rt"), "mod vec; mod sys;")
write(os.path.join(src, "sys", "darwin.rt"), "darwin")
write(os.path.join(src, "sys", "note.txt"), "for include_str!")
os.symlink("../../../third_party/vec.rt", os.path.join(src, "vec.rt"))

check("the first build makes it", build(command()) == "made")
check("the second takes it from the store", build(command()) == "kept")


def misses(what, change, undo, words=command):
    change()
    changed = build(words()), build(words())
    undo()
    check(what, changed == ("made", "kept") and build(command()) == "kept")


def edit(path, text="edited"):
    old = read(path)
    return lambda: write(path, text), lambda: write(path, old, "wb")


def nothing():
    pass


for what, path in (("the compiler", here("rattle")), ("the root", os.path.join(src, "lib.rt")),
                   ("a module", os.path.join(src, "sys", "darwin.rt")),
                   ("an included text", os.path.join(src, "sys", "note.txt")),
                   ("a file that a link leads to", here("third_party", "vec.rt")),
                   ("a dependency's interface", here("deps", "os.interface")),
                   ("a dependency's codegen interface", here("deps", "os.rtc"))):
    text = COMPILER.replace("VERSION 1", "VERSION 2") if what == "the compiler" else "edited"
    misses("another MIR for a change of " + what, *edit(path, text))
extra = os.path.join(src, "sys", "linux.rt")
misses("a new file", lambda: write(extra, ""), lambda: os.remove(extra))
moved = os.path.join(src, "sys", "darwin.rt")
misses("a renamed file", lambda: os.rename(moved, extra), lambda: os.rename(extra, moved))
misses("a removed file", lambda: os.rename(moved, here("aside")), lambda: os.rename(here("aside"), moved))
link = os.path.join(src, "vec.rt")
write(here("third_party", "other.rt"), "other")


def retarget(to):
    os.remove(link)
    os.symlink("../../../third_party/" + to, link)


misses("a link that leads elsewhere", lambda: retarget("other.rt"), lambda: retarget("vec.rt"))
misses("a broken link", lambda: retarget("absent.rt"), lambda: retarget("vec.rt"))
misses("another target", nothing, nothing, lambda: command(target="x86_64-linux"))
misses("another option", nothing, nothing, lambda: command(more=["--feature", "std/linux-calls"]))
misses("a dependency less", nothing, nothing, lambda: command(deps=["core"]))
misses("dependencies in another order", nothing, nothing, lambda: command(deps=["os", "core"]))
misses("another crate name", nothing, nothing, lambda: command(name="alloc"))
misses("the same sources in another folder", lambda: shutil.copytree(here("a"), here("b"), symlinks=True), nothing,
       lambda: command(here("b", "std", "src", "lib.rt")))
write(os.path.join(src, "lib.rs"), "mod vec; mod sys;")
one, two = build(command()), build(command(os.path.join(src, "lib.rs")))
os.remove(os.path.join(src, "lib.rs"))
check("another root in the same folder", (one, two) == ("made", "made") and build(command()) == "kept")

write(here("folder", "deep.rt"), "deep")
os.symlink(here("folder"), os.path.join(src, "linked"))
count = len(entries())
check("nothing is kept if a folder is a link", (build(command()), build(command())) == ("made", "made"))
write(here("folder", "deep.rt"), "deeper")
check("so a change behind that link counts", build(command()) == "made" and len(entries()) == count)
os.remove(os.path.join(src, "linked"))

for entry in entries():
    os.remove(entry)
build(command())
entry = entries()[0]
good = read(entry)
build(command(target="x86_64-linux"))
other = read(next(e for e in entries() if e != entry))
for what, bytes_ in (("an empty entry", b""), ("half an entry", good[:len(good) // 2]), ("one byte changed", good[:900] + b"?" + good[901:]),
                     ("bytes added", good + b"x"), ("no hash", good[64:]), ("another entry's bytes", other)):
    write(entry, bytes_, "wb")
    check("made again: " + what, build(command()) == "made" and read(entry) == good and build(command()) == "kept")
os.remove(entry)
os.mkdir(entry)
check("a folder in an entry's place isn't used", build(command()) != "kept")
os.rmdir(entry)

for what, env in (("a compiler that fails", {"FAIL": "1"}), ("a compiler that a signal ends", {"DIE": "1"}),
                  ("a compiler that writes nothing", {"NO_OUTPUT": "1"})):
    count = entries()
    status = build(command(), **env)
    check(what + " fails the build and leaves nothing", status == 1 and entries() == count)
check("and the next build works", build(command()) == "made")

os.remove(entry)
status = during(lambda p: p.kill(), command())
time.sleep(1.2)  # the compiler outlives it, and writes its file
check("a killed build leaves no entry", status == -signal.SIGKILL and not os.path.exists(entry))
check("and the next build makes it", build(command()) == "made" and build(command()) == "kept")


def twice(p):
    write(moved, "edited")
    write(moved, "darwin")


for what, change, undo in (("a source that changes while it is compiled", *edit(moved)),
                           ("an interface that changes meanwhile", *edit(here("deps", "os.interface"))),
                           ("a compiler that changes meanwhile", *edit(here("rattle"), COMPILER.replace("VERSION 1", "VERSION 2"))),
                           ("a source that changes and changes back", lambda: twice(None), nothing),
                           ("a file that comes and goes", lambda: (write(extra, ""), os.remove(extra)), nothing)):
    os.remove(entry)
    status = during(lambda p: change(), command())
    undo()
    check("not kept: " + what, status == 0 and not os.path.exists(entry) and build(command()) == "made")

os.remove(entry)
several = [start(command(), out="out%d.mir" % i, SLEEP="0.3") for i in range(4)]
statuses = [p.communicate() and p.returncode for p in several]
check("four builds at once", statuses == [0] * 4 and build(command()) == "kept" and
      all(read(here("out%d.mir" % i)) == read(here("out.mir")) for i in range(4)))
one, two = start(command(), out="one.mir", SLEEP="0.3"), None
write(moved, "edited")
two = start(command(), out="two.mir", SLEEP="0.3")
one.communicate(), two.communicate()
edited = build(command())
write(moved, "darwin")
check("two builds of other sources at once", edited == "kept" and build(command()) in ("kept", "made"))
check("nothing but entries is left", all(e.endswith(".mir") for e in entries()))

first = os.path.join(src, "!.rt")
write(first, "text")
whole = build(command())
os.remove(first)
broken = [first, os.path.join(src, hashlib.sha256(b"text").hexdigest())]
for path in broken:
    os.symlink("absent.rt", path)
check("a file and broken links with its hash as a name differ", (whole, build(command())) == ("made", "made"))
for path in broken:
    os.remove(path)
os.chdir(src)
relative = command("lib.rt")
first = build(relative)
write(moved, "edited")
check("a root without a folder", (first, build(relative)) == ("made", "made"))
os.chdir("/")
write(moved, "darwin")

if os.getuid():  # root reads and writes everything
    os.chmod(here("a", "std", "src", "sys"), 0o311)
    check("a folder that can't be listed stops the build", build(command()) == 1)
    os.chmod(here("a", "std", "src", "sys"), 0o755)
    for entry in entries():
        os.remove(entry)
    os.chmod(here("store", "mir", "std"), 0o555)
    check("a store that can't be written doesn't", build(command()) == "made" and not entries())
    os.chmod(here("store", "mir", "std"), 0o755)
shutil.rmtree(work)
print("library_mir_test: %d failed" % failed)
sys.exit(1 if failed else 0)
