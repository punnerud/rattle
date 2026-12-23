# SPDX-License-Identifier: Apache-2.0
"""The distribution itself, and a user's wheel with a prebuilt dylib.

This downloads setuptools from PyPI into a temporary environment. Set RATTLE_NATIVE_OFFLINE=1 to skip it.
RATTLE_NATIVE_DIST names a folder with an sdist and a wheel to test in place of new ones.
"""

import email
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

import support

from rattle_native import __version__, _platform

SOURCES = {
    "tools/rattle-mac/library.sh",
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
}
MAKE = "from setuptools import build_meta as b; import sys; print(getattr(b, sys.argv[1])(sys.argv[2]))"


def run(*words, cwd=None, env=None, check=True):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    clean.update(env or {}, PIP_DISABLE_PIP_VERSION_CHECK="1")
    done = subprocess.run(
        [str(w) for w in words],
        cwd=cwd,
        env=clean,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    if check and done.returncode:
        raise AssertionError(f"{words} failed:\n{done.stdout}")
    return done


def environment(folder, *packages):
    run(sys.executable, "-m", "venv", folder)
    if packages:
        run(folder / "bin/python", "-m", "pip", "install", "-q", *packages)
    return folder / "bin/python"


@unittest.skipIf(os.environ.get("RATTLE_NATIVE_OFFLINE"), "RATTLE_NATIVE_OFFLINE is set")
class Wheels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="rattle-native-wheel-")
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name).resolve()
        cls.dist = cls.folder / "dist"
        cls.dist.mkdir()
        cls.builder = environment(cls.folder / "builder", "setuptools>=77")
        given = os.environ.get("RATTLE_NATIVE_DIST")
        if given:
            for path in Path(given).iterdir():
                shutil.copy(path, cls.dist)
        else:
            # The sdist from a copy, so that nothing is written in the checkout.
            tree = cls.folder / "checkout/tools/python"
            ignored = shutil.ignore_patterns(
                "*.egg-info", "_sources", "__pycache__", "build", "dist"
            )
            shutil.copytree(support.PACKAGE, tree, ignore=ignored)
            for name in SOURCES | {"LICENSE", "NOTICE"}:
                (cls.folder / "checkout" / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(support.RATTLE / name, cls.folder / "checkout" / name)
            run(cls.builder, "-c", MAKE, "build_sdist", cls.dist, cwd=tree)
        cls.sdist = next(cls.dist.glob("*.tar.gz"))
        if not given:
            # The wheel from the sdist alone.
            with tarfile.open(cls.sdist) as archive:
                archive.extractall(cls.folder / "unpacked")
            tree = next((cls.folder / "unpacked").iterdir())
            run(cls.builder, "-c", MAKE, "build_wheel", cls.dist, cwd=tree)
        cls.wheel = next(cls.dist.glob("rattle_native-*.whl"))
        run(cls.builder, "-m", "pip", "install", "-q", "--no-index", cls.wheel)

    def make_project(self):
        project = Path(tempfile.mkdtemp(dir=self.folder)) / "my-demo"
        run(self.builder, "-m", "rattle_native", "new", project, cwd=self.folder)
        return project

    def test_contents(self):
        self.assertEqual(self.sdist.name, f"rattle_native-{__version__}.tar.gz")
        self.assertEqual(
            self.wheel.name, f"rattle_native-{__version__}-py3-none-macosx_13_0_arm64.whl"
        )
        with tarfile.open(self.sdist) as archive:
            inside = {name.partition("/")[2] for name in archive.getnames()}
        prefix = "src/rattle_native/_sources/"
        self.assertLessEqual({prefix + name for name in SOURCES}, inside)
        self.assertLessEqual({"LICENSE", "NOTICE", "README.md", "setup.py"}, inside)
        with zipfile.ZipFile(self.wheel) as archive:
            names = set(archive.namelist())
            info = f"rattle_native-{__version__}.dist-info/"
            metadata = email.message_from_bytes(archive.read(info + "METADATA"))
            texts = {n: archive.read(n) for n in names}
        packed = {n.partition("_sources/")[2] for n in names if "_sources/" in n}
        self.assertEqual(packed, SOURCES)
        for name in SOURCES:
            here = (support.RATTLE / name).read_bytes()
            self.assertEqual(texts[f"rattle_native/_sources/{name}"], here)
        for name in ("rattle_native/py.typed", info + "licenses/LICENSE", info + "licenses/NOTICE"):
            self.assertIn(name, names)
        self.assertFalse([n for n in names if n.endswith((".pyc", ".dylib", ".so"))])
        self.assertLess(self.wheel.stat().st_size, 300_000)
        self.assertEqual(metadata["Name"], "rattle-native")
        self.assertEqual(metadata["License-Expression"], "Apache-2.0")
        self.assertIsNone(metadata["Requires-Dist"])
        head = "\n".join(f"{k}: {v}" for k, v in metadata.items())
        self.assertNotRegex(head, r"[\w.+-]+@[\w-]+\.\w")
        self.assertNotIn(str(Path.home()).encode(), b"".join(texts.values()))

    def test_install_elsewhere_says_what_works(self):
        with tarfile.open(self.sdist) as archive:
            folder = Path(tempfile.mkdtemp(dir=self.folder))
            archive.extractall(folder)
        code = "import platform; platform.machine = lambda: 'x86_64'\n" + MAKE
        tree = next(folder.iterdir())
        # An environment without the package, whose plugin would stop first.
        plain = environment(self.folder / "plain", "setuptools>=77")
        for step in ("prepare_metadata_for_build_wheel", "build_wheel"):
            done = run(plain, "-c", code, step, folder, cwd=tree, check=False)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("works only on Apple Silicon Macs", done.stdout.splitlines()[-1])
        run(plain, "-c", code, "build_sdist", folder, cwd=tree)

    def test_a_users_wheel(self):
        project = self.make_project()
        # The package works outside the checkout, from the scripts that it carries.
        where = run(
            self.builder,
            "-c",
            "from rattle_native import _toolchain as t; print(t.scripts())",
            cwd="/",
        )
        self.assertIn("site-packages/rattle_native/_sources", where.stdout)
        out = project / "dist"
        out.mkdir()
        run(self.builder, "-c", MAKE, "build_sdist", out, cwd=project)
        run(self.builder, "-c", MAKE, "build_wheel", out, cwd=project)
        with tarfile.open(next(out.glob("*.tar.gz"))) as archive:
            self.assertIn("my_demo-0.1.0/rattle/my_demo/src/lib.rt", archive.getnames())
        wheel = next(out.glob("*.whl"))
        self.assertEqual(wheel.name, "my_demo-0.1.0-py3-none-macosx_13_0_arm64.whl")
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            archive.extract("my_demo/libmy_demo.dylib", out)
            self.assertIn(b"Root-Is-Purelib: false", archive.read("my_demo-0.1.0.dist-info/WHEEL"))
        self.assertLessEqual(
            {"my_demo/_rattle.py", "my_demo/_rattle.pyi", "my_demo/py.typed"}, names
        )
        shown = run("vtool", "-show-build", out / "my_demo/libmy_demo.dylib").stdout
        major, minor = re.search(r"minos (\d+)\.(\d+)", shown).groups()
        self.assertEqual(_platform.wheel_tag([(int(major), int(minor))]), "macosx_13_0_arm64")

        # A new environment with no compiler. The sandbox refuses to open one, so a use would fail.
        user = environment(self.folder / "user")
        run(user, "-m", "pip", "install", "-q", "--no-index", "-f", self.dist, "-f", out, "my-demo")
        tools = [shutil.which(t) for t in ("rustc", "cargo", "clang", "rattle", "rattle-mac")]
        tools += [os.environ.get("RATTLE_BIN"), os.environ.get("RUSTC")]
        tools = {p for t in tools if t for p in (t, os.path.realpath(t))}
        rules = "".join(f'(literal "{t}")' for t in sorted(tools))
        code = (
            "import my_demo, shutil, sys\n"
            "assert not shutil.which('rattle') and not shutil.which('rustc')\n"
            "assert 'rattle_native._build' not in sys.modules\n"
            "assert __import__('rattle_native').__file__.startswith(sys.prefix)\n"
            "print(my_demo.count_byte(b'a b c', 32))\n"
        )
        words = ["sandbox-exec", "-p", f"(version 1)(allow default)(deny file-read* {rules})"]
        env = {"HOME": str(self.folder), "PATH": "/usr/bin:/bin"}
        done = run(
            "env", "-i", *(f"{k}={v}" for k, v in env.items()), *words, user, "-c", code, cwd="/"
        )
        self.assertEqual(done.stdout.strip(), "2")

    def test_editable_install(self):
        project = self.make_project()
        run(self.builder, "-c", MAKE, "build_editable", self.folder / "dist-editable", cwd=project)
        package = project / "src/my_demo"
        self.assertLessEqual(
            {"_rattle.py", "_rattle.pyi", "libmy_demo.dylib"}, {p.name for p in package.iterdir()}
        )
        code = "import my_demo; print(my_demo.count_byte(b'aa', 97))"
        done = run(self.builder, "-c", code, env={"PYTHONPATH": str(project / "src")}, cwd="/")
        self.assertEqual(done.stdout.strip(), "2")

    def test_configuration_errors(self):
        for old, new, text in (
            ('dependencies = ["rattle-native', 'dependencies = ["other', "dependencies"),
            ("module = ", "modul = ", "needs `path` and `module`"),
            ('module = "my_demo._rattle"', 'module = "my-demo"', "is not a module"),
            (
                "[[tool.rattle-native.crates]]",
                "[tool.rattle-native]\nlinux = 1\n[[tool.rattle-native.crates]]",
                "takes a table",
            ),
        ):
            project = self.make_project()
            file = project / "pyproject.toml"
            self.assertIn(old, file.read_text())
            file.write_text(file.read_text().replace(old, new))
            done = run(self.builder, "-c", MAKE, "build_wheel", project, cwd=project, check=False)
            with self.subTest(text):
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(text, done.stdout)

    def test_other_projects_are_left_alone(self):
        folder = Path(tempfile.mkdtemp(dir=self.folder))
        (folder / "plain.py").write_text("")
        (folder / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
            '[project]\nname = "plain"\nversion = "1"\n[tool.setuptools]\npy-modules = ["plain"]\n'
        )
        run(self.builder, "-c", MAKE, "build_wheel", folder, cwd=folder)
        self.assertTrue((folder / "plain-1-py3-none-any.whl").is_file())


if __name__ == "__main__":
    unittest.main()
