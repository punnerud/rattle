# SPDX-License-Identifier: Apache-2.0
"""How long requests wait at a live swap, and how long the program is down at a stop, dump, start and load.

Run `RATTLE_BIN=... python3 tests/measure.py [UNITS]...`. A client clicks all the while. The shape changes in each swap
(`name` to `first` and `last`), so every unit goes through the pair. It uses live.py with no page and no approval.
"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import build  # noqa: E402
from live import Live  # noqa: E402
from test import MAIN, NAMES  # noqa: E402

UNIT = ('{"name":{"private":"First Last%s"},"lines":[{"item":"Coffee","price":4500,"count":2},'
        '{"item":"Bun","price":3200,"count":1},{"item":"Tea","price":3800,"count":0}],"is_member":true,"paid_at":[]}')


def client(live, stop, waits, failed):
    keys = list(live.units)
    i = 0
    while not stop.is_set():
        began = time.perf_counter()
        try:
            live.event(keys[i * 7919 % len(keys)], f"add-{i % 3}", "")
        except Exception as why:
            failed.append(str(why))
        waits.append(time.perf_counter() - began)
        i += 1
        time.sleep(0.001)


def main():
    sizes = [int(a) for a in sys.argv[1:]] or [10, 20000]
    with tempfile.TemporaryDirectory(prefix="tb") as base:
        base = Path(base)
        cache = os.environ.get("TRACE_BACK_CACHE")
        builder = build.Builder(cache or base)
        old, new = base / "old", base / "new"
        for to in (old, new):
            build.copy_project(HERE.parent / "shop/shop.crates", to)
        text = (new / MAIN).read_text()
        for a, b in NAMES:
            assert text.count(a) == 1
            text = text.replace(a, b)
        (new / MAIN).write_text(text)
        (new / "shop/src/change.rs").write_text((HERE / "names/change.rs").read_text())
        old, new = builder.version(old), builder.version(new)
        print("units   dump KiB   way                        whole s   longest wait ms   median ms   clicks")
        for size in sizes:
            state = "[" + ",".join(f'["{k}",{UNIT % k}]' for k in sorted(map(str, range(size)))) + "]"
            for way in ("no swap", "live swap", "live undo", "stop, dump, start, load"):
                run = base / f"run-{size}-{way[:9].replace(' ', '')}"
                run.mkdir()
                live = Live(run, lambda: (old, state))
                if way == "live undo":
                    live.swap(new)
                stop, waits, failed = threading.Event(), [], []
                thread = threading.Thread(target=client, args=(live, stop, waits, failed))
                thread.start()
                time.sleep(0.5)
                waits.clear()
                began = time.perf_counter()
                extra = ""
                if way == "no swap":
                    time.sleep(1)
                elif way == "live swap":
                    live.swap(new)
                elif way == "live undo":
                    live.undo()
                else:
                    extra = f"   down {live.restart(new)['down_s'] * 1000:.0f} ms"
                whole = time.perf_counter() - began
                stop.set()
                thread.join()
                assert not failed, failed[:3]
                waits.sort()
                print(f"{size:<7} {len(state) // 1024:<10} {way:<26} {whole:<9.2f} {waits[-1] * 1000:<17.1f} "
                      f"{waits[len(waits) // 2] * 1000:<11.2f} {len(waits)}{extra}", flush=True)
                for side in {id(s): s for s in (live.active, *((live.pair.old, live.pair.new) if live.pair else ()))}.values():
                    side.stop()


if __name__ == "__main__":
    main()
