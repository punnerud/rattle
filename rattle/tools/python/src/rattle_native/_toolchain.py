# SPDX-License-Identifier: Apache-2.0
"""Find the compiler and the other tools. Nothing here downloads or installs anything."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, NamedTuple, Optional

from . import _platform

LIBRARY = "tools/rattle-mac/library.sh"


class ToolError(RuntimeError):
    """A tool that a build needs is missing."""


class Tools(NamedTuple):
    rattle: Path
    # rattle/ with library/ and the Darwin runtime, from the same release as the compiler.
    tree: Path
    # The prebuilt standard library, or None: the first build then compiles it.
    bundle: Optional[Path]
    # The folder with library.sh and rattle-build.
    scripts: Path
    rustc: str


def scripts():
    """library.sh and what it reads: from the checkout, else from the installed package."""
    here = Path(__file__).resolve().parent
    checkout = here.parents[3] if len(here.parents) > 3 else here
    for root in (checkout, here / "_sources"):
        if (root / LIBRARY).is_file() and (root / "tools/cargo/rattle-build/src").is_dir():
            return root
    raise ToolError("this copy of rattle-native lacks library.sh: install it again with pip")


def _is_tree(path):
    return (path / "library/core").is_dir() and (path / "tools/rattle-mac/crates.py").is_file()


def find_rattle():
    given = os.environ.get("RATTLE_BIN")
    found = given or shutil.which("rattle")
    if not found:
        raise ToolError(f"no Rattle compiler: run `{_platform.INSTALL_RATTLE}`, or set RATTLE_BIN")
    path = Path(found).resolve()
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ToolError(f"RATTLE_BIN: {found} is not an executable")
    return path


def find_tree(rattle):
    given = os.environ.get("RATTLE_SRC")
    if given:
        for path in (Path(given), Path(given) / "rattle"):
            if _is_tree(path):
                return path.resolve()
        raise ToolError(f"RATTLE_SRC: {given} has no library/core and tools/rattle-mac")
    for path in (rattle.parent.parent / "libexec/rattle", scripts()):
        if _is_tree(path):
            return path.resolve()
    raise ToolError(
        f"{rattle} has no library sources beside it: run `{_platform.INSTALL_RATTLE}`, or set RATTLE_SRC to the "
        "rattle/ folder of a checkout at the compiler's release"
    )


def find_bundle(rattle):
    given = os.environ.get("RATTLE_LIB")
    if given == "none":
        return None
    path = Path(given or rattle.parent.parent / _platform.BUNDLE)
    if given and not (path / "MANIFEST.json").is_file():
        raise ToolError(f"RATTLE_LIB: {given} has no MANIFEST.json")
    return path if (path / "MANIFEST.json").is_file() else None


def find():
    """Every tool, or a ToolError that names the first one missing."""
    rattle = find_rattle()
    tree = find_tree(rattle)
    rustc = os.environ.get("RUSTC") or shutil.which("rustc")
    if not rustc:
        raise ToolError(f"no rustc: run `{_platform.INSTALL_RUST}`, or set RUSTC")
    if not shutil.which("clang") or not _run(["xcrun", "--find", "clang"]):
        raise ToolError(f"no clang: run `{_platform.INSTALL_CLANG}`")
    return Tools(rattle, tree, find_bundle(rattle), scripts(), rustc)


def _run(command):
    try:
        done = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True
        )
    except OSError:
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


_sums = {}


def rattle_sum(rattle):
    """The compiler's sha256. It is read again only if the file changed."""
    stat = rattle.stat()
    key = (str(rattle), stat.st_ino, stat.st_size, stat.st_mtime_ns)
    if key not in _sums:
        _sums[key] = sha256_file(rattle)
    return _sums[key]


