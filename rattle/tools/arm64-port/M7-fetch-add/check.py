# SPDX-License-Identifier: Apache-2.0
"""Check the 32-bit fetch-add model and optionally run the exact Quick leaf."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section


def words(obj):
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    entries = [(int(a, 16), name) for a, name in re.findall(
        r"^([0-9a-fA-F]+) [tT] (.+)$", symbols, re.M)]
    start, = (a for a, name in entries if name == "atomic::add")
    end = min((a for a, _ in entries if a > start), default=len(code))
    if end - start != 32 or start % 4:
        raise ValueError("review atomic::add layout")
    *leaf, padding = struct.unpack("<8I", code[start:end])
    if padding:
        raise ValueError("review atomic::add padding")
    return leaf


def witness(code):
    values = " ".join(str(w) for w in code)
    return f"\npub emitted : body {values}\nemitted = (refl, refl, refl, refl, refl, refl, refl)\n"


def main():
    if len(sys.argv) > 2:
        raise SystemExit("usage: check.py [quick.o]")
    os.nice(10)
    command = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"]
    subprocess.run(command, cwd=here, check=True)
    model = (here / "src/Lib.antt").read_text()
    project = json.loads((here / "antt-project.json").read_text())
    project["mounts"] = {k: str((here / v).resolve()) for k, v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(project))

        def check(text, failure=None):
            (root / "src/Lib.antt").write_text(text)
            result = subprocess.run(command, cwd=root, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            if failure is None:
                if result.returncode or not re.search(r"0 rejected, 0 with holes", result.stdout):
                    raise RuntimeError(result.stdout)
            elif result.returncode != 1 or f"in `{failure}`" not in result.stdout:
                raise RuntimeError(f"expected failure in {failure}: {result.stdout[:500]}")
            else:
                print("Rejected mutation in", failure)

        for old, new, name in [
            ("0xB8E60010", "0xB8660010", "fields"),
            ("0xB8E60010", "0xB8A60010", "fields"),
            ("old = observed % limit", "old = replacement", "effect"),
            ("store 4 m a replacement", "store 8 m a replacement", "effect"),
            ("observed + amount", "observed + 2", "effect"),
            ("rmw / 1073741824", "rmw / 2147483648", "bridge"),
            ("setup / 32 % 65536", "setup / 64 % 65536", "bridge"),
            ("j < i + limit", "j ≤ i + limit", "distinct"),
            ("many 20001 m a", "many 20000 m a", "fixture"),
        ]:
            if model.count(old) != 1:
                raise RuntimeError(old)
            check(model.replace(old, new), name)

        if len(sys.argv) == 1:
            return
        code = words(Path(sys.argv[1]))
        check(model + witness(code))
        for index in range(7):
            bad = list(code)
            bad[index] ^= 1
            check(model + witness(bad), "emitted")
        # The matching seven words have no PC-relative operands. Only copy
        # this exact, checked body into a separate signed executable.
        assembly = root / "leaf.s"
        assembly.write_text(".text\n.p2align 2\n.globl _fetch_increment\n_fetch_increment:\n"
                            + "".join(f".long 0x{w:08x}\n" for w in code))
        exe = root / "probe"
        subprocess.run(["clang", "-arch", "arm64", "-O2", "-Wall", "-Werror",
                        here / "probe.c", assembly, "-o", exe], check=True)
        subprocess.run([exe], check=True, timeout=30)


if __name__ == "__main__":
    main()
