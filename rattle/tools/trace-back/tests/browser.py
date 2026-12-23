# SPDX-License-Identifier: Apache-2.0
"""The user's side in a real browser: headless Chrome, with mouse and key events at places on the screen.

Run `RATTLE_BIN=... python3 tests/browser.py`. With `TRACE_BACK_SHOTS=FOLDER` it leaves a picture of each step there.
"""
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

import test as loop

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class Browser:
    """Chrome through its debugging pipe, so that no port is opened."""

    def __init__(self, folder):
        (there, self.out), (self.into, back) = os.pipe(), os.pipe()
        self.process = subprocess.Popen(
            ["/bin/sh", "-c", f'exec "$0" "$@" 3<&{there} 4>&{back}', CHROME, "--headless=new", "--remote-debugging-pipe",
             f"--user-data-dir={folder}", "--no-first-run", "--disable-background-networking", "--window-size=1000,900", "about:blank"],
            pass_fds=[there, back], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(there)
        os.close(back)
        self.rest, self.number, self.session, self.said = b"", 0, None, []
        page = next(t for t in self.ask("Target.getTargets")["targetInfos"] if t["type"] == "page")
        self.session = self.ask("Target.attachToTarget", targetId=page["targetId"], flatten=True)["sessionId"]
        for domain in ("Page", "Runtime", "Log"):
            self.ask(domain + ".enable")

    def ask(self, method, **params):
        self.number += 1
        os.write(self.out, json.dumps({"id": self.number, "method": method, "params": params,
                                       **({"sessionId": self.session} if self.session else {})}).encode() + b"\0")
        while True:
            while b"\0" not in self.rest:
                part = os.read(self.into, 1 << 20)
                if not part:
                    raise RuntimeError("Chrome ended")
                self.rest += part
            line, self.rest = self.rest.split(b"\0", 1)
            got = json.loads(line)
            if got.get("id") == self.number:
                if "error" in got:
                    raise RuntimeError(f"{method}: {got['error']}")
                return got["result"]
            if got.get("method") in ("Runtime.exceptionThrown", "Log.entryAdded"):
                self.said.append(got["params"])

    def value(self, expression):
        got = self.ask("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in got:
            raise RuntimeError(got["exceptionDetails"])
        return got["result"].get("value")

    def wait(self, expression, seconds=15):
        until = time.monotonic() + seconds
        while not self.value(f"!!({expression})"):
            if time.monotonic() > until:
                raise AssertionError(f"not in {seconds} s: {expression}\n" + self.value("document.body.innerText"))
            time.sleep(0.05)

    def place(self, find):
        """The middle of an element, if a click there reaches it."""
        self.wait(f"({find}) && !({find}).matches(':disabled')")  # a question takes no click at first
        x, y, is_seen = self.value(f"""(() => {{ const e = {find}; e.scrollIntoView({{block: "nearest"}}); const r = e.getBoundingClientRect(),
            x = r.left + r.width / 2, y = r.top + r.height / 2, at = document.elementFromPoint(x, y);
            return [x, y, e === at || e.contains(at)]; }})()""")
        assert is_seen, f"something covers {find}"
        return x, y

    def point(self, find):
        x, y = self.place(find)
        self.ask("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        return x, y

    def click(self, find, times=1):
        x, y = self.point(find)
        for kind in ("mousePressed", "mouseReleased"):
            self.ask("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=times)

    def type(self, text, key=None):
        self.ask("Input.insertText", text=text)
        if key:
            for kind in ("keyDown", "keyUp"):
                self.ask("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode={"Enter": 13, "Escape": 27}[key],
                         **({"text": "\r"} if key == "Enter" and kind == "keyDown" else {}))

    def press(self, key):
        self.type("", key)

    def shot(self, name):
        folder = os.environ.get("TRACE_BACK_SHOTS")
        if folder:
            Path(folder, name + ".png").write_bytes(base64.b64decode(self.ask("Page.captureScreenshot")["data"]))

    def stop(self):
        try:
            self.ask("Browser.close")
        except (RuntimeError, OSError):
            pass
        self.process.wait(20)
        os.close(self.out)
        os.close(self.into)


def button(text):
    return f"[...document.querySelectorAll('button')].find(b => b.textContent === {json.dumps(text)})"


def live(name):
    return f"document.querySelector('#view [data-id=\"{name}\"]')"


def shadow(name):
    return f"document.querySelector('#shadow [data-id=\"{name}\"]')"


class User(unittest.TestCase):
    options = ()
    setUpClass = classmethod(lambda cls: loop.Loop.setUpClass.__func__(cls))
    tearDownClass = classmethod(lambda cls: loop.Loop.tearDownClass.__func__(cls))

    def test_whole_loop(self):
        profile = tempfile.TemporaryDirectory(prefix="tb", ignore_cleanup_errors=True)
        self.addCleanup(profile.cleanup)
        b = Browser(profile.name)
        self.addCleanup(b.stop)
        b.ask("Page.navigate", url=f"{self.host.address}/?{self.host.token}")
        text = lambda find: b.value(f"{find}.textContent")
        b.wait(live("total-amount"))
        self.assertEqual(text(live("total-amount")), "109.80")
        b.shot("1-start")
        # The program itself: a click, and a new name.
        b.click(live("line-1-add"))
        b.wait(f"{live('line-1-item')}.textContent === '2 x Bun'")
        b.click(live("name"), times=3)
        b.type("Ada Byron", "Enter")
        b.wait(f"{live('name')}.value === 'Ada Byron'")
        time.sleep(1)  # over the page's own refresh
        self.assertEqual(b.value(f"{live('name')}.value"), "Ada Byron")
        # Mark. While marking, a button is only marked, and Escape ends it.
        b.click(button("Mark"))
        b.click(live("line-1-add"))
        b.wait("document.querySelector('#say').textContent.includes('Marked')")
        time.sleep(0.8)
        self.assertEqual(text(live("line-1-item")), "2 x Bun")
        b.click(button("Mark"))
        b.press("Escape")
        b.wait("document.querySelector('#mark').getAttribute('aria-pressed') === 'false'")
        b.click(button("Mark"))
        b.point(live("total-amount"))
        b.shot("2-marking")
        b.click(live("total-amount"))
        b.wait(f"{live('total-amount')}.classList.contains('marked')")
        b.shot("3-marked")
        self.assertEqual(self.host.tool("trace")["chain"][0]["function"], "shop::amount_row")
        # The picture is what the page shows, with the name hidden.
        got = self.host.tool("look", unit="ada", picture=True)
        self.assertNotIn("error", got)
        png = base64.b64decode(got["png"]) if "png" in got else Path(got["picture"]).read_bytes()
        self.assertTrue(png.startswith(b"\x89PNG"))
        if os.environ.get("TRACE_BACK_SHOTS"):
            Path(os.environ["TRACE_BACK_SHOTS"], "4-look.png").write_bytes(png)
        self.assertNotIn("Byron", json.dumps(got))
        # The tool changes the discount, and the page shows both.
        self.host.edits(loop.LIBRARY, ("price / 10", "price / 5"))
        self.host.tool("build")
        self.host.tool("compare")
        b.wait(shadow("total-amount"))
        b.click(live("line-1-add"))
        b.wait(f"{shadow('line-1-item')}.textContent === '3 x Bun'")
        self.assertEqual((text(live("total-amount")), text(shadow("total-amount"))), ("167.40", "148.80"))
        changed = b.value("[...document.querySelectorAll('#shadow .changed')].map(e => e.dataset.id)")
        self.assertEqual(changed, ["discount-amount", "total-amount"])
        b.shot("5-beside")
        # No, and then yes.
        self.host.tool("swap", wait=0, note="Members get 20 %")
        b.click(button("No"))
        b.wait(f"!({button('Activate')})")
        self.assertEqual(text(live("total-amount")), "167.40")
        self.host.tool("swap", wait=0, note="Members get 20 %")
        b.wait(button("Activate"))
        for find in (live("total-amount"), shadow("total-amount")):  # the question doesn't cover what it's about
            b.place(find)
        self.assertEqual(b.value("document.scrollingElement.scrollTop"), 0)
        b.click("document.querySelector('#question summary')")
        b.wait("document.querySelector('#question pre').textContent.includes('price / 5')")
        b.click("document.querySelector('#question summary')")
        b.shot("6-question")
        b.click(button("Activate"))
        b.wait(f"{live('total-amount')}.textContent === '148.80'")
        time.sleep(0.8)
        b.shot("7-activated")
        b.click(live("line-1-add"))
        b.wait(f"{live('line-1-item')}.textContent === '4 x Bun'")
        # Undo from the page itself, with the last click kept.
        b.click(button("Undo"))
        b.wait(f"{live('total-amount')}.textContent === '196.20'")
        self.assertEqual(text(live("line-1-item")), "4 x Bun")
        b.shot("8-undone")
        # Pay, and see that it's done.
        b.click(live("pay"))
        b.wait(live("paid"))
        b.click(live("line-1-add"))
        b.wait("document.querySelector('#say').textContent.includes(\"can't change\")")
        b.shot("9-paid")
        # The host is started again, and the page says what to do.
        self.host.stop()
        b.wait("document.body.innerText.includes('No connection')")
        b.shot("10-gone")
        self.host.start()
        b.ask("Page.navigate", url=f"{self.host.address}/?{self.host.token}")
        b.wait(live("paid"))
        self.assertEqual([s for s in b.said if "exceptionDetails" in s], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
