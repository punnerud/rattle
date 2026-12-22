# SPDX-License-Identifier: Apache-2.0
"""Exercise live and unused imports with all seven standard library crates."""
from pathlib import Path
import argparse
import subprocess
import sys
import tempfile
from transitive import MIXED, TYPED, CLIENT, RUNTIME

ROOT = Path(__file__).resolve().parents[3]
MAIN = """fn main() -> u8 {
    let mut values = Vec::new();
    values.push(21u64);
    values.push(7u64);
    if helper::read(values[0]) != 42 { return 1; }
    if helper::read(values[1]) != 14 { return 2; }
    42
}
"""


def check(compiler, work):
    def run(*args):
        subprocess.run(args, cwd=work, check=True, timeout=900)

    (work/"main.rt").write_text(MAIN)
    (work/"helper.rt").write_text(TYPED + MIXED)
    (work/"client.c").write_text(CLIENT)
    manifest = work/"test.crates"
    manifest.write_text("helper helper.rt core std\napp main.rt core helper std\n")
    run(sys.executable, ROOT/"tools/rattle-mac/crates.py", "plan", manifest, ROOT/"library", work)
    rows = [line.split() for line in (work/"rattle.crates").read_text().splitlines()]
    libraries = ["core", "os", "access", "heap", "global", "alloc", "std"]
    if sorted(row[0] for row in rows) != sorted(libraries + ["app", "helper"]):
        raise ValueError(rows)
    sources = [name+"="+",".join(rest) for name, *rest in rows]
    native = []
    for source in (RUNTIME/"shim.c", RUNTIME/"threads.c", work/"client.c"):
        obj = source.stem+".o"
        run("cc", "-arch", "arm64", "-O2", "-c", source, "-o", obj)
        native.extend(["--native-object", obj])
    for mode, flags in (("baseline", ["--baseline"]), ("native", ["-O3", "--whole-program"])):
        exe = work/mode
        link = ["--executable", *native] if mode == "native" else []
        output = exe if link else work/"baseline.o"
        run(compiler, "build", "--target", "aarch64-macos", "--threads", "3",
            "--crate-name", "app", "--unproved", "--library-crates", ",".join(libraries),
            "--output", output, *flags, *link, *sources)
        if not link:
            run("cc", "-arch", "arm64", "-Wl,-dead_strip", output, *native[1::2], "-o", exe)
        run("codesign", "--verify", "--strict", exe)
        result = subprocess.run([exe], capture_output=True, timeout=30)
        if (result.returncode, result.stdout, result.stderr) != (42, b"", b""):
            raise ValueError(result)
        print(mode, "signed program returned 42 with std, C callback and unused import", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(args.compiler.resolve(strict=True), Path(tmp))
