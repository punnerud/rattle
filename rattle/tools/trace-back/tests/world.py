# SPDX-License-Identifier: Apache-2.0
"""The world: its two contracts are proved, a run keeps to them, the prover refuses a way out, and it ticks by itself.

Run `RATTLE_BIN=... python3 tests/world.py`. It works in $TMPDIR.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

import build  # noqa: E402
from worker import Side  # noqa: E402

WALL = """    } else if to > end as i64 {
        end
    } else {"""


class World(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp())
        cls.source = cls.folder / "first"
        build.copy_project(TOOLS / "world/world.crates", cls.source)
        cls.builder = build.Builder(cls.folder)
        cls.version = cls.builder.version(cls.source)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def test_a_run_keeps_to_what_is_proved(self):
        side = Side(self.version).start()
        self.addCleanup(side.stop)
        self.assertEqual(side.facts["proved"], ["flight"])
        side.worker.ask("start")
        names = [c["name"] for c in side.worker.ask("get", "world")["creatures"]]
        self.assertEqual(names, list(range(320)))
        places = set()
        for n in range(1, 401):
            side.worker.ask("event", "world", str(n), "tick", '""')
            world = side.worker.ask("get", "world")
            self.assertEqual([c["name"] for c in world["creatures"]], names)
            self.assertTrue(all(c["x"] <= 30720 and c["y"] <= 10560 for c in world["creatures"]))
            self.assertEqual(world["ticks"], n)
            places.add(world["creatures"][0]["x"])
        self.assertGreater(len(places), 100)
        view = side.worker.ask("view", "world")
        self.assertEqual(view["kind"], "canvas")
        self.assertRegex(view["text"], r"^(B(\d+ )+;|[SGL](-?\d+ )+;|W(-?\d+ ){5}[^;]+;)+$")
        self.assertIn("400;", view["text"])

    def test_the_prover_refuses_a_way_out(self):
        changed = self.folder / "changed"
        shutil.copytree(self.source, changed)
        path = changed / "flight/src/lib.rt"
        text = path.read_text()
        self.assertEqual(text.count(WALL), 1)
        path.write_text(text.replace(WALL, "    } else {"))
        with self.assertRaises(build.Refused) as refused:
            self.builder.version(changed)
        self.assertRegex(str(refused.exception), r"goal returns, line \d+ : ⟦result ≤ end⟧")

    def test_it_ticks_by_itself(self):
        folder = self.folder / "host"
        host = subprocess.Popen([sys.executable, str(TOOLS / "host.py"), str(TOOLS / "world/world.crates"), "--folder", str(folder), "--tick", "20"],
                                stdout=subprocess.PIPE, text=True)
        try:
            self.assertTrue(any(line.startswith("http") for line in host.stdout))
            tool = [sys.executable, str(TOOLS / "tool.py"), "--folder", str(folder), "look"]
            ticks = []
            for _ in range(2):
                ticks.append(json.loads(subprocess.run(tool, capture_output=True, text=True, check=True).stdout)["state"]["ticks"])
                time.sleep(3)
            self.assertGreater(ticks[1], ticks[0])
        finally:
            host.terminate()
            host.wait(30)
            host.stdout.close()


if __name__ == "__main__":
    unittest.main()
