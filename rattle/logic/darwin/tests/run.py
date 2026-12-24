#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""run.py: calls libSystem's functions on this Mac as `src/` describes them, and as wrong descriptions do.

    ANTT=... run.py [MODULE...]

The numbers come from `src/` by `antt nf`. What could end or stop the process is done in one of its own. A wrong
description changes a module's text in a copy, and then the same trial has to fail."""
import ctypes, mmap, os, re, resource, shutil, signal, socket, subprocess, sys, tempfile, threading, time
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
            file.write("from Prim.Native.Nat use ℕ\n" + "".join(f"use RattleDarwin.{m}\n" for m in used) + "from std.Bool use Bool\nfrom std.List use List\nfrom RattleLanguage.Bytes use Range\n")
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
for name, result, *arguments in [("mmap", "Q", *"QQIIIQ"), ("munmap", "I", *"QQ"), ("read", "Q", *"IQQ"), ("pread", "Q", *"IQQQ"), ("write", "Q", *"IQQ"), ("sigaction", "I", *"IQQ"),
                                 ("os_sync_wait_on_address", "I", *"QQQI"), ("os_sync_wake_by_address_any", "I", *"QQI"), ("os_sync_wake_by_address_all", "I", *"QQI"),
                                 ("mprotect", "I", *"QQI"), ("__ulock_wait2", "I", *"IQQQQ"), ("__ulock_wake", "I", *"IQQ"), ("pthread_self", "Q"), ("pthread_detach", "I", "Q"),
                                 ("pthread_exit", "I", "Q"), ("pthread_join", "I", *"QQ"), ("pthread_create", "I", *"QQQQ"), ("_exit", "I", "I"), ("sched_yield", "I"),
                                 ("task_self_trap", "I"), ("_kernelrpc_mach_vm_map_trap", "I", *"IQQQII")]:
    kinds = {"Q": ctypes.c_uint64, "I": ctypes.c_uint32}; f = getattr(c, name); f.restype = kinds[result]; f.argtypes = [kinds[a] for a in arguments]

def in_child(run):
    """The status of a process that does this: 1 if `run` gives true and 0 if not, or minus the signal that ended it."""
    child = os.fork()
    if child == 0:
        resource.setrlimit(resource.RLIMIT_AS, (450000000 << 10, 450000000 << 10))  # a trial that goes wrong takes no more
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

def maps_aligned(it):
    flags, protection = it.ask((N, "MachVmMap.anywhere"), (N, "MachVmMap.protection_wanted")); own = c.task_self_trap(); masks = 2**14 - 1, 2**21 - 1
    good = it.ask(*((B, f"MachVmMap.asks {own} {own} 5000000 {mask} {flags} {protection}") for mask in masks))
    never = it.ask(*((B, f"MachVmMap.asks {task} {own} {size} {mask} {how} {protection}") for task, size, mask, how in [(own + 1, 5000000, masks[0], flags), (own, 0, masks[0], flags), (own, 5000000, 0, flags), (own, 5000000, masks[0], 0)]))
    def run():
        mine = c.task_self_trap()  # a child's own name may be another number than its parent's
        for mask in masks * 20:
            place = ctypes.c_uint64(0); at = ctypes.addressof(place)
            if c._kernelrpc_mach_vm_map_trap(mine, at, 5000000, mask, flags, protection) or not place.value or place.value & mask: return False
            if ctypes.string_at(place.value, 5000000) != bytes(5000000): return False
            ctypes.memset(place.value, 7, 5000000)
        return c.task_self_trap() == mine and c._kernelrpc_mach_vm_map_trap(mine, at, 2**60, masks[1], flags, protection) != 0
    return all(good) and not any(never) and in_child(run) == 1

def unmaps(it):
    start = c.mmap(0, 2**16, 3, 0x1002, 2**32 - 1, 0); places = [(start, 2**14), (start + 2**14 + 4096, 4096), (start, 0)]
    asked = it.ask(*((B, f"Munmap.asks {at} {size}") for at, size in places)); failed, = it.ask((N, "Words.failed"))
    may = it.ask(*((B, f"Munmap.may_succeed {size}") for _, size in places))
    fine = all(in_child(lambda: c.munmap(at, size) == (0 if asks and can else failed)) == 1 for (at, size), asks, can in zip(places, asked, may)) and asked[0] and asked[2]
    # No bytes at all: refused at every start, and what is there stays.
    ctypes.memset(start, 7, 2**16); again = lambda: ctypes.string_at(start, 2**16) == bytes([7]) * 2**16
    fine = fine and all(in_child(lambda: c.munmap(at, 0) == failed and again()) == 1 for at in (0, start, start + 1, start + 4096, 2**46, 2**47, FULL, FULL - 2**14 + 1))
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

