#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Several builds at once, and builds that are killed: tools/prove/lock.sh, selfbuild.py's Slot, build.sh and rattle-prove.

Run `python3 locks.py`. With RATTLE_BIN it also makes real builds. BUILD_BASH is the bash for build.sh (default: `bash`).
macOS's own runs the rest.
"""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

RATTLE = Path(__file__).resolve().parents[2]
LOCK, SELFBUILD = RATTLE / "tools/prove/lock.sh", RATTLE / "tools/arm64-port/W6.3"
BASH = os.environ.get("BUILD_BASH", "bash")
# Inside, `busy` can be made by one at a time only.
INSIDE = 'mkdir "$1/busy" || echo TWO >> "$1/wrong"; (echo $$ >> "$1/in"; exec sleep "$2"); rmdir "$1/busy"'
SHELL = f'. "{LOCK}"; take_lock "$1/lock" "$3" || exit 9; {INSIDE}; give_lock "$1/lock"'
PYTHON = f"""import sys, subprocess
sys.path.insert(0, {str(SELFBUILD)!r})
import selfbuild
slot = selfbuild.Slot(sys.argv[1] + "/lock", 1)
slot.take()
subprocess.run(["/bin/bash", "-c", {INSIDE!r}, "inside", *sys.argv[1:3]], pass_fds=slot.files())
slot.give()"""
HELLO = '#[unconfined]\nfn main() -> u8 {\n    println!("Hello");\n    0\n}\n'
needs_compiler = unittest.skipUnless(os.environ.get("RATTLE_BIN"), "needs RATTLE_BIN")


class Locks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.lock, self.started = self.folder / "lock", []

    def start(self, seconds, kind="shell", name="one"):
        command = ["/bin/bash", "-c", SHELL, "lock", self.folder, str(seconds), name] if kind == "shell" else [sys.executable, "-c", PYTHON, self.folder, str(seconds)]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        self.started.append(process)
        self.addCleanup(lambda: (process.stdout.close(), process.stderr.close()))
        return process

    def until(self, holds, seconds=20):
        end = time.monotonic() + seconds
        while not holds():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)

    def count(self):
        path = self.folder / "in"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def done(self, process, status=0):
        said = [text or "" for text in process.communicate(timeout=60)]
        self.assertEqual(process.returncode, status, said)
        return "".join(said)

    def all_is_given_back(self):
        self.assertFalse((self.folder / "wrong").exists(), "two were inside at once")
        self.assertEqual([p.name for p in self.folder.iterdir() if p.name.startswith("lock")], ["lock.owner"])

    def test_one_at_a_time(self):
        for process in [self.start(0.02, kind) for kind in ("shell", "python") * 8]:
            self.done(process)
        self.assertEqual(self.count(), 16)
        self.all_is_given_back()

    def test_what_it_waits_for(self):
        for kind in ("shell", "python"):
            first = self.start(4, name="the first")
            self.until(lambda: (self.folder / "busy").exists())
            self.assertRegex(self.done(self.start(0, kind)), rf"waiting for .*lock: the first, process {first.pid}, since \S+ \S+ has it")
            self.done(first)
        self.all_is_given_back()

    def test_a_dead_owner(self):
        """Only one of several takes the lock over, and says so."""
        for kind in ("shell", "python"):
            first = self.start(60, kind)
            self.until(lambda: (self.folder / "busy").exists())
            os.killpg(first.pid, signal.SIGKILL)
            first.wait()
            (self.folder / "busy").rmdir()
            said = [self.done(p) for p in [self.start(0.02, k) for k in ("shell", "python") * 4]]
            self.assertEqual(sum("takes it over" in s for s in said), 1, said)
            self.assertIn(f"process {first.pid}", next(s for s in said if "takes it over" in s))
        self.all_is_given_back()

    def test_a_child_that_outlives_its_script(self):
        """A compiler can still write when the script that started it has been killed."""
        for kind in ("shell", "python"):
            before = self.count()
            first = self.start(3, kind)
            self.until(lambda: self.count() > before)
            first.kill()  # and not what it started
            first.wait()
            if kind == "shell":  # which would have removed it. Slot's child does that itself
                (self.folder / "busy").rmdir()
            began = time.monotonic()
            self.assertIn("takes it over", self.done(self.start(0)))
            self.assertGreater(time.monotonic() - began, 1.5)
        self.all_is_given_back()

    def test_older_versions(self):
        """Their lock is an empty folder. It's named, and never taken. They wait for ours."""
        for kind in ("shell", "python"):
            before = self.count()
            self.lock.mkdir()
            waiting = [self.start(0, kind), self.start(0)]
            time.sleep(3)
            self.assertEqual((self.count(), list(self.lock.iterdir())), (before, []))
            self.lock.rmdir()
            self.assertIn("Remove the folder if none runs", "".join(map(self.done, waiting)))
        first = self.start(2)
        self.until(lambda: (self.folder / "busy").exists())
        old = subprocess.run(["/bin/bash", "-c", 'until mkdir "$0" 2> /dev/null; do sleep 0.1; done; [ ! -e "$1" ] && rmdir "$0"', self.lock, self.folder / "busy"], timeout=30)
        self.assertEqual(old.returncode, 0)
        self.done(first)
        self.all_is_given_back()

    def test_stopped_politely(self):
        first = self.start(60)
        self.until(lambda: (self.folder / "busy").exists())
        os.killpg(first.pid, signal.SIGTERM)
        first.wait()
        (self.folder / "busy").rmdir()
        self.done(self.start(0))
        self.all_is_given_back()

    def build(self, name):
        (self.folder / "hello/src").mkdir(parents=True, exist_ok=True)  # as rattle-prove wants it
        (self.folder / "hello/src/main.rt").write_text(HELLO)
        (self.folder / "app.crates").write_text("hello hello/src/main.rt std\n")
        with open(self.folder / f"{name}.log", "w") as log:
            return subprocess.Popen(["nice", "-n", "10", BASH, RATTLE / "tools/rattle-mac/build.sh", "app.crates", "-o", name, "--jobs", "1"], cwd=self.folder,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env={**os.environ, "RATTLE_STORE": str(self.folder / "store")})

    def built(self, process, name):
        self.assertEqual(process.wait(1800), 0, (self.folder / f"{name}.log").read_text()[-2000:])
        self.assertEqual(subprocess.run([self.folder / name], capture_output=True, text=True, timeout=60).stdout, "Hello\n")

    @needs_compiler
    def test_three_builds(self):
        """On a store that is empty."""
        names = ("a", "b", "c")
        for process, name in [(self.build(n), n) for n in names]:
            self.built(process, name)
        self.assertEqual([str(p) for p in (self.folder / "store").rglob("*") if ".tmp." in p.name or p.name.endswith(".lock")], [])

    @needs_compiler
    def test_two_builds_after_a_killed_one(self):
        first = self.build("first")
        self.until(lambda: list((self.folder / "store").glob("*.lock/owner")), 300)
        os.killpg(first.pid, signal.SIGKILL)
        first.wait()
        for process, name in [(self.build(n), n) for n in ("a", "b")]:
            self.built(process, name)
        said = [(self.folder / f"{n}.log").read_text() for n in ("a", "b")]
        self.assertEqual(sum("takes it over" in s for s in said), 1, said)

    def test_the_runtime_in_two_proved_builds(self):
        """The first ones after an install compile the runtime's C half at the same moment, outside the lock. These are
        rattle-prove's own lines, without the hours of proof before them. Clang is slow here, so the two meet."""
        lines = (RATTLE / "tools/prove/rattle-prove").read_text()
        start = lines.index('  if [ ! -f "$c_dir/threads.o" ]; then\n')  # in compile_runtime, so two spaces in
        lines = lines[start:lines.index("\n  fi\n", start) + 6]
        self.assertIn("clang -arch arm64", lines)
        (self.folder / "bin").mkdir()
        clang = self.folder / "bin/clang"  # each says that it has written, and waits for the other
        clang.write_text(f'''#!/bin/bash
"{shutil.which("clang")}" "$@" || exit
for it; do case $it in *.c) it=$(basename "$it"); break ;; esac; done
touch "{self.folder}/$it.$PPID"
for n in {{1..300}}; do [ "$(ls "{self.folder}" | grep -c "^$it")" -ge 2 ] && exit; sleep 0.1; done
''')
        clang.chmod(0o755)
        script = f'''set -u; PATH="{self.folder}/bin:$PATH"; darwin="{RATTLE}/compiler/backend/runtime/darwin"; c_dir="{self.folder}/c"
say() {{ echo "$*"; }}; die() {{ say "error: $*"; exit 1; }}
{lines}'''
        both = [subprocess.Popen(["/bin/bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for _ in range(2)]
        said = [process.communicate(timeout=120)[0] for process in both]
        self.assertEqual([process.returncode for process in both], [0, 0], said)
        self.assertEqual(len(list(self.folder.glob("*.c.*"))), 4, "they did not meet")
        self.assertEqual(sorted(p.name for p in (self.folder / "c").iterdir()), ["shim.o", "threads.o"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
