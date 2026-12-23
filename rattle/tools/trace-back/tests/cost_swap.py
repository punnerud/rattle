# SPDX-License-Identifier: Apache-2.0
"""What it costs a running program that it can be swapped: the same calls in five programs, in instructions and cycles.

Run `RATTLE_BIN=... python3 tests/cost_swap.py [CALLS]`. A call is one event and one drawing of the order. macOS counts
instructions for each process, so other work on the Mac hardly changes them. Time isn't measured here.
"""
import ctypes
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

import test as loop
from test import MAIN, build
import worker

ROUNDS = 5
# The program with nothing around it. It reads the number of calls, so that starting it can be taken away.
PLAIN = '''fn main() -> u8 {
    let mut text = String::new();
    if std::io::stdin().read_line(&mut text).is_err() {
        return 1;
    }
    let calls = text.trim().parse::<u64>().unwrap_or(0);
    let mut unit = order("Ada Lovelace", true);
    let mut size = 0;
    for n in 0..calls {
        let argument = if n % 2 == 0 { "Ada Lovelace" } else { "Ada Byron" };
        let event = Event { unit: "ada", clock: n, action: "rename", argument };
        let mut outside = Vec::new();
        if act(&mut unit, &event, &mut outside).is_err() {
            return 2;
        }
        ui::restart();
        let mut out = traceable::keep::Out::new();
        view(&unit).write(&mut out);
        size += out.text.len() as u64;
    }
    println!("{}", size);
    let mut end = String::new();
    let _ = std::io::stdin().read_line(&mut end);
    0
}
'''
NAMES = ("Ada Lovelace", "Ada Byron")
libc = ctypes.CDLL(None)


def counted(pid):
    """(instructions, cycles) of a process, from macOS."""
    room = (ctypes.c_uint64 * 64)()
    if libc.proc_pid_rusage(pid, 4, ctypes.byref(room)):
        raise OSError(f"no counts for {pid}")
    return room[31], room[32]


def plain(program, calls):
    out = []
    for n in (0, calls):
        with subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
            p.stdin.write(f"{n}\n")
            p.stdin.flush()
            p.stdout.readline()
            out.append(counted(p.pid))
            p.stdin.close()
    return [("program", [b - a for a, b in zip(*out)])]


def between(pids, calls, one):
    """What each process did during the calls, after some that aren't counted."""
    for n in range(20):
        one(n)
    before = {k: counted(p) for k, p in pids().items()}
    for n in range(calls):
        one(n)
    after = {k: counted(p) for k, p in pids().items()}
    return [(k, [b - a for a, b in zip(before[k], after[k])]) for k in after if k in before]


def piped(folder, calls):
    one = worker.Worker(folder / "program")
    try:
        one.ask("start")

        def call(n):
            one.ask_raw("event", "ada", str(n), "rename", worker.quoted(NAMES[n % 2]))
            one.ask_raw("view", "ada")
        return between(lambda: {"program": one.process.pid}, calls, call)
    finally:
        one.stop()


def hosted(host, calls):
    def pids():
        out, trials = {"host": host.process.pid}, 0
        for line in subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines():
            pid, parent, command = line.split(None, 2)
            if int(parent) == host.process.pid and command.startswith(f"{host.folder}/versions/"):
                out["program" if not trials else f"beside {trials}"] = int(pid)
                trials += 1
        return out

    def call(n):
        assert host.event("ada", "rename", NAMES[n % 2]) == {}
        host.page("/page", {"unit": "ada"})
    got = between(pids, calls, call)
    time.sleep(1)
    return got


def main():
    calls = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    loop.Loop.options = ("--no-trial",)
    loop.Loop.setUpClass()
    host, base = loop.Loop.host, loop.Loop.base
    rows = {}
    try:
        source = base / "plain"
        build.copy_project(loop.Loop.project / "shop/shop.crates", source)
        text = (source / MAIN).read_text()
        (source / MAIN).write_text(text[:text.index("fn main() -> u8 {")].replace("Program, serve", "Program") + PLAIN)
        programs = {}
        for name, is_dev, option in (("the plain program, -O3", False, "--unproved-o3"), ("the plain program, Quick", False, "--quick"),
                                     ("the plain program, --baseline", False, None), ("with the marks", True, None)):
            folder = base / name.replace(" ", "-").replace(",", "")
            folder.mkdir()
            if option:
                bash = "/opt/homebrew/bin/bash" if Path("/opt/homebrew/bin/bash").exists() else "bash"
                status, text = build.run([bash, build.TREE / "tools/rattle-mac/build.sh", source / "program.crates", "-o", folder / "program", "--jobs", "2", option], folder, 3600)
                if status:
                    print(f"{name}: not built\n{text[-1500:]}\n")
                    continue
            else:
                build.Builder(host.folder).compile(source, folder, is_dev=is_dev)
            programs[name] = folder / "program"
        live = host.folder / "versions" / host.tool("status")["version"]

        def measure(name, one):
            for part, counts in one():
                rows.setdefault((name, part), []).append([c / calls for c in counts])
        for _ in range(ROUNDS):
            for name, program in programs.items():
                measure(name, lambda: plain(program, calls))
            measure("as a process of its own, asked through a pipe", lambda: piped(live, calls))
            measure("with the host, its journal and the page", lambda: hosted(host, calls // 4 * 4))
        host.stop()
        host.options = ()
        host.start()
        host.tool("edit", file=MAIN, old_text='"Order")', new_text='"Your order")')
        until = time.monotonic() + 300
        while host.tool("trial", wait=10)["your_edits"] != "in it" and time.monotonic() < until:
            time.sleep(0.2)
        assert host.tool("trial")["your_edits"] == "in it"
        for _ in range(ROUNDS):
            measure("with the trial beside it", lambda: hosted(host, calls))
    finally:
        loop.Loop.tearDownClass()
    print(f"{calls} calls, {ROUNDS} rounds; for one call: thousands of instructions (lowest to highest), and of cycles\n")
    for (name, part), found in rows.items():
        a, b = zip(*found)
        print(f"{name:46} {part:10} {statistics.median(a) / 1000:10.1f} ({min(a) / 1000:.1f} to {max(a) / 1000:.1f})  {statistics.median(b) / 1000:10.1f}")


if __name__ == "__main__":
    main()
