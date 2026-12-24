#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""one_step.py: runs one step of the checker, and says whether it was accepted.

It is a file of its own because its hash is compared before a step is taken from an earlier run (ci_proofs.py's Kept): another way of
running a step, or of reading its answer, is another check. Keep it small. A change here means that no step is taken until a run
from nothing has made them again, and the pin has moved."""
import os, subprocess, tempfile

# What a step sees besides RATTLE_* and ANTT_*, which are in the key. Nothing else that is set can change an answer.
ENV = ("HOME", "PATH", "TMPDIR")


def environment():
    return {k: v for k, v in os.environ.items() if k in ENV or k.startswith(("RATTLE_", "ANTT_"))}


def run(words, cwd):
    """The exit code, what it said, and what it used. A signal is a negative code."""
    with tempfile.TemporaryFile() as said:
        p = subprocess.Popen(words, cwd=cwd, env=environment(), stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT)
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = code = os.waitstatus_to_exitcode(status)
        said.seek(0)
        return code, said.read().decode(errors="replace"), usage


def accepted(code): return code == 0
