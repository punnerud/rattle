#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""run.py: calls libSystem's functions on this Mac as `src/` describes them, and as wrong descriptions do.

    ANTT=... run.py

The numbers come from `src/` by `antt nf`. Each call is made in a process of its own. A wrong description changes a
module's text in a copy, and then the same trial has to fail."""
import ctypes, os, re, shutil, signal, subprocess, sys, tempfile
here = os.path.dirname(os.path.dirname(os.path.realpath(__file__))); rattle = os.path.realpath(f"{here}/../..")

def numbers(at, module, *names):
    """What these compute to, each a list of numbers."""
    out = []
    for name in names:
        r = subprocess.run([os.environ["ANTT"], "nf", f"{at}/src/{module}.antt", name], capture_output=True, text=True)
        if r.returncode: sys.exit(r.stdout + r.stderr)
        out.append([int(n) for n in re.findall(r"\b\d+\b", r.stdout.split("=", 1)[-1])])
    return out

def in_child(run):
    """The status of a process that does this: what `run` returns, or minus the signal that ended it."""
    child = os.fork()
    if child == 0:
        try: code = run()
        except BaseException: code = 99
        os._exit(code)
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])

def sigaction(at):
    """SIGPIPE ends a process that writes to a pipe without a reader, unless the call has said to ignore it."""
    (number,), action, (failed,), (size,) = numbers(at, "Sigaction", "SIGPIPE", "ignore_action", "failed", "action_size")
    c = ctypes.CDLL(None, use_errno=True); c.sigaction.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    c.write.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]; c.write.restype = ctypes.c_ssize_t
    def writes(asks):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL); reads_end, end = os.pipe(); os.close(reads_end)
        # The action ends where a page that can't be read begins, so the call reads no more than it says.
        import mmap
        page = mmap.PAGESIZE; pages = mmap.mmap(-1, 2 * page); start = ctypes.addressof(ctypes.c_char.from_buffer(pages))
        c.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        if c.mprotect(start + page, page, 0): return 98
        ctypes.memmove(start + page - size, bytes(action), min(size, len(action)))
        if asks and c.sigaction(number, start + page - size, None) != 0: return 97
        return 1 if c.write(end, b"x", 1) == -1 else 96
    def fails(): return 1 if c.sigaction(9, bytes(action), None) & 0xFFFFFFFF == failed else 95  # SIGKILL can't be ignored.
    return in_child(lambda: writes(False)) == -signal.SIGPIPE and in_child(lambda: writes(True)) == 1 and in_child(fails) == 1

trials = {"Sigaction": sigaction}
wrong = {
    "Sigaction": [("the default action", "[ 1, 0, 0, 0, 0,", "[ 0, 0, 0, 0, 0,"), ("the signal before", "SIGPIPE = 13", "SIGPIPE = 12"),
                  ("half an action", "action_size = 16", "action_size = 8")],
}

def main():
    bad = 0
    def tell(good, text):
        nonlocal bad; bad += not good; print("ok " if good else "BAD", text, flush=True)
    for module, trial in trials.items():
        tell(trial(here), f"{module}: this Mac does as it says")
        for name, old, new in wrong[module]:
            with tempfile.TemporaryDirectory() as at:
                shutil.copytree(f"{here}/src", f"{at}/logic/darwin/src"); shutil.copy(f"{here}/antt-project.json", f"{at}/logic/darwin")
                os.symlink(f"{rattle}/logic/semantics", f"{at}/logic/semantics"); os.symlink(f"{rattle}/antt", f"{at}/antt")
                file = f"{at}/logic/darwin/src/{module}.antt"; text = open(file).read(); assert text.count(old) == 1, name
                open(file, "w").write(text.replace(old, new))
                tell(not trial(f"{at}/logic/darwin"), f"{module}, {name}: this Mac doesn't")
    print(f"{'FAILED' if bad else 'passed'}: {bad} surprises"); sys.exit(bad > 0)

if __name__ == "__main__": main()
