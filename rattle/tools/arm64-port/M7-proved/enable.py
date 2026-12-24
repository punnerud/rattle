# SPDX-License-Identifier: Apache-2.0
"""enable.py WORK: gives WORK/tree, build-native's fresh archive, the proved A64 encoder.

The compiler that is then built writes the code of the baseline generator that `compiler/backend/arm64/prove.py`
proves, from the same files: `arm64/over/` goes over the compiler's own, as in `prove.py`, and the `assembler` crate is
x86/assembler with those files. The older encoder stays for the options that build-native.sh lists. bootstrap/steps.sh takes it for RATTLE_TARGET=aarch64-macos-proved."""
import os, shutil, sys
from pathlib import Path


def enable(rattle):
    over = rattle / "compiler/backend/arm64/over"
    absent = (over / "absent").read_text().split()
    for name in absent: (rattle / name).unlink()
    for at in sorted(over.rglob("*")):
        name = at.relative_to(over)
        if at.is_dir() or str(name) in ("absent", "README.md"): continue
        to = rattle / name
        os.makedirs(to.parent, exist_ok=True)
        shutil.copyfile(at, to)
    # Its linker signs with our own SHA-256, so that nothing is taken for granted about Apple's.
    digest = rattle / "compiler/backend/macho/image/src/sign/digest.rs"
    text = digest.read_text()
    start = text.index('#[cfg(target_os = "macos")]')
    ours = "pub use super::sha256_into as sha256;"
    if text.count(ours) != 1: sys.exit("digest.rs isn't as expected")
    digest.write_text(text[:start] + ours + "\n")


if __name__ == "__main__":
    tree = Path(sys.argv[1]).resolve() / "tree"
    if (tree / ".git").exists() or not (tree / "rattle/tools/release/build-native.sh").is_file():
        sys.exit("expected a fresh native build archive")
    enable(tree / "rattle")
