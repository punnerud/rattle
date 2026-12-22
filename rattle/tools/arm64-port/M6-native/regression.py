#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run local checks against a completed --m6-native-arm64 build archive.

From tools/arm64-port on Apple Silicon, with Xcode Command Line Tools
and rustc installed, use

    python3 -B M6-native/regression.py /path/to/build-native-work
    python3 -B M6-native/regression.py /path/to/build-native-work --assembler

Pass the work directory containing tree.crates and dist/. The archive
must support merged O3 objects, native Boolean results, short constants
and import checking. The driver verifies the archive before executing
its compiler. It builds test programs without rebuilding the compiler.

--proofs needs ANTT and generated mounts. It checks the exact native
popcount object, the standalone Mid selector object and the local
indexing lemmas. It does not certify the entire compiler.
--assembler adds the standard library callback test and the 17-crate O3 and baseline comparison, then builds
the signed executable in the same retained directory. Its path is printed
by compare-std.py. The driver stops at the first failed check.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent


def regression(archive, assembler, proofs=False):
    archive = archive.resolve(strict=True)
    compiler = archive / "dist/rattle-aarch64-macos"
    env = {**os.environ, "RATTLE_BIN": str(compiler)}

    def run(script, *args, capture=False):
        print(f"Running {script}", flush=True)
        result = subprocess.run(
            [sys.executable, "-B", HERE / script, *args], env=env,
            stdout=subprocess.PIPE if capture else None, text=True,
        )
        if capture:
            print(result.stdout, end="", flush=True)
        result.check_returncode()
        return result.stdout

    run("archive.py", archive)
    run("modes.py", compiler, "--direct-o3", "--object-o3", "--merged-o3")
    run("report.py", compiler)
    if proofs:
        with tempfile.TemporaryDirectory() as tmp:
            env.setdefault("M6_NATIVE_OBJECT", str(Path(tmp)/"native.o"))
            run("check.py")
            run("../M7-count/pop.py", "--object", env["M6_NATIVE_OBJECT"])
            run("../M6-abi/guards.py", env["M6_NATIVE_OBJECT"])
            env["M6_O3_OBJECT"] = str(Path(tmp)/"mid.o")
            run("../M6-o3/check.py")
            for suite in ("immediate", "shifts", "logic-imm", "stride", "stride-power"):
                run(f"../M7-{suite}/check.py")
    else:
        run("check.py")
    run("../M6-object/check.py", compiler, "--direct-bool")
    run("../M6-constants/check.py", compiler)
    run("../M6-scalar/check.py", compiler)
    run("../M6-object-ffi/check.py", compiler, "--direct-o3")
    run("../M6-object-ffi/transitive.py", compiler)
    run("../M6-object-ffi/transitive.py", compiler, "--library-crates")
    if assembler:
        run("../M6-object-ffi/standard.py", compiler)
        output = run("../M5-quick/compare-std.py", compiler, "--native-o3", capture=True)
        work = Path(output.partition("\n")[0])
        if not work.is_absolute() or not (work / "rattle.crates").is_file():
            raise ValueError("compare-std.py did not report a retained assembler directory")
        run("direct.py", compiler, work)
    print("ARM64 native regression checks passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive", type=Path, help="completed build-native.sh work directory")
    parser.add_argument("--assembler", action="store_true", help="also run the 17-crate comparison and direct link")
    parser.add_argument("--proofs", action="store_true", help="check native popcount and Mid object witnesses with AnTT")
    args = parser.parse_args()
    try:
        regression(args.archive, args.assembler, args.proofs)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode if error.returncode > 0 else 1)