def reads_nothing(it):
    """At the start of a file it gives 0, and a datagram that waits stays."""
    before = FULL - 6; *asked, failed = it.ask((B, "Pread.asks 0 0"), (B, f"Pread.asks 0 {before}"), (B, "Pread.asks 1 0"), (N, "Words.failed_long"))
    room = ctypes.create_string_buffer(8); at = ctypes.addressof(room); file = os.open(__file__, os.O_RDONLY)
    near, far = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM); far.send(b"abc"); near.setblocking(False)
    fine = [c.pread(file, at, 0, offset) == 0 for offset in (0, before)] + [False]; os.close(file)
    return asked == fine and c.pread(near.fileno(), at, 0, 0) == failed and near.recv(9) == b"abc" and room.raw == bytes(8)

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

class UlockSleepers(Sleepers):
    def __init__(self, count, value, operation, timeout=0):
        self.word = (ctypes.c_uint32 * 2)(5, 9); self.at = ctypes.addressof(self.word); self.woken = 0; lock = threading.Lock()
        def wait():
            getattr(c, "__ulock_wait2")(operation, self.at, value, timeout, 0)
            with lock: self.woken += 1
        for _ in range(count): threading.Thread(target=wait, daemon=True).start()
        time.sleep(0.3)

def ulock_waits(it):
    """It sleeps only on the same value, reads 4 bytes, and 0 is no timeout."""
    operation, = it.ask((N, "UlockWait.operation_wanted")); good, wide = it.ask(*((B, f"UlockWait.asks {operation} {value} 0") for value in [5, 2**32 + 5]))
    none, some = it.ask((B, "UlockWait.has_timeout 0"), (B, "UlockWait.has_timeout 1000"))
    def run():
        other, same, brief = UlockSleepers(1, 6, operation), UlockSleepers(1, 5, operation), UlockSleepers(1, 5, operation, 1000)
        if (other.woken, same.woken == 0, brief.woken == 1) != (1, none is False, some): return False
        getattr(c, "__ulock_wake")(0x1000101, same.at, 0); return same.later() == 1
    def returns_at_once(): return all(ctypes.c_int32(getattr(c, "__ulock_wait2")(operation, at, 5, 0, 0)).value == -22 for at in [UlockSleepers(0, 5, operation).at + 2, 0])
    return good and not wide and in_child(run) == 1 and in_child(returns_at_once) == 1

def ulock_wakes(it):
    one, all_ = it.ask((N, "UlockWake.wakes_one"), (N, "UlockWake.wakes_all"))
    def run():
        it = UlockSleepers(3, 5, 0x1000001)
        if it.woken: return False
        getattr(c, "__ulock_wake")(one, it.at, 0)
        if it.later() != 1: return False
        getattr(c, "__ulock_wake")(all_, it.at, 0); return it.later() == 3
    return in_child(run) == 1

def detaches(it):
    """A thread that has detached itself can't be joined, and it goes on."""
    def run():
        said = []; routine = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64)(lambda _: said.append(c.pthread_detach(c.pthread_self())) or time.sleep(0.3) or said.append(1) or 0)
        thread = (ctypes.c_uint64 * 1)()
        if c.pthread_create(ctypes.addressof(thread), 0, ctypes.cast(routine, ctypes.c_void_p).value, 0): return False
        time.sleep(0.1); return c.pthread_join(thread[0], 0) != 0 and said == [0] and time.sleep(0.5) is None and said == [0, 1]
    return in_child(run) == 1

def ends(it):
    """The thread ends with that value, and the process goes on."""
    def run():
        # The thread runs only that, since one that ends inside Python would keep the interpreter's lock.
        thread = (ctypes.c_uint64 * 1)()
        if c.pthread_create(ctypes.addressof(thread), 0, ctypes.cast(c.pthread_exit, ctypes.c_void_p).value, 943): return False
        got = (ctypes.c_uint64 * 1)(); return c.pthread_join(thread[0], ctypes.addressof(got)) == 0 and got[0] == 943
    return in_child(run) == 1

