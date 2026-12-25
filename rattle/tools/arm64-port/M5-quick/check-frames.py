# SPDX-License-Identifier: Apache-2.0
"""Check the Quick ARM64 frame shape and actual runtime stack checks."""
from pathlib import Path
import os
import re
import signal
import subprocess
import sys

work = Path(sys.argv[1])
assembly = subprocess.check_output(["otool", "-tv", work / "calls-quick.o"], text=True)


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def function(name):
    body, = re.findall(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    # A baseline function opens the frame before checking the stack.
    instructions = [" ".join(line.split()[1:]) for line in body.splitlines()]
    require(instructions[0].startswith("sub x6, sp, #"), name + " used fallback")
    total = int(instructions[0].split("#")[1], 0)
    require(total >= 16 and total % 16 == 0, name + " misaligned")
    limit = re.fullmatch(r"b\.lt (0x[0-9a-f]+)", instructions[2])
    require(instructions[1] == "cmp x6, x27" and limit, name + " missing limit check")
    lines = {int(line.split()[0], 16): i for i, line in enumerate(body.splitlines())}
    end = lines.get(int(limit[1], 16))
    require(end and instructions[end] == "b _overflow" and instructions[end-1] != "b _overflow",
            name + " checks its limit elsewhere")
    # Compact Quick code has no word after the B.cond, and the wide form a NOP.
    first = 4 if instructions[3] == "nop" else 3
    require(instructions[first:first+2] == ["stp x29, x30, [sp, #-0x10]!", "mov x29, sp"],
            name + " missing frame record")
    require(not any(re.match(r"\w+ [wx]29,", op) for op in instructions[first+2:]
                    if not op.startswith("ldp ")), name + " reused x29")
    returns = [i for i, op in enumerate(instructions) if op == "ret"]
    require(returns, name + " missing return")
    for i in returns:
        require(instructions[i-1] == "ldp x29, x30, [sp], #0x10", name + " missing restore")
        if total > 16:
            require(instructions[first+2] == f"sub sp, sp, #{total-16:#x}" and
                    instructions[i-2] == f"add sp, sp, #{total-16:#x}", name + " mismatched frame")
    return instructions


for name in ("send", "constants"):
    ops = function(name)
    require(sum(op.startswith("str ") and "[sp" in op for op in ops) >= 3, name + " missing stack arguments")
    require('bl "app::last"' in ops, name + " missing direct call")
require("blr x6" in function("apply"), "missing descriptor call")
require('bl "app::recursive"' in function("recursive"), "missing recursive call")
require('bl "app::sub"' in function("reverse"), "missing argument swap call")
for name in ("across", "last"):
    function(name)

# The runtime deliberately uses BRK for a stack-limit failure. A fault on
# a guard page would be SIGBUS or SIGSEGV and is a failed test.
for mode in ("quick", "baseline"):
    result = subprocess.run([work / ("calls-" + mode)], timeout=30,
                            env={**os.environ, "RATTLE_STACK_BYTES": "16384"})
    require(result.returncode == -signal.SIGTRAP, f"{mode} stack limit returned {result.returncode}")
print("Quick frame shapes and both 16 KiB stack limits passed")
