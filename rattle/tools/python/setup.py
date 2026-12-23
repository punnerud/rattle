# SPDX-License-Identifier: Apache-2.0
"""Copies library.sh and what it reads into the package, from their one place in the repository.

An sdist already has the copies, so a build from it leaves them as they are.
"""

import platform
import shutil
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.dist_info import dist_info
from setuptools.command.editable_wheel import editable_wheel

here = Path(__file__).resolve().parent
rattle = here.parents[1]
FILES = (
    "tools/rattle-mac/library.sh",
    "tools/rattle-mac/large-link.sh",
    "tools/rattle-mac/library/catch.c",
    "tools/rattle-mac/library/catch.s",
    "tools/rattle-mac/library/driver.rs",
    "tools/rattle-mac/library/library.h",
    "tools/rattle-mac/library/panic.c",
    "tools/rattle-mac/library/pin.c",
    "tools/rattle-mac/library/rattle.h",
    "tools/rattle-mac/library/redirect.rs",
    "tools/rattle-mac/library/start.c",
    "tools/cargo/rattle-build/src/bindings.rs",
    "tools/cargo/rattle-build/src/lib.rs",
    "tools/cargo/rattle-build/src/library_runtime.rs",
    "tools/cargo/rattle-build/src/macho.rs",
    "tools/cargo/rattle-build/src/runtime.rs",
)
sources = here / "src/rattle_native/_sources"
if (rattle / FILES[0]).is_file():
    shutil.rmtree(sources, ignore_errors=True)
    for name in FILES:
        (sources / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(rattle / name, sources / name)
    for name in ("LICENSE", "NOTICE"):
        shutil.copy(rattle / name, here / name)
missing = [name for name in FILES if not (sources / name).is_file()]
if missing:
    raise SystemExit(f"setup.py: not a checkout or a complete sdist: no {missing[0]}")


def refused():
    """An sdist can be made anywhere. An install stops here on a system that isn't supported."""
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit(
            "rattle-native works only on Apple Silicon Macs (arm64 macOS 13 or later) today, "
            f"and this Python is {platform.machine()} on {sys.platform}"
        )


class Metadata(dist_info):
    def run(self):
        refused()
        super().run()


class Editable(editable_wheel):
    def run(self):
        refused()
        super().run()


class Wheel(bdist_wheel):
    """Python only, but useful on one system, so pip elsewhere doesn't take it."""

    def run(self):
        refused()
        super().run()

    def get_tag(self):
        return "py3", "none", "macosx_13_0_arm64"


setup(cmdclass={"dist_info": Metadata, "editable_wheel": Editable, "bdist_wheel": Wheel})
