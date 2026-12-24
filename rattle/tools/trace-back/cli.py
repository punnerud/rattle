# SPDX-License-Identifier: Apache-2.0
"""The installed commands: `rattle-live` is host.py with --watch, and `rattle-trace` is tool.py with text for people."""
import json
import os
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
LIVE = """usage: rattle-live new NAME        write a small program in a new folder
       rattle-live [APP.crates]    run it, and swap in each change that you save
       rattle-live --help          the other options, such as --json, --no-watch and --folder

Experimental, for development on this Mac only. Open the address that it prints. Ctrl-C stops it, and the next
start goes on with the same state. Saving a file runs its code, so run only code that you trust."""
TRACE = """usage: rattle-trace                       the line that made the element that you marked on the page
       rattle-trace app::view             a function's line
       rattle-trace 0x1a2b                the line of an address in the running program
       rattle-trace COMMAND [NAME=VALUE]  a command for an editor or an agent. `rattle-trace help` lists them
       rattle-trace mcp                   the same commands as an MCP server on stdio

Experimental. Run it in the program's folder while rattle-live runs it, or give --folder FOLDER first.
The first three give JSON with --json. The others always do."""


if os.environ.get("TRACE_BACK_TREE"):  # it was started by the Python package
    LIVE, TRACE = (t.replace("rattle-live", "python -m rattle_native live").replace("rattle-trace", "python -m rattle_native trace")
                   for t in (LIVE, TRACE))
NAME = "python -m rattle_native live" if os.environ.get("TRACE_BACK_TREE") else "rattle-live"


def new(name):
    to = Path(name)
    try:
        shutil.copytree(HERE / "template", to)
        shutil.copytree(HERE / "traceable/src", to / "traceable/src")
        for path in to.rglob("*"):  # an installed file may be read-only
            path.chmod(0o755 if path.is_dir() else 0o644)
    except OSError as why:
        sys.exit(f"error: {to}: {why.strerror or why}")
    print(f"{to}: a counter that you can change while it runs\ntry: cd {to} && {NAME}\n"
          "then open the address, and change STEP in app/src/main.rs")


def live(words):
    if words[:1] == ["new"]:
        if len(words) != 2 or words[1].startswith("-"):
            sys.exit(LIVE.splitlines()[0])
        return new(words[1])
    if words == ["-h"]:
        return print(LIVE)
    if words == ["--help"]:
        print(LIVE + "\n")
    import host
    host.main(["--watch", *words], "rattle-live")


def text_of(out):
    if "error" in out:
        return f"error: {out['error']}" + (f"\nnext: {out['next']}" if out.get("next") else "")
    if out.get("refused"):
        return f"error: {out['refused']}\nnext: {out['next']}"
    lines = [f"{out['element']['kind']} {out['element']['id']}: {out['element']['text']}"] if out["element"] else []
    for frame in out["chain"]:
        found, line = frame["definition"], frame["line"]
        if not found:
            lines.append(f"  {frame['function']}: no single definition was found")
            continue
        if line is None:
            line = "-".join(map(str, dict.fromkeys(frame.get("line_between") or [found["first_line"], found["last_line"]])))
        lines.append(f"  {found['path']}:{line}  {frame['function']}  ({frame['line_from']})")
    return "\n".join([*lines, *(f"note: {n}" for n in out["not_certain"] if "isn't what is running" in n)])


def trace(words):
    if words in (["-h"], ["--help"]):
        return print(TRACE)
    is_json, folder = "--json" in words, []
    words = [w for w in words if w != "--json"]
    if words[:1] == ["--folder"]:
        folder, words = words[:2], words[2:]
    elif words[:1] and words[0].startswith("--folder="):
        folder, words = words[:1], words[1:]
    is_place = len(words) < 2 and (not words or re.match(r"\d", words[0]) or "::" in words[0])
    if is_place:
        words = ["trace", *(("address=" if w[0].isdigit() else "function=") + w for w in words)]
    import tool
    show = {} if is_json or not is_place else {"show": lambda command, out: text_of(out)}
    return tool.main([*folder, *words], "rattle-trace", **show)


if __name__ == "__main__":
    if sys.argv[1:2] not in (["live"], ["trace"]):
        sys.exit("usage: cli.py live|trace ...")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"  # nothing is written where this is installed
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    os.environ.setdefault("RATTLE_PROVE_CACHE", str(cache / "rattle-prove"))  # where rattle-prove has it
    sys.exit({"live": live, "trace": trace}[sys.argv[1]](sys.argv[2:]))
