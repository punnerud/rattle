#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""inputs.py WORK: starts a program so that what it gets isn't as the caller gave it, and compares what std shows.

dyld takes the variables whose names begin with `DYLD_` out of the environment of a program that is signed with the
hardened runtime, which notarization asks for. It moves the pointers and leaves the strings, so the strings that are
left don't lie one after another. A caller may also give no arguments at all.

RATTLE_BIN, STORE and JOBS are those of run.sh. PROGRAM is a program that is built already, to try instead."""
import ctypes, os, shutil, subprocess, sys

here = os.path.dirname(os.path.realpath(__file__))
work = os.path.abspath(sys.argv[1]); os.makedirs(work, exist_ok=True)
plain, hardened = os.path.join(work, "plain"), os.path.join(work, "hardened")
if "PROGRAM" in os.environ:
    shutil.copy(os.environ["PROGRAM"], plain)
else:
    store = ["--store", os.environ["STORE"]] if os.environ.get("STORE") else []
    subprocess.run(["bash", here + "/../../tools/rattle-mac/build.sh", here + "/inputs.crates", "-o", plain,
                    "--jobs", os.environ.get("JOBS", "2"), *store], stdin=subprocess.DEVNULL, check=True)
shutil.copy(plain, hardened)
subprocess.run(["codesign", "-f", "-s", "-", "--options", "runtime", hardened], check=True, capture_output=True)

libc = ctypes.CDLL(None, use_errno=True)


def start(path, arguments, variables):
    """The exit status and the output. `os.posix_spawn` refuses an empty list of arguments, so this calls C's."""
    strings = lambda all: (ctypes.c_char_p * (len(all) + 1))(*all, None)
    out, into = os.pipe()
    actions = ctypes.c_void_p(); child = ctypes.c_int()
    libc.posix_spawn_file_actions_init(ctypes.byref(actions))
    libc.posix_spawn_file_actions_adddup2(ctypes.byref(actions), into, 1)
    failed = libc.posix_spawn(ctypes.byref(child), path.encode(), ctypes.byref(actions), None, strings(arguments), strings(variables))
    os.close(into)
    if failed: raise OSError(failed, os.strerror(failed))
    with os.fdopen(out, "rb") as file: text = file.read()
    return os.waitstatus_to_exitcode(os.waitpid(child.value, 0)[1]), text.decode()


def expected(arguments, variables):
    shown = [f'argument "{it.decode()}"' for it in arguments]
    shown += [f'argument from the back "{it.decode()}"' for it in reversed(arguments)]
    for it in variables:
        name, value = it.decode().split("=", 1)
        shown += [f'variable "{name}"="{value}"', f'found Some("{value}")']
    return "".join(it + "\n" for it in shown)


one, two, gone, other = b"ONE=first value", b"TWO=2", b"DYLD_NOTHING=1", b"DYLD_NOTHING_MORE=a longer value"
several = [b"inputs", b"", b"an argument", b"DYLD_NOTHING=1"]
trials = {
    "nothing to remove": (several, [one, two]),
    "removed before": (several, [gone, one, two]),
    "removed between": (several, [one, gone, two]),
    "removed after": (several, [one, two, gone]),
    "removed everywhere": (several, [gone, one, other, gone, two, other]),
    "all removed": (several, [gone, other]),
    "no variables": (several, []),
    "no arguments": ([], [one, two]),
    "no arguments, removed first": ([], [gone, one, two]),
    "nothing at all": ([], []),
    "many": ([b"inputs"] + [b"a%d" % it for it in range(2000)], [x for it in range(500) for x in (b"V%d=%d" % (it, it), b"DYLD_V%d=%d" % (it, it))]),
}
wrong = 0
for name, (arguments, variables) in trials.items():
    for path in (plain, hardened):
        kept = [it for it in variables if path == plain or not it.startswith(b"DYLD_")]
        status, text = start(path, arguments, variables)
        good = (status, text) == (0, expected(arguments, kept)); wrong += not good
        print("ok   " if good else "WRONG", os.path.basename(path), name, flush=True)
        if not good: print(f"  status {status}\n  got      {text[:600]!r}\n  expected {expected(arguments, kept)[:600]!r}")
sys.exit(wrong > 0)
