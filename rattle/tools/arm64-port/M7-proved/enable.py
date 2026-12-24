# SPDX-License-Identifier: Apache-2.0
"""enable.py WORK: gives WORK/tree, build-native's fresh archive, the proved A64 encoder.

The compiler that is then built writes the code of the baseline generator that `compiler/backend/arm64/prove.py`
proves, from the same files: `arm64/over/` goes over the compiler's own, as in `prove.py`, and the `assembler` crate is
x86/assembler with those files. The older encoder stays for the options that build-native.sh lists. bootstrap/steps.sh
takes it for RATTLE_TARGET=aarch64-macos-proved.
Quick's encoder is among those files. It takes its words from arm64/performs, which has no build of its own in Bazel yet. A
function with a form that has no words there is refused, and gets the baseline's code. `object -O3` takes the functions
whose instructions all have words there."""
import os, shutil, sys
from pathlib import Path


PERFORMS = """load("//bazel:rules.bzl", "rattle_library")

rattle_library(
    name = "arm64_performs",
    proves_on_build = False,
    const_eval = True,
    deps = [
        "//compiler/backend/x86/inst:x64",
        "//compiler/backend/x86/machine",
        "//library/std",
    ],
)
"""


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
    # The words of O3's instructions. Bazel doesn't build this crate yet, so its own BUILD.bazel names no library.
    performs = rattle / "compiler/backend/arm64/performs/BUILD.bazel"
    performs.write_text(PERFORMS)
    # Quick's encoder in over/ takes its words from there too.
    quick = rattle / "compiler/backend/codegen/quick/BUILD.bazel"
    text = quick.read_text()
    if text.count("    deps = [\n") != 1: sys.exit("Quick's BUILD.bazel isn't as expected")
    quick.write_text(text.replace("    deps = [\n", '    deps = [\n        "//compiler/backend/arm64/performs:arm64_performs",\n'))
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