def creates(it):
    """The routine runs once with its argument, and the call writes one word."""
    asks, odd = it.ask((B, "PthreadCreate.asks 4096 0 4096"), (B, "PthreadCreate.asks 4096 0 4098")); written, = it.ask(("Range", "PthreadCreate.fills 4096"))
    def run():
        seen = []; routine = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64)(lambda argument: seen.append(argument) or 0)
        words = (ctypes.c_uint64 * 4)(*[7] * 4)
        if c.pthread_create(ctypes.addressof(words), 0, ctypes.cast(routine, ctypes.c_void_p).value, 12345): return False
        time.sleep(0.3); changed = [i for i in range(4) if words[i] != 7]
        return seen == [12345] and changed == list(range(written[1] // 8))
    return asks and not odd and in_child(run) == 1

def protects(it):
    start = c.mmap(0, 2**15, 3, 0x1002, 2**32 - 1, 0); places = [(start, 2**14, 0), (start + 4096, 4096, 0)]
    asked = it.ask(*((B, f"Mprotect.asks {at} {size} {how}") for at, size, how in places))
    fine = [in_child(lambda: c.mprotect(*place) == 0) == 1 for place in places] == asked and asked[0]
    def after(at): c.mprotect(start, 2**14, 0); return len(ctypes.string_at(at, 1))
    return fine and in_child(lambda: after(start)) in (-signal.SIGSEGV, -signal.SIGBUS) and in_child(lambda: after(start + 2**14)) == 1

trials = {"Exit": exits, "Mmap": maps, "MachVmMap": maps_aligned, "Munmap": unmaps, "Read": reads, "Pread": reads_nothing, "Write": writes, "Yield": yields, "WaitOnAddress": waits, "WakeByAddress": wakes, "Sigaction": ignores,
          "UlockWait": ulock_waits, "UlockWake": ulock_wakes, "PthreadDetach": detaches, "PthreadExit": ends, "PthreadCreate": creates, "Mprotect": protects}
wrong = {
    "Exit": [("a status of 7 bits", "status % 256", "status % 128")],
    "Mmap": [("pages of a file", "flags_wanted = 0x1002", "flags_wanted = 0x0002"), ("pages to read only", "protection_wanted = 3", "protection_wanted = 1")],
    "MachVmMap": [("a fixed place", "anywhere = 1", "anywhere = 0"), ("pages to read only", "protection_wanted = 3", "protection_wanted = 1"), ("no mask", "eqb mask 16383", "eqb mask 0")],
    "Munmap": [("pages of 4 KiB", "(start % page) 0 && eqb (size % page)", "(start % 4096) 0 && eqb (size % 4096)"), ("no bytes at all, unmapped", "may_succeed size = ltb 0 size", "may_succeed size = eqb 0 0")],
    "Read": [("2 GiB", "(2 ^ 31)", "(2 ^ 32)")],
    "Pread": [("any offset", "&& eqb offset 0", "&& eqb 0 0"), ("any count", "eqb count 0 &&", "eqb 0 0 &&")],
    "Write": [("2 GiB", "(2 ^ 31)", "(2 ^ 32)")],
    "WaitOnAddress": [("eight bytes", "eqb size 4", "eqb size 8")],
    "WakeByAddress": [("eight bytes", "eqb size 4", "eqb size 8")],
    "Sigaction": [("the default action", "[ 1, 0, 0, 0, 0,", "[ 0, 0, 0, 0, 0,"), ("the signal before", "SIGPIPE = 13", "SIGPIPE = 12"),
                  ("half an action", "action_size = 16", "action_size = 8")],
    "UlockWait": [("eight bytes", "operation_wanted = 0x1000001", "operation_wanted = 0x1000005"), ("0 as a timeout", "ltb 0 timeout", "eqb 0 0"), ("a value of any size", "ltb value (2 ^ 32)", "ltb value (2 ^ 33)")],
    "UlockWake": [("all for one", "wakes_one = 0x1000001", "wakes_one = 0x1000101"), ("one for all", "wakes_all = 0x1000101", "wakes_all = 0x1000001")],
    "PthreadCreate": [("two words", "range thread 8", "range thread 16")],
    "Mprotect": [("pages of 4 KiB", "(start % page) 0 && ltb 0 size && eqb (size % page)", "(start % 4096) 0 && ltb 0 size && eqb (size % 4096)")],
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