def tree_sum(tree):
    """The library's and the runtime's files by name, size and time, which is enough to see an edit."""
    digest = hashlib.sha256(str(tree).encode())
    for part in ("library", "compiler/backend/runtime/darwin", "tools/arm64-port/W6.3"):
        for folder, folders, files in os.walk(tree / part):
            folders.sort()
            for name in sorted(files):
                path = os.path.join(folder, name)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                digest.update(f"{path}\0{stat.st_size}\0{stat.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def identity(tools):
    """What a cached build depends on besides its own sources and options."""
    digest = hashlib.sha256()
    for part in (
        rattle_sum(tools.rattle),
        tree_sum(tools.tree),
        _run([tools.rustc, "-vV"]),
        _run(["clang", "--version"]),
        _run(["xcrun", "--show-sdk-version"]),
    ):
        digest.update(part.encode() + b"\0")
    here = Path(__file__).resolve().parent
    files = [tools.scripts / LIBRARY, here / "_bindings.py", here / "_types.py", here / "_build.py"]
    files.append(here / "_platform.py")
    files.append(tools.scripts / "tools/rattle-mac/large-link.sh")
    files += sorted((tools.scripts / "tools/rattle-mac/library").iterdir())
    files += sorted((tools.scripts / "tools/cargo/rattle-build/src").iterdir())
    for path in files:
        digest.update(f"{path.name}\0{sha256_file(path)}\n".encode())
    return digest.hexdigest()


def bundle_matches(tools):
    if not tools.bundle:
        return False
    manifest = json.loads((tools.bundle / "MANIFEST.json").read_text())
    return (
        manifest.get("format") == 1
        and manifest.get("target") == _platform.TARGET
        and manifest.get("rattle_sha256") == rattle_sum(tools.rattle)
    )


# ------------------------------------------------------------------------------------------ doctor


class Finding(NamedTuple):
    ok: bool
    name: str
    text: str
    # A finding that isn't required for a build.
    optional: bool = False


def doctor() -> List[Finding]:
    """Each tool, whether it was found, and the command that installs it."""
    found = []

    def check(name, function, optional=False):
        try:
            text = function()
            found.append(Finding(True, name, str(text), optional))
        except (ToolError, OSError, ValueError) as error:
            found.append(Finding(False, name, str(error), optional))

    def system():
        if _platform.parse_version(_platform.version()) < _platform.OLDEST:
            raise ToolError(f"macOS {_platform.version()}: macOS 13 or later is needed")
        return f"arm64 macOS {_platform.version()}"

    def tree():
        return find_tree(find_rattle())

    def rustc():
        path = os.environ.get("RUSTC") or shutil.which("rustc")
        version = _run([path, "-V"]) if path else ""
        if not version:
            raise ToolError(f"not found: run `{_platform.INSTALL_RUST}`, or set RUSTC")
        number = re.search(r" (\d+)\.(\d+)", version)
        if number and tuple(map(int, number.groups())) < (1, 82):
            raise ToolError(f"{version} is too old: 1.82 or newer is needed")
        return f"{path} ({version})"

    def clang():
        if not _run(["xcrun", "--find", "clang"]):
            raise ToolError(f"not found: run `{_platform.INSTALL_CLANG}`")
        return _run(["clang", "--version"]).splitlines()[0]

    def bundle():
        rattle = find_rattle()
        path = find_bundle(rattle)
        if not path:
            raise ToolError("not found: the first build compiles it, which takes 10 to 20 minutes")
        if not bundle_matches(Tools(rattle, path, path, path, "")):
            raise ToolError(f"{path} is from another compiler, so the first build compiles it")
        return path

    def prover():
        path = find_tree(find_rattle()) / "tools/prove/rattle-prove"
        if not path.is_file():
            raise ToolError("not found: verify=True and `check` need tools/prove/rattle-prove")
        return path

    check("system", system)
    check("rattle", find_rattle)
    check("library sources", tree)
    check("rustc", rustc)
    check("clang", clang)
    check("library.sh", lambda: scripts() / LIBRARY)
    check("prebuilt library", bundle, optional=True)
    check("prover", prover, optional=True)
    return found
