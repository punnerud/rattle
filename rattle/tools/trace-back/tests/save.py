# SPDX-License-Identifier: Apache-2.0
"""A save that is being built while an agent's version is kept: the old copy of the project must not take over.

    python3 tests/save.py

The builder and the running program are stand-ins, so nothing is compiled. The files, the merge and the order are the real ones.
"""
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build
import host

FIRST = "title Counter\n\n\nSTEP 100\n"
AGENTS = FIRST.replace("Counter", "Clicks")
SAVED = FIRST.replace("100", "1000")
BOTH = AGENTS.replace("100", "1000")


def main():
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        project, folder = work / "app/src/main.rs", work / "host"
        project.parent.mkdir(parents=True)
        for version, text in (("first", FIRST), ("agents", AGENTS)):
            at = folder / "versions" / version / "source/app/src/main.rs"
            at.parent.mkdir(parents=True)
            at.write_text(text)
            (folder / "versions" / version / "version.json").write_text("{}")
        (work / "app.crates").write_text("app app/src/main.rs\n")
        (folder / "project").write_text(str(work / "app.crates"))
        project.write_text(SAVED)

        swapped, history = [], [{"what": "swap", "version": "agents", "before": "first"}]
        live = SimpleNamespace(control=threading.RLock(), pair=object(), active=SimpleNamespace(version="agents"), keep=lambda facts: 1)

        def swap(version, facts):
            swapped.append((version / "source/app/src/main.rs").read_text())
            history.append({"what": "swap", "version": version.name, "before": live.active.version})
            live.active.version = version.name
            return {"n": 1, "pair": None}
        live.swap = swap
        side = host.Host.__new__(host.Host)
        side.__dict__.update(folder=folder, live=live, saved=None, is_watching=True, trial=None, author=set(), request=None,
                             pending=lambda: False, check=lambda v: v, follow=lambda *a, **k: None, past=lambda: history,
                             write=lambda what, facts=None, /, **more: None)

        class Builder:
            def __init__(self, folder):
                pass

            def key(self, source):
                self.text = next(source.rglob("main.rs")).read_text()
                return f"v{len(self.text)}"

            def version(self, source):
                at = folder / "versions" / self.key(source)
                (at / "source/app/src").mkdir(parents=True, exist_ok=True)
                (at / "source/app/src/main.rs").write_text(self.text)
                (at / "version.json").write_text("{}")
                if live.pair:  # the user keeps the agent's version while the save is being built
                    live.pair = None
                    side.act({"action": "keep"})
                return at
        real, build.Builder = build.Builder, Builder
        try:
            for _ in range(3):
                state = project.read_text()
                try:
                    side.take_saved(lambda *a, **k: None, lambda: project.read_text() == state, False)
                    break
                except build.Unwanted:
                    pass
        finally:
            build.Builder = real
        assert project.read_text() == BOTH, project.read_text()
        assert swapped == [BOTH], swapped
    print("the agent's change and the user's are both in the file and in the program")


main()
