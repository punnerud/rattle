#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""near_words.py WORK: the 32-bit distances that the proved ARM64 encoder refers to everything with, from our own Mach-O
object. Linked with Apple's `ld` and with ours, a program has to find the right word at the end of each."""
import os
import subprocess
import sys
from pathlib import Path

from macho_link import build_driver, run

HERE = Path(__file__).resolve().parent
WANTED = [11, 22, 33, 44, 55, 0xCF]  # The header starts with 0xfeedfacf, and an exit status is its last byte.


def answers(program):
    os.chmod(program, 0o755)
    return [run([program, *["x"] * count]).returncode for count in range(len(WANTED))]


def programs(work, counts_from_end):
    name = f"near-{counts_from_end}"
    driver = run([work / "driver", work / f"{name}.o", work / f"{name}-ours", str(counts_from_end)])
    if driver.returncode:
        sys.exit(f"near_words: the driver ends with {driver.returncode} {driver.stdout}{driver.stderr}")
    subprocess.run(["cc", "-arch", "arm64", work / f"{name}.o", "-o", work / f"{name}-ld"], check=True)
    return driver.stdout, {linker: answers(work / f"{name}-{linker}") for linker in ("ld", "ours")}


work = Path(sys.argv[1]).resolve()
work.mkdir(parents=True, exist_ok=True)
if not (work / "driver").exists():
    build_driver(work, HERE / "near-words/main.rt", {"compiler/backend/macho": "macho", "compiler/backend/link": "link", "compiler/backend/object": "object",
                                                     "compiler/base": "base", "compiler/pool": "pool"})
said, right = programs(work, 1)
_, wrong = programs(work, 0)
faults = [f"{linker} gives {found}, not {WANTED}" for linker, found in right.items() if found != WANTED]
faults += [f"{linker} gives the right words for code that counts from the wrong end" for linker, found in wrong.items() if found == WANTED]
if said != "foreign Malformed\nfar MachMemory\n":
    faults.append(f"the links that have to fail: {said!r}")
if faults:
    sys.exit("\n  ".join(["near_words:", *faults]))
print(f"near_words: {len(WANTED)} distances, linked with ld and with ours, lead to the right words, and wrong code is seen")
