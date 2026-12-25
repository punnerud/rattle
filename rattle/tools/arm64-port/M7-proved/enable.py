# SPDX-License-Identifier: Apache-2.0
"""enable.py WORK: gives WORK/tree, build-native's fresh archive, the proved A64 encoder.

The compiler that is then built writes the code of the baseline generator that `compiler/backend/arm64/prove.py`
proves, from the same files: `arm64/over/` goes over the compiler's own, as in `prove.py`, and the `assembler` crate is
x86/assembler with those files. The older encoder stays for the options that build-native.sh lists. bootstrap/steps.sh
takes it for RATTLE_TARGET=aarch64-macos-proved.
Quick's encoder is among those files. It takes its words from arm64/performs, which has no build of its own in Bazel yet. A
function with a form that has no words there is refused, and gets the baseline's code. `object -O3` takes the functions
whose instructions all have words there. Both also ask arm64/leaving whether the finished words keep X18 to X29."""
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

LEAVING = """load("//bazel:rules.bzl", "rattle_library")

rattle_library(
    name = "arm64_leaving",
    proves_on_build = False,
    deps = ["//library/std"],
)
"""

# The encoders of Quick and O3 take their words from arm64/performs, and what O3 refuses goes to Quick.
# The compiler's own crate tells the assembler of `--far-calls`.
ENCODERS = ["//compiler/backend/arm64/leaving:arm64_leaving", "//compiler/backend/arm64/performs:arm64_performs"]
NEEDS = {
    "codegen/quick": ENCODERS,
    "codegen/optimizing/emit": ENCODERS,
    "build": ["//compiler/backend/codegen/quick:flat"],
    "../cli/rattle": ["//compiler/backend/x86/assembler"],
}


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
    # Bazel doesn't build these two crates yet, so their own BUILD.bazel names no library.
    for crate, rule in (("performs", PERFORMS), ("leaving", LEAVING)):
        (rattle / "compiler/backend/arm64" / crate / "BUILD.bazel").write_text(rule)
    # The files in over/ need crates that these don't on x86-64. A BUILD.bazel in over/ would name each crate twice.
    for crate, needs in NEEDS.items():
        build = rattle / "compiler/backend" / crate / "BUILD.bazel"
        text = build.read_text()
        if text.count("    deps = [\n") != 1 or any(it in text for it in needs): sys.exit(f"{crate}/BUILD.bazel isn't as expected")
        build.write_text(text.replace("    deps = [\n", "    deps = [\n" + "".join(f'        "{it}",\n' for it in needs)))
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
