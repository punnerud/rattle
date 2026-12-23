#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""run.py: calls libSystem's functions on this Mac as `src/` describes them, and as wrong descriptions do.

    ANTT=... run.py [MODULE...]

The numbers come from `src/` by `antt nf`. What could end or stop the process is done in one of its own. A wrong
description changes a module's text in a copy, and then the same trial has to fail."""
import ctypes, mmap, os, re, shutil, signal, subprocess, sys, tempfile, threading, time
here = os.path.dirname(os.path.dirname(os.path.realpath(__file__))); rattle = os.path.realpath(f"{here}/../..")
FULL = 2**64 - 1

class Source:
    """A copy of `src/`, with a change, that can be asked what an expression computes to."""
    def __init__(self, at, module="", old="", new=""):
        self.at = f"{at}/logic/darwin"
        shutil.copytree(f"{here}/src", f"{self.at}/src"); shutil.copy(f"{here}/antt-project.json", self.at)
        os.symlink(f"{rattle}/logic/semantics", f"{at}/logic/semantics"); os.symlink(f"{rattle}/antt", f"{at}/antt")
        if module:
            file = f"{self.at}/src/{module}.antt"; text = open(file).read(); assert text.count(old) == 1, (module, old)
            open(file, "w").write(text.replace(old, new))
        with open(f"{self.at}/src/Lib.antt", "a") as lib: lib.write("pub mod Trial\n")

    def ask(self, *asked):
        """Each `asked` is a type and an expression with the modules' names in it: numbers, or whether it's true."""
        used = sorted({m for _, text in asked for m in re.findall(r"\b([A-Z]\w+)\.", text)})
        with open(f"{self.at}/src/Trial.antt", "w") as file:
            file.write("from Prim.Native.Nat use ℕ\n" + "".join(f"use RattleDarwin.{m}\n" for m in used) + "from std.Bool use Bool\nfrom std.List use List\n")
            for i, (type, text) in enumerate(asked): file.write(f"\npub trial_{i} : {type}\ntrial_{i} = {text}\n")
        out = []
        for i, (type, _) in enumerate(asked):
            r = subprocess.run([os.environ["ANTT"], "nf", f"{self.at}/src/Trial.antt", f"trial_{i}"], capture_output=True, text=True)
            if r.returncode: sys.exit(r.stdout + r.stderr)
            said = r.stdout.strip(); assert type != "Bool" or said in ("std.Bool.true", "std.Bool.false"), said
            out.append(said == "std.Bool.true" if type == "Bool" else [int(n) for n in re.findall(r"\b\d+\b", said)])
        return [o[0] if t == "ℕ" else o for o, (t, _) in zip(out, asked)]

N, B = "ℕ", "Bool"
c = ctypes.CDLL(None, use_errno=True)
for name, result, *arguments in [("mmap", "Q", *"QQIIIQ"), ("munmap", "I", *"QQ"), ("read", "Q", *"IQQ"), ("write", "Q", *"IQQ"), ("sigaction", "I", *"IQQ"),
                                 ("os_sync_wait_on_address", "I", *"QQQI"), ("os_sync_wake_by_address_any", "I", *"QQI"), ("os_sync_wake_by_address_all", "I", *"QQI"),
                                 ("mprotect", "I", *"QQI"), ("_exit", "I", "I"), ("sched_yield", "I")]:
    kinds = {"Q": ctypes.c_uint64, "I": ctypes.c_uint32}; f = getattr(c, name); f.restype = kinds[result]; f.argtypes = [kinds[a] for a in arguments]

def in_child(run):
    """The status of a process that does this: 1 if `run` gives true and 0 if not, or minus the signal that ended it."""
    child = os.fork()
    if child == 0:
        try: code = int(bool(run()))
        except BaseException: code = 99
        os._exit(code)
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])

def exits(it):
    code, = it.ask((N, "Exit.code_of 943")); return in_child(lambda: c._exit(943)) == code

def maps(it):
    protection, flags, page, failed = it.ask((N, "Mmap.protection_wanted"), (N, "Mmap.flags_wanted"), (N, "Words.page"), (N, "Words.failed_long"))
    good, elsewhere, nothing = it.ask(*((B, f"Mmap.asks {place} {size} {protection} {flags} 4294967295 0") for place, size in [(0, 50000), (4096, 50000), (0, 0)]))
    def run():
        at = c.mmap(0, 50000, protection, flags, 2**32 - 1, 0)
        if at == failed or at % page or ctypes.string_at(at, 50000) != bytes(50000): return False
        ctypes.memset(at, 7, 50000); return c.mmap(0, 2**60, protection, flags, 2**32 - 1, 0) == failed
    return good and not elsewhere and not nothing and in_child(run) == 1

def unmaps(it):
    start = c.mmap(0, 2**16, 3, 0x1002, 2**32 - 1, 0); places = [(start, 2**14), (start + 2**14 + 4096, 4096), (start, 0)]
    asked = it.ask(*((B, f"Munmap.asks {at} {size}") for at, size in places)); failed, = it.ask((N, "Words.failed"))
    fine = all(in_child(lambda: c.munmap(at, size) == (0 if asks else failed)) == 1 for (at, size), asks in zip(places, asked)) and asked[0]
    def after():
        c.munmap(start, 2**14); return ctypes.string_at(start, 1)
    return fine and in_child(after) in (-signal.SIGSEGV, -signal.SIGBUS)

