# SPDX-License-Identifier: Apache-2.0
"""rattle-live and rattle-trace as someone has them who installed Rattle MPE and has no checkout.

    python3 tests/installed.py --formula rattle-macos.rb --folder FOLDER [--downloads FOLDER]

It runs the formula's own `install` method with a small stand-in for Homebrew, into FOLDER/prefix, so the user's Homebrew isn't
touched. The compiler and library are the ones that the formula names, and their sums are checked. The source is the commit
that the formula names, with this checkout's tools on top. Then it builds the wheel, installs it in a venv, and does the same
with both: make a program, run it, change it, break it, trace it and stop it. FOLDER has to be new, and its path short.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import urllib.error
import urllib.request

RATTLE = Path(__file__).resolve().parents[3]
REPO = RATTLE.parent
HOMEBREW = Path("/opt/homebrew/opt")  # only Bash and Python come from here

STAND_IN = r'''
require "fileutils"
require "pathname"
class Pathname
  def install(*items)
    mkpath
    items.flatten.each do |item|
      (item.is_a?(Hash) ? item : { item => File.basename(item.to_s) }).each { |from, to| FileUtils.cp_r(from.to_s, (self/to).to_s) }
    end
  end
  alias plain_write write
  def write(text)
    dirname.mkpath
    plain_write(text)
  end
end
class Resource
  attr_reader :address, :sum
  def url(address, **) = @address = address
  def sha256(sum) = @sum = sum
end
class Formula
  RESOURCES = {}
  class << self
    def resource(name, &block) = (RESOURCES[name] = Resource.new).instance_eval(&block)
    def test = nil
    def method_missing(*, **) = nil
    def respond_to_missing?(*) = true
  end
  Staged = Struct.new(:folder) do
    def stage(&block) = Dir.chdir(folder, &block)
  end
  def prefix = Pathname(ENV.fetch("PREFIX"))
  def bin = prefix/"bin"
  def share = prefix/"share"
  def libexec = prefix/"libexec"
  alias opt_bin bin
  alias opt_share share
  alias opt_libexec libexec
  def formula_opt_bin(name) = Pathname(ENV.fetch("HOMEBREW_OPT"))/name/"bin"
  def resource(name) = Staged.new("#{ENV.fetch("STAGED")}/#{name}")
end
load ARGV[0]
if ARGV[1] == "resources"
  Formula::RESOURCES.each { |name, r| puts [name, r.address, r.sum].join(" ") }
else
  RattleMacos.new.install
  (Pathname(ENV.fetch("PREFIX"))/"bin").children.each { |path| path.chmod(0o555) }
end
'''


def run(*words, cwd=None, env=None, status=0):
    done = subprocess.run([str(w) for w in words], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=1800)
    assert done.returncode == status, f"{words} gave {done.returncode}:\n{done.stdout}"
    return done.stdout


def install(formula, folder, downloads):
    """What `brew install` does with the formula, in FOLDER/prefix."""
    script, prefix, staged, tree = folder / "stand-in.rb", folder / "prefix", folder / "staged", folder / "source"
    script.write_text(STAND_IN)
    env = {**os.environ, "PREFIX": str(prefix), "STAGED": str(staged), "HOMEBREW_OPT": str(HOMEBREW)}
    for row in run("ruby", script, formula, "resources", env=env).splitlines():
        name, address, sum = row.split()
        kept, to = downloads / sum, staged / name
        if not kept.exists():
            print(f"downloading {address}", flush=True)
            urllib.request.urlretrieve(address, downloads / "part")
            (downloads / "part").rename(kept)
        with open(kept, "rb") as f:
            assert hashlib.sha256(f.read()).hexdigest() == sum, f"{address}: another sum"
        to.mkdir(parents=True)
        if address.endswith(".tar.gz"):  # Homebrew goes into the one folder that an archive has
            run("tar", "-xzf", kept, "-C", to)
            inside = list(to.iterdir())
            if len(inside) == 1 and inside[0].is_dir():
                for path in list(inside[0].iterdir()):
                    path.rename(to / path.name)
                inside[0].rmdir()
        else:
            shutil.copy(kept, to / address.rsplit("/", 1)[1])
            (to / address.rsplit("/", 1)[1]).chmod(0o755)
    commit = re.search(r"archive/([0-9a-f]{40})\.tar\.gz", formula.read_text())[1]
    tree.mkdir()
    subprocess.run(f"git -C '{REPO}' archive {commit} x86-model antt/lib antt/port antt/third_party rattle/library rattle/logic rattle/bazel "
                   f"rattle/antt rattle/third_party rattle/compiler/backend/runtime/darwin rattle/tools | tar -x -C '{tree}'", shell=True, check=True)
    for name in ("trace-back", "arm64-port/graph"):
        shutil.rmtree(tree / "rattle/tools" / name, ignore_errors=True)
        shutil.copytree(RATTLE / "tools" / name, tree / "rattle/tools" / name, ignore=shutil.ignore_patterns("__pycache__"))
    run("ruby", script, formula, cwd=tree, env=env)
    (prefix / "bin/bash").symlink_to(HOMEBREW / "bash/bin/bash")  # Homebrew's bin has it too
    shutil.rmtree(tree)
    shutil.rmtree(staged)
    return prefix


def wheel(folder):
    """A venv with the package, made from a copy of its folder and what setup.py takes from the repository."""
    copy, python = folder / "copy", folder / "venv/bin/python"
    ignored = shutil.ignore_patterns("_sources", "__pycache__", "build", "dist", "*.egg-info", "shop", "world", "tests")
    for name in ("python", "rattle-mac", "trace-back", "arm64-port/graph", "cargo/rattle-build"):
        shutil.copytree(RATTLE / "tools" / name, copy / "tools" / name, ignore=ignored)
    for name in ("LICENSE", "NOTICE"):
        shutil.copy(RATTLE / name, copy / name)
    run(sys.executable, "-m", "venv", folder / "venv")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    run(python, "-m", "pip", "install", "-q", copy / "tools/python", env=clean)
    shutil.rmtree(copy)
    return python


def everything(folder):
    return {str(p): (p.lstat().st_size, p.lstat().st_mtime_ns) for p in folder.rglob("*")}


class Program:
    """A program that runs, with its page and the events that it prints."""

    def __init__(self, command, where, env):
        self.events, self.lines = queue.Queue(), []
        self.process = subprocess.Popen([*map(str, command), "--json"], cwd=where, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=self.read, daemon=True).start()
        ready = self.wait("ready")
        self.address, _, self.token = ready["address"].partition("/?")
        self.folder = Path(ready["folder"])

    def read(self):
        for line in self.process.stdout:
            self.lines.append(line)
            self.events.put(json.loads(line) if line.startswith("{") else {"event": "text", "text": line})
        self.events.put({"event": "end"})

    def wait(self, *wanted):
        while True:
            try:
                event = self.events.get(timeout=1200 if wanted == ("ready",) else 300)
            except queue.Empty:
                raise AssertionError(f"wanted {wanted}, and nothing more came after {self.lines}")
            if event["event"] in wanted:
                return event
            assert event["event"] in ("building", "note"), f"wanted {wanted}, and got {self.lines}"

    def page(self, path, body, **headers):
        request = urllib.request.Request(self.address + path, json.dumps(body).encode(), {"X-Token": self.token, **headers})
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return json.loads(answer.read())
        except urllib.error.HTTPError as error:
            with error:
                return {"status": error.code, **json.loads(error.read())}

    def add(self):
        self.page("/event", {"unit": "first", "action": "add"})

    def count(self):
        return self.page("/page", {"unit": "first"})["view"]["children"][1]["text"]

    def stop(self):
        self.process.send_signal(signal.SIGINT)
        assert self.process.wait(60) == 0, self.lines


def user(name, live, trace, folder, env):
    """All that the docs tell a user to do."""
    print(f"{name}: a new program", flush=True)
    made = run(*live, "new", name, cwd=folder, env=env)
    assert "STEP" in made, made
    assert "File exists" in run(*live, "new", name, cwd=folder, env=env, status=1)
    where = folder / name
    main, first = where / "app/src/main.rs", (where / "app/src/main.rs").read_text()

    def save(text):
        main.write_text(text)

    def traced(*words):
        return json.loads(run(*trace, "--json", *words, cwd=where, env=env))

    program = Program(live, where, env)
    try:
        assert program.address.startswith("http://127.0.0.1:"), program.address
        assert Path(env["HOME"]) / "Library/Caches/rattle-mac/live" in program.folder.parents, program.folder
        for _ in range(3):
            program.add()
        assert program.count() == "3"

        print(f"{name}: a change, with the count kept", flush=True)
        save(first.replace("STEP: u64 = 1", "STEP: u64 = 10"))
        changed = program.wait("swapped")
        assert program.count() == "3"
        program.add()
        assert program.count() == "13"

        print(f"{name}: a change that doesn't compile", flush=True)
        save(main.read_text().replace("STEP: u64 = 10", "STEP: u64 = ten"))
        refused = program.wait("refused")
        assert "ten" in refused["error"] and refused["running"] == changed["version"], refused
        assert "isn't running" in program.page("/page", {"unit": "first"})["trouble"]
        assert json.loads(run(*trace, "status", cwd=where, env=env))["last_save"]["is_running"] is False
        program.add()
        assert program.count() == "23"

        print(f"{name}: a mark, a function and an address, to their lines", flush=True)
        broken = traced("app::view")  # the project doesn't compile, so it's the running version's own source
        assert broken["source"] == "the source recorded with the running version", broken
        save(main.read_text().replace("STEP: u64 = ten", "STEP: u64 = 100"))
        program.wait("swapped")
        assert program.page("/page", {"unit": "first"})["trouble"] is None
        assert "nothing is marked" in run(*trace, cwd=where, env=env, status=1)
        program.page("/mark", {"unit": "first", "path": [1]})
        lines = main.read_text().splitlines()
        mark = traced()
        found = mark["chain"][0]
        assert found["definition"]["path"] == str(main.resolve()), found
        assert 'ui::text("count"' in lines[found["line"] - 1], found
        assert f"{main.resolve()}:{found['line']}  app::view" in run(*trace, cwd=where, env=env)
        act = traced("app::act")["chain"][0]
        assert lines[act["line"] - 1].startswith("fn act("), act
        code = found["code"]
        inside = traced(hex(code["function_start"] + 64))["chain"][0]
        first_line, last_line = inside["line_between"]
        view = traced("app::view")["chain"][0]["line"]
        assert inside["function"] == "app::view" and view <= first_line <= last_line, inside
        assert "isn't in the program's own code" in run(*trace, "0x40", cwd=where, env=env, status=1)
        assert "did you mean app::act" in run(*trace, "app::nothing::act", cwd=where, env=env, status=1)

        print(f"{name}: a field more in the state, with its pair", flush=True)
        change = where / "app/src/change.rs"
        plain = change.read_text()
        example = "\n".join(line[8:] for line in plain.splitlines() if line.startswith("//!     "))  # as its comment says
        rest = plain.split("use crate::Counter;")[1]
        for name_, end_ in (("pub type Old = Counter;", ""), ("pub fn forward", "}\n"), ("pub fn inverse", "}\n")):
            at = rest.index(name_)
            rest = rest[:at] + rest[rest.index(end_, at) + len(end_) if end_ else at + len(name_):]
        change.write_text(f"use crate::Counter;\n{example}\n{rest}")
        save(main.read_text().replace("    count: u64,\n", "    count: u64,\n    clicks: u64,\n").replace("count: 0 }", "count: 0, clicks: 0 }"))
        came = program.wait("swapped", "refused")
        if came["event"] == "refused":  # if it looked between the two files
            came = program.wait("swapped", "refused")
        assert came["event"] == "swapped", came
        assert program.count() == "23"

        print(f"{name}: requests from elsewhere", flush=True)
        for headers in ({"X-Token": "wrong"}, {"Origin": "http://example.com"}, {"Host": "example.com"}):
            assert program.page("/page", {}, **headers).get("status") == 403, headers

        print(f"{name}: an agent's change, which waits for the user, and a save meanwhile", flush=True)

        def tool(*words):
            return json.loads(run(*trace, *words, cwd=where, env=env))
        tool("edit", "file=app/src/main.rs", 'old_text="Counter")', 'new_text="Clicks")')
        tool("build")
        asked = tool("swap", "wait=0")
        save(main.read_text().replace("STEP: u64 = 100", "STEP: u64 = 1000"))
        program.wait("waiting")
        assert program.page("/decide", {"id": asked["id"], "yes": True}).get("error") is None
        program.page("/finish", {"action": "keep"})
        program.wait("swapped")
        view = program.page("/page", {"unit": "first"})["view"]["children"]
        assert [e["text"] for e in view] == ["Clicks", "23", "Add 1000"], view  # the agent's change and the user's
    finally:
        program.stop()
    print(f"{name}: it goes on after a stop", flush=True)
    program = Program(live, where, env)
    assert program.count() == "23", program.count()
    program.stop()
    assert not subprocess.run(["pgrep", "-f", str(program.folder)], stdout=subprocess.PIPE).stdout
    run(*live, "--forget", cwd=where, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--formula", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--downloads", type=Path)
    options = parser.parse_args()
    folder = options.folder.resolve()
    folder.mkdir(parents=True)
    downloads = options.downloads or folder / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    prefix, python = install(options.formula.resolve(), folder, downloads), wheel(folder)
    for path in [*(prefix / "bin").glob("rattle-*"), *(prefix / "libexec/rattle/tools/trace-back").rglob("*.*")]:
        assert str(REPO) not in path.read_text(), f"{path} leads into the checkout"
    before = everything(prefix), everything(folder / "venv")
    (folder / "home").mkdir()
    (folder / "tmp").mkdir()
    env = {"HOME": str(folder / "home"), "TMPDIR": str(folder / "tmp"), "PATH": f"{prefix}/bin:/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"}
    user("brewed", [prefix / "bin/rattle-live"], [prefix / "bin/rattle-trace"], folder, env)
    module = [python, "-m", "rattle_native"]
    user("python", [*module, "live"], [*module, "trace"], folder, env)
    assert (everything(prefix), everything(folder / "venv")) == before, "something was written where it's installed"
    print("all is as it should be")


if __name__ == "__main__":
    main()