def moves(it, module, call):
    """Few bytes and too many, by a pipe with 5 bytes in it."""
    few, many = it.ask((B, f"{module}.asks 8"), (B, f"{module}.asks {2**31}")); failed, = it.ask((N, "Words.failed_long"))
    def run(count):
        from_, to = os.pipe(); room = c.mmap(0, 2**31 + 2**14, 3, 0x1002, 2**32 - 1, 0); ctypes.memmove(room, b"abcdefgh\x09", 9)
        if call == "read":
            os.write(to, b"12345"); got = c.read(from_, room, count)
            return got if got == failed else got == 5 and ctypes.string_at(room, 9) == b"12345fgh\x09"
        os.set_blocking(to, False); got = c.write(to, room, count)
        return got if got == failed else os.read(from_, 9) == b"abcdefgh"
    if any(run(count) != failed for count in (2**32, 2**63, FULL)): return False
    return few and run(8) is True and (run(2**31) != failed) == many
def reads(it): return moves(it, "Read", "read")
def writes(it): return moves(it, "Write", "write")

def yields(it): c.sched_yield(); return True

class Sleepers:
    """Threads that wait at a word that holds 5, with something else after it."""
    def __init__(self, count, value, size):
        self.word = (ctypes.c_uint32 * 2)(5, 9); self.at = ctypes.addressof(self.word); self.woken = 0; lock = threading.Lock()
        def wait():
            c.os_sync_wait_on_address(self.at, value, size, 0)
            with lock: self.woken += 1
        for _ in range(count): threading.Thread(target=wait, daemon=True).start()
        time.sleep(0.3)
    def later(self): time.sleep(0.3); return self.woken

def size_for(it, module, text):
    sizes = [1, 2, 4, 8]; good = [s for s, asks in zip(sizes, it.ask(*((B, f"{module}.asks {text.format(s)}") for s in sizes))) if asks]
    return good[0] if len(good) == 1 else None

def waits(it):
    size = size_for(it, "WaitOnAddress", "4096 5 {} 0"); least, = it.ask((B, "WaitOnAddress.asks 4098 5 4 0"))
    def run():
        other, same = Sleepers(1, 6, size), Sleepers(1, 5, size)
        if (other.woken, same.woken) != (1, 0): return False
        c.os_sync_wake_by_address_all(same.at, size, 0); return same.later() == 1
    return size and not least and in_child(run) == 1

def wakes(it):
    size = size_for(it, "WakeByAddress", "4096 {} 0")
    def run():
        it = Sleepers(3, 5, 4)
        if it.woken: return False
        c.os_sync_wake_by_address_any(it.at, size, 0)
        if it.later() != 1: return False
        c.os_sync_wake_by_address_all(it.at, size, 0); return it.later() == 3
    return size and in_child(run) == 1

def ignores(it):
    """SIGPIPE ends a process that writes to a pipe without a reader, unless the call has said to ignore it."""
    number, action, size, failed = it.ask((N, "Sigaction.SIGPIPE"), ("List ℕ", "Sigaction.ignore_action"), (N, "Sigaction.action_size"), (N, "Words.failed"))
    def run(asks):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL); reads_end, end = os.pipe(); os.close(reads_end)
        # The action ends where a page that can't be read begins, so the call reads no more than it says.
        page = mmap.PAGESIZE; start = c.mmap(0, 2 * page, 3, 0x1002, 2**32 - 1, 0) + page - size
        if c.mprotect(start + size, page, 0): return False
        ctypes.memmove(start, bytes(action), min(size, len(action)))
        if asks and c.sigaction(number, start, 0) != 0: return False
        return c.write(end, start, 1) == FULL
    def fails(): return c.sigaction(signal.SIGKILL, ctypes.addressof(ctypes.create_string_buffer(bytes(action))), 0) == failed
    return in_child(lambda: run(False)) == -signal.SIGPIPE and in_child(lambda: run(True)) == 1 and in_child(fails) == 1

trials = {"Exit": exits, "Mmap": maps, "Munmap": unmaps, "Read": reads, "Write": writes, "Yield": yields, "WaitOnAddress": waits, "WakeByAddress": wakes, "Sigaction": ignores}
wrong = {
    "Exit": [("a status of 7 bits", "status % 256", "status % 128")],
    "Mmap": [("pages of a file", "flags_wanted = 0x1002", "flags_wanted = 0x0002"), ("pages to read only", "protection_wanted = 3", "protection_wanted = 1")],
    "Munmap": [("pages of 4 KiB", "(start % page) 0 && ltb 0 size && eqb (size % page)", "(start % 4096) 0 && ltb 0 size && eqb (size % 4096)")],
    "Read": [("2 GiB", "(2 ^ 31)", "(2 ^ 32)")],
    "Write": [("2 GiB", "(2 ^ 31)", "(2 ^ 32)")],
    "WaitOnAddress": [("eight bytes", "eqb size 4", "eqb size 8")],
    "WakeByAddress": [("eight bytes", "eqb size 4", "eqb size 8")],
    "Sigaction": [("the default action", "[ 1, 0, 0, 0, 0,", "[ 0, 0, 0, 0, 0,"), ("the signal before", "SIGPIPE = 13", "SIGPIPE = 12"),
                  ("half an action", "action_size = 16", "action_size = 8")],
}

def main():
    bad = 0
    def tell(good, text):
        nonlocal bad; bad += not good; print("ok " if good else "BAD", text, flush=True)
    for module in sys.argv[1:] or trials:
        with tempfile.TemporaryDirectory() as at: tell(trials[module](Source(at)), f"{module}: this Mac does as it says")
        for name, old, new in wrong.get(module, []):
            with tempfile.TemporaryDirectory() as at: tell(not trials[module](Source(at, module, old, new)), f"{module}, {name}: this Mac doesn't")
    print(f"{'FAILED' if bad else 'passed'}: {bad} surprises"); sys.exit(bad > 0)

if __name__ == "__main__": main()
