#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""macho_link.py [WORK]: checks the `link_macho_executable` of this source tree.

RATTLE_BIN only compiles it, into a small driver. The linker inside RATTLE_BIN isn't tested, so this says nothing
about a compiler that was built from other sources.

Valid objects are linked by it and by Apple's ld, and both programs have to say the same. Objects that ask for
what it can't do, and damaged ones, have to be refused with a message that names the fault, soon and in little
memory. An object that needs unwind tables, which it leaves out, has to give a warning, and no other."""
import os, random, re, shutil, struct, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RATTLE = os.environ.get("RATTLE_BIN", "rattle")
LIBRARY = ["core", "os", "access", "global", "alloc", "heap", "std"]
SECONDS, MEGABYTES, DAMAGED = 5, 300, int(os.environ.get("DAMAGED", "1500"))
faults = []


def run(words, **kwargs):
    return subprocess.run([str(it) for it in words], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", **kwargs)


def dependencies(folder, name):
    """A crate's `deps` in its BUILD.bazel, as (folder, name)."""
    text = (ROOT / folder / "BUILD.bazel").read_text()
    rule = next(it[1] for it in re.finditer(r"^rattle_library\((.*?)^\)", text, re.M | re.S) if f'name = "{name}"' in it[1])
    found = re.search(r"\bdeps = \[(.*?)\]", rule, re.S)
    for label in re.findall(r'"([^"]+)"', found[1]) if found else []:
        package, _, crate = label.removeprefix("//").partition(":")
        yield package or folder, crate or package.rsplit("/", 1)[-1]


def build_driver(work, main=ROOT / "tools/arm64-port/P5.1/app/main.rt", uses=None, instead={}):
    """`instead` has other roots for crates."""
    uses = uses or {"compiler/backend/macho": "macho", "compiler/pool": "pool"}
    crates = {}

    def add(folder, name):
        if name not in crates:
            below = list(dependencies(folder, name))
            for it in below:
                add(*it)
            names = ([] if name == "core" else ["core"]) + [it for _, it in below]
            crates[name] = f"{name}={instead.get(name, ROOT / folder / 'src/lib.rt')}" + "".join("," + it for it in dict.fromkeys(names))

    for name in LIBRARY:
        add("library/" + name, name)
    for folder, name in uses.items():
        add(folder, name)
    result = run([RATTLE, "build", "--unproved", "--baseline", "--threads", "1", "--target", "aarch64-macos", "--crate-name", "app",
                  "--library-crates", ",".join(LIBRARY), "--output", work / "driver.o", *crates.values(), f"app={main},core,std," + ",".join(uses.values())])
    if result.returncode:
        sys.exit(result.stderr)
    darwin = ROOT / "compiler/backend/runtime/darwin"
    subprocess.run(["cc", "-arch", "arm64", work / "driver.o", darwin / "shim.c", darwin / "threads.c", "-o", work / "driver"], check=True)


NEAR_C = """#include <stdio.h>
extern int near(int); int main(void) { for (int i = 0; i < 6; i++) printf("%d\\n", near(i)); }
"""


def near_words(extra):
    """`near(i)` reads a word through the i-th distance: before it, after it, in `__const`, in two places of `__data`, and in
    the image's header. `extra` spoils the distance to `__data`."""
    return f""".text
.p2align 2
.globl _before
_before: .long 11
.globl _near
_near: adr x9, Lwords
 add x9, x9, w0, uxtw #2
 ldrsw x10, [x9]
 add x9, x9, x10
 ldr w0, [x9]
 ret
Lwords: .long _before - Lwords
 .long _after - Lwords - 4
 .long _constant - Lwords - 8
 .long _variable - Lwords - 12 + {extra}
 .long _variable - Lwords - 16 + 8
 .long __mh_execute_header - Lwords - 20
.globl _after
_after: .long 22
.section __TEXT,__const
.p2align 2
.globl _constant
_constant: .long 33
.data
.p2align 3
.globl _variable
_variable: .long 44, 45, 55
.subsections_via_symbols
"""


VALID = {
    # A branch into a function: the offset is in an ADDEND before the BRANCH26.
    "branch-addend": {"a.s": """.globl _main
.p2align 2
_main: b _f+8
.globl _f
_f: mov w0, #1
 ret
 mov w0, #42
 ret
.subsections_via_symbols
"""},
    # An absolute symbol's value doesn't move with the image, in a pointer, in the GOT or in a difference.
    "absolute": {"a.s": ".globl _abs\n_abs = 0x1234\n.globl _low\n_low = 0x1200\n",
                 "b.s": ".data\n.p2align 3\n.globl _p\n_p: .quad _abs\n .quad _abs - _low\n",
                 "c.c": '#include <stdio.h>\nextern char a[] __asm("_abs"); extern long p[]; int main(void) { printf("%lx %lx %lx\\n", (long)a, p[0], p[1]); }\n'},
    "weak-import": {"a.c": """#include <stdio.h>
extern int absent(int) __attribute__((weak_import)); extern int puts(const char *) __attribute__((weak_import));
int main(void) { printf("%d %d\\n", absent != 0, puts != 0); }
"""},
    "constructors": {"a.c": """#include <stdio.h>
static int x; __attribute__((constructor)) static void up(void) { x = 5; }
__attribute__((destructor)) static void down(void) { puts("down"); }
int main(void) { printf("%d\\n", x); }
"""},
    "thread-locals": {"a.c": """#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
_Thread_local int a = 3; _Thread_local char b = 1; _Thread_local long z; static _Thread_local int s = 8;
_Thread_local __attribute__((aligned(16))) char al[16] = {9};
static void *f(void *q) { a++; z += 2; s++; printf("%d %d %ld %d %d %d\\n", a, b, z, al[0], s, (int)((uintptr_t)al % 16)); return q; }
int main(void) { pthread_t t; f(0); pthread_create(&t, 0, f, 0); pthread_join(t, 0); f(0); }
"""},
    "differences": {"a.s": """.data
.p2align 3
.globl _d
_d: .quad _e - _d
 .long _e - _d
 .long _g - _e + 7
 .quad _g + 12
 .quad _main
 .quad _puts
 .quad _d - 8
.globl _e
_e: .quad 5
.section __DATA,__other
.globl _g
_g: .quad 1, 2
""", "b.c": """#include <stdio.h>
extern long d[], e[], g[]; int main(void) { int *i = (int *)&d[1];
printf("%ld %d %d %ld %d %d %ld\\n", d[0], i[0], i[1] == (char *)g - (char *)e + 7, d[2] - (long)g, d[3] == (long)main, d[4] == (long)puts, d[5] - (long)d); }
"""},
    # 32-bit distances in the code, some with a negative number stored in their place.
    "near-words": {"a.s": near_words(0), "b.c": NEAR_C},
    "literals": {"a.c": """#include <stdio.h>
typedef float v __attribute__((vector_size(16)));
__attribute__((noinline)) v f(v a) { return a * (v){1.5f, 2.5f, 3.5f, 4.5f}; }
__attribute__((noinline)) double g(double x) { return x * 3.14159265358979 + 2.718281828; }
const char *const tab[] = {"alpha", "beta", "gamma"}; static const short sh[] = {1, -2, 3}; static volatile int zeros[1000];
int main(int c, char **q) { v r = f((v){c, c, c, c}); printf("%f %f %f %s %d %s %d\\n", r[0], r[3], g(c), tab[c], sh[c], __func__, zeros[999]); }
"""},
    # `-fcommon` is in the C files' own options below. `real` is defined in b.c, `half` is larger there, and `page` too, and
    # more aligned. (Of two that are as large, ld takes the first one's alignment, and ours the larger.)
    "commons": {"a.c": """#include <stdint.h>
#include <stdio.h>
int shared, half[3], page[4]; long real; char tail; extern int *where(void); extern long there(void);
int main(void) { shared = 7; half[2] = 5; page[3]++; tail = 1;
printf("%d %d %ld %ld %d %d\\n", *where(), half[2], real, there(), (int)((uintptr_t)page % 4096), page[3]); }
""", "b.c": """int shared, half[900]; long real = 40; __attribute__((aligned(4096))) int page[8]; extern int puts(const char *);
int *where(void) { return &shared; } long there(void) { return real + half[2] + half[899]; }
"""},
    # rustc's objects carry their bitcode so.
    "bitcode": {"a.s": """.globl _main
.p2align 2
_main: mov w0, #42
 ret
.section __LLVM,__bitcode
 .byte 0
.section __LLVM,__cmdline
 .byte 0
"""},
    # A constructor's new environment only reaches `main` through this entry point, runtime/darwin/entry.c.
    "entry": {"a.c": """#include <stdio.h>
#include <stdlib.h>
__attribute__((constructor)) static void up(void) { for (int i = 0; i < 99; i++) { char n[9]; snprintf(n, 9, "V%d", i); setenv(n, "x", 1); } }
int main(int c, char **q, char **e) { int n = 0; for (; *e; e++) n += **e == 'V'; printf("%d %d\\n", c, n >= 99); }
""", "entry.c": (ROOT / "compiler/backend/runtime/darwin/entry.c").read_text()},
}
# Where these start, if not at `_main`.
ENTRY = {"entry": "_rattle_darwin_main"}


def check_valid(work):
    for name, files in VALID.items():
        for level in ("-O0", "-O2"):
            folder = work / (name + level)
            folder.mkdir()
            objects = []
            for file, text in files.items():
                (folder / file).write_text(text)
                objects.append(folder / (file + ".o"))
                subprocess.run(["cc", "-arch", "arm64", level, *(["-fcommon"] if name == "commons" else []), "-c", folder / file, "-o", objects[-1]], check=True, stderr=subprocess.DEVNULL)
            subprocess.run(["cc", "-arch", "arm64", *objects, "-Wl,-U,_absent", f"-Wl,-e,{ENTRY.get(name, '_main')}", "-o", folder / "ld"], check=True, stderr=subprocess.DEVNULL)
            linked = run([work / "driver", *(["--entry", ENTRY[name]] if name in ENTRY else []), folder / "ours", *objects])
            if linked.returncode or linked.stderr:
                faults.append(f"{name} {level}: refused: {linked.stderr}")
                continue
            os.chmod(folder / "ours", 0o755)
            theirs, ours = run([folder / "ld"]), run([folder / "ours"])
            if (theirs.returncode, theirs.stdout) != (ours.returncode, ours.stdout):
                faults.append(f"{name} {level}: ld's gives {theirs.returncode} {theirs.stdout!r}, ours {ours.returncode} {ours.stdout!r} {ours.stderr[:200]}")


def check_control(work):
    """The case above has to see a distance that is 4 too large."""
    folder = work / "near-words-control"
    folder.mkdir()
    (folder / "a.s").write_text(near_words(4))
    (folder / "b.c").write_text(NEAR_C)
    objects = [folder / "a.o", folder / "b.o"]
    for source, out in zip(("a.s", "b.c"), objects):
        subprocess.run(["cc", "-arch", "arm64", "-c", folder / source, "-o", out], check=True)
    linked = run([work / "driver", folder / "ours", *objects])
    if linked.returncode:
        return faults.append(f"near-words, spoiled: refused: {linked.stderr}")
    os.chmod(folder / "ours", 0o755)
    right, spoiled = run([work / "near-words-O0/ours"]).stdout.split(), run([folder / "ours"]).stdout.split()
    if right[:5] != ["11", "22", "33", "44", "55"] or spoiled != right[:3] + ["45"] + right[4:]:
        faults.append(f"near-words: {right}, and {spoiled} with a wrong distance")


RET = b"\xc0\x03\x5f\xd6"
LOADS = b"\0\0\0\x90\0\0\x40\xf9" + RET * 2  # adrp, ldr
MAIN = (1, 0xF, 1, 0, 0)  # `_main`, in the first section
UNSIGNED, SUBTRACTOR, BRANCH26, PAGE21, GOT_PAGE21, GOT_PAGEOFF12, ADDEND = 0, 1, 2, 3, 5, 6, 10


def make(symbols=(MAIN,), sections=(), relocations=(), text=RET * 4, strings=b"\0_main\0_abs\0", tables=1, extra=b""):
    """An object. A relocation is (offset, symbol, log of its size, extern, kind). A section is (segment, name, address, size, offset,
    alignment, relocations' offset and count, flags), where None stands for the first section's."""
    every = [(b"__TEXT", b"__text", 0, len(text), None, 2, None, None, 0x80000400), *sections]
    segment = 72 + 80 * len(every)
    commands = segment + 24 * tables
    data = 32 + commands
    fields = b"".join(struct.pack("<II", at, symbol & 0xFFFFFF | size << 25 | external << 27 | kind << 28) for at, symbol, size, external, kind in relocations)
    first = data + len(text)
    table = first + len(fields)
    names = table + 16 * len(symbols)
    out = struct.pack("<8I", 0xFEEDFACF, 0x100000C, 0, 1, 1 + tables, commands, 0, 0)
    out += struct.pack("<II16s4Q4I", 0x19, segment, b"", 0, 0, data, len(text), 7, 7, len(every), 0)
    for part, name, address, size, offset, align, at, count, flags in every:
        out += struct.pack("<16s16sQQ8I", name, part, address, size, data if offset is None else offset, align,
                           first if at is None else at, len(relocations) if count is None else count, flags, 0, 0, 0)
    out += struct.pack("<6I", 2, 24, table, len(symbols), names, len(strings)) * tables
    return out + text + fields + b"".join(struct.pack("<IBBHQ", *it) for it in symbols) + strings + extra


DATA = b"__DATA"
BAD = {
    "GOT load of a debug symbol": (make([MAIN, (1, 0x24, 1, 0, 0)], text=LOADS, relocations=[(0, 1, 2, 1, GOT_PAGE21), (4, 1, 2, 1, GOT_PAGEOFF12)]), "a GOT load of a symbol of an unknown kind"),
    "GOT load of a debug symbol beside the header's": (make([MAIN, (7, 1, 0, 0, 0), (1, 0x24, 1, 0, 0)], text=LOADS + LOADS, strings=b"\0_main\0__mh_execute_header\0", relocations=[(0, 1, 2, 1, GOT_PAGE21), (4, 1, 2, 1, GOT_PAGEOFF12), (16, 2, 2, 1, GOT_PAGE21), (20, 2, 2, 1, GOT_PAGEOFF12)]), "a GOT load of a symbol of an unknown kind"),
    "GOT load of a local undefined symbol": (make([MAIN, (1, 0, 0, 0, 0)], text=LOADS, relocations=[(0, 1, 2, 1, GOT_PAGE21)]), "a GOT load of a symbol of an unknown kind"),
    "ADDEND at the end": (make(relocations=[(0, 8, 2, 0, ADDEND)]), "with nothing after it"),
    "two ADDENDs": (make(relocations=[(0, 8, 2, 0, ADDEND), (0, 8, 2, 0, ADDEND), (0, 0, 2, 1, BRANCH26)]), "an ADDEND of a relocation that takes none"),
    "ADDEND of a GOT load": (make(relocations=[(0, 8, 2, 0, ADDEND), (0, 0, 2, 1, GOT_PAGE21)]), "an ADDEND of a relocation that takes none"),
    "ADDEND elsewhere": (make(relocations=[(0, 8, 2, 0, ADDEND), (4, 0, 2, 1, BRANCH26)]), "of different bytes"),
    "ADDEND of a branch to an import": (make([MAIN, (7, 1, 0, 0, 0)], relocations=[(0, 8, 2, 0, ADDEND), (0, 1, 2, 1, BRANCH26)]), "a branch into an import"),
    "SUBTRACTOR at the end": (make(relocations=[(0, 0, 3, 1, SUBTRACTOR)]), "with nothing after it"),
    "two SUBTRACTORs": (make(relocations=[(0, 0, 3, 1, SUBTRACTOR), (0, 0, 3, 1, SUBTRACTOR), (0, 0, 3, 1, UNSIGNED)]), "a SUBTRACTOR with no UNSIGNED"),
    "SUBTRACTOR elsewhere": (make(relocations=[(0, 0, 3, 1, SUBTRACTOR), (8, 0, 3, 1, UNSIGNED)]), "of different bytes"),
    "SUBTRACTOR of another size": (make(relocations=[(0, 0, 3, 1, SUBTRACTOR), (0, 0, 2, 1, UNSIGNED)]), "of different bytes"),
    "32-bit difference that doesn't fit": (make([MAIN, (7, 0xF, 1, 0, 8)], text=b"\xff\xff\xff\x7f" + RET * 3, relocations=[(0, 0, 2, 1, SUBTRACTOR), (0, 1, 2, 1, UNSIGNED)]), "a 32-bit difference that doesn't fit"),
    "32-bit difference to an import": (make([MAIN, (7, 1, 0, 0, 0)], relocations=[(0, 0, 2, 1, SUBTRACTOR), (0, 1, 2, 1, UNSIGNED)]), "a difference to an import"),
    "32-bit SUBTRACTOR at the end": (make(relocations=[(0, 0, 2, 1, SUBTRACTOR)]), "with nothing after it"),
    "two relocations of one field": (make(text=b"\0\0\0\x94" * 4, relocations=[(0, 0, 2, 1, BRANCH26)] * 2), "two relocations of the same bytes"),
    "adrp of an absolute symbol": (make([MAIN, (7, 3, 0, 0, 64)], relocations=[(0, 1, 2, 1, PAGE21)]), "an adrp of an absolute symbol"),
    "absolute _main": (make([(1, 3, 0, 0, 64)]), "`_main` isn't in a section"),
    "no _main": (make([(6, 0xF, 1, 0, 0)]), "no object defines `_main`"),
    "_main in data": (make([(1, 0xF, 2, 0, 16)], sections=[(DATA, b"__bss", 16, 8, 0, 0, 0, 0, 1)]), "`_main` isn't code"),
    "_main within an instruction": (make([(1, 0xF, 1, 0, 2)]), "`_main` isn't code"),
    "_main after the code": (make([(1, 0xF, 1, 0, 16)]), "`_main` isn't code"),
    "a common symbol of 4 GiB": (make([MAIN, (7, 1, 0, 0, 2**32)]), "a common symbol `_abs` of 4 GiB or more"),
    "common symbols of 4 GiB": (make([MAIN, (7, 1, 0, 0, 2**32 - 1), (2, 1, 0, 0, 2**32 - 1)]), "the common symbols would take 4 GiB or more"),
    "a common symbol aligned to 32 KiB": (make([MAIN, (7, 1, 0, 15 << 8, 8)]), "`__common` aligned to more than 16 KiB"),
    "ld's own symbol": (make([MAIN, (7, 1, 0, 0, 0)], strings=b"\0_main\0section$start$__TEXT$__text\0"), "which only ld defines"),
    "aligned to 32 KiB": (make(sections=[(DATA, b"__big", 16, 0, 0, 15, 0, 0, 0)]), "`__big` aligned to more than 16 KiB"),
    "two sections that overlap": (make(sections=[(DATA, b"__data", 0, 16, None, 0, 0, 0, 0)]), "parts that overlap"),
    "a section over the header": (make(sections=[(DATA, b"__data", 0, 16, 0, 0, 0, 0, 0)]), "parts that overlap"),
    "shared relocations": (make(sections=[(DATA, b"__data", 0, 0, 0, 0, None, None, 0)], relocations=[(0, 0, 2, 1, BRANCH26)]), "parts that overlap"),
    "zeros over 4 GiB": (make(sections=[(DATA, b"b%d" % it, 0, 2**32 - 1, 0, 0, 0, 0, 1) for it in range(2)]), "and macOS only starts one that takes fewer than 2147483648 (2 GiB)"),
    "two symbol tables": (make(tables=2), "two symbol tables"),
    # The linker's own `__got` is the 256th.
    "255 sections and a GOT": (make([MAIN, (7, 1, 0, 0, 0)], text=LOADS, sections=[(DATA, b"s%d" % it, 0, 1, 0, 0, 0, 0, 1) for it in range(254)], relocations=[(0, 1, 2, 1, GOT_PAGE21), (4, 1, 2, 1, GOT_PAGEOFF12)]), "more than 255 sections"),
    "300 sections": (make(sections=[(DATA, b"s%d" % it, 0, 1, 0, 0, 0, 0, 1) for it in range(300)]), "more than 255 sections"),
    "40000 symbols of one long name": (make([MAIN] + [(7, 0x24, 0, 0, 0)] * 40000, strings=b"\0_main\0" + b"a" * 40000 + b"\0"), "names share too much"),
    "4000 sections of one relocation list": (make(sections=[(b"__DWARF", b"x", 0, 0, 0, 0, None, None, 0)] * 4000, relocations=[(0, 8, 2, 0, ADDEND)] * 16000), "parts that overlap"),
}


# Whether an object has functions that catch or clean up as the stack unwinds, which has to give one warning.
CLEANUP = """#include <stdio.h>
static void done(int *x) { printf("%d\\n", *x); }
int f(int (*g)(void)) { __attribute__((cleanup(done))) int x = 1; return g(); }
static int two(void) { return 2; }
int main(void) { return f(two) - 2; }
"""
FRAMES = """.globl _main
.p2align 2
_main: mov w0, #0
 ret
.section __TEXT,__eh_frame,coalesced,no_toc+strip_static_syms+live_support
.p2align 3
 .long 12
 .long 0
 .byte 1
 .asciz "zR"
 .byte 1, 0x78, 30, 0
 .long 16
 .long 0
 .byte 1
 .asciz "%s"
 .byte 1, 0x78, 30, 0, 0, 0, 0
"""
WARNED = {
    "plain C": ("c", ["-O0"], VALID["thread-locals"]["a.c"], False),
    "plain C with frames": ("c", ["-femit-dwarf-unwind=always"], VALID["thread-locals"]["a.c"], False),
    "cleanup": ("c", ["-fexceptions"], CLEANUP, True),
    "cleanup with frames": ("c", ["-fexceptions", "-femit-dwarf-unwind=always"], CLEANUP, True),
    # Linked with no libc++, a C++ program can have destructors, but it can't throw: `ld` needs `-lc++` for that too.
    "C++ destructor": ("cc", ["-O2"], """extern "C" int puts(const char *); struct D { ~D() { puts("down"); } };
__attribute__((noinline)) void f(void (*g)(int)) { D d; g(3); }
void up(int) { puts("up"); }
int main() { f(up); }
""", True),
    "only frames": ("s", [], FRAMES % "zRS", False),
    "only frames, with a personality": ("s", [], FRAMES % "zPR", True),
}


def check_warnings(work):
    for name, (suffix, options, text, warns) in WARNED.items():
        source = work / f"warned.{suffix}"
        source.write_text(text)
        subprocess.run(["cc", "-arch", "arm64", *options, "-c", source, "-o", work / "warned.o"], check=True)
        linked = run([work / "driver", work / "warned", work / "warned.o"])
        lines = linked.stderr.splitlines()
        right = len(lines) == 1 and lines[0].startswith(f"warning: {work}/warned.o ") and "unwinds through it ends the program" in lines[0] if warns else not lines
        if linked.returncode or not right:
            faults.append(f"{name}: exit {linked.returncode}, {linked.stderr!r}, a warning is {'' if warns else 'not '}due")
            continue
        os.chmod(work / "warned", 0o755)
        if run([work / "warned"]).returncode:
            faults.append(f"{name}: it links, but doesn't run")


def link(work, data):
    """The driver's exit code and message for one object, the time and the peak memory."""
    (work / "case.o").write_bytes(data)
    start = time.time()
    process = subprocess.Popen([work / "driver", work / "case", work / "case.o"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=open(work / "message", "w"))
    while True:
        pid, status, usage = os.wait4(process.pid, os.WNOHANG)
        if pid:
            break
        if time.time() - start > SECONDS:
            process.kill()
            os.wait4(process.pid, 0)
            return None, "it takes too long", SECONDS, 0
        time.sleep(0.001)
    process.returncode = os.waitstatus_to_exitcode(status)
    return process.returncode, (work / "message").read_text(errors="replace"), time.time() - start, usage.ru_maxrss >> 20


def check_bad(work):
    if link(work, make())[0] != 0:
        faults.append("the undamaged object is refused")
    for name, (data, message) in BAD.items():
        code, said, seconds, megabytes = link(work, data)
        if code != 1 or message not in said or megabytes > MEGABYTES:
            faults.append(f"{name}: exit {code}, {megabytes} MB, {said.strip()!r}, expected {message!r}")


HALVES = """#![targets("aarch64-macos", "x86_64-linux")]
use base::{ItemId, Name};
use object::{Code, Contents, Data, Declaration, Definition, Field, Object, Relocation, Runtime, Symbol};

fn define(symbol: Symbol, name: &str, contents: Contents) -> Definition {
    Definition::new(Declaration::new(symbol, Name::new(name), Vec::new()), contents)
}

#[unconfined]
fn main() {
    for size in [8usize, 4] {
        let variable = Symbol::Static(ItemId::root("variable"));
        let code = Code::new(vec![0; size], vec![Relocation::new(0, Field::WordLow, variable)]);
        let objects = vec![Object::new(vec![
            define(Symbol::Runtime(Runtime::Start), "start", Contents::Code(code)),
            define(variable, "variable", Contents::Variable(Data::new(vec![1; 8], Vec::new(), 8))),
        ], Vec::new())];
        match macho::link_macho_object(&objects, &pool::Pool::new(1)) {
            Ok(_) => println!("{} linked", size),
            Err(error) => println!("{} {:?}", size, error),
        }
    }
}
"""


def check_halves(work):
    """A `WordLow` to another section fills 8 bytes. In code with room for only its own 4 it is refused: the other 4 would land outside the code."""
    at = work / "halves"
    at.mkdir()
    (at / "main.rt").write_text(HALVES)
    build_driver(at, at / "main.rt", {"compiler/base": "base", "compiler/backend/object": "object", "compiler/pool": "pool", "compiler/backend/macho": "macho"})
    result = run([at / "driver"])
    said = result.stdout.splitlines()
    if result.returncode or len(said) != 2 or said[0] != "8 linked" or not said[1].startswith("4 Malformed("):
        faults.append(f"half a distance: exit {result.returncode}, {result.stdout!r} {result.stderr[:300]!r}")


SIZES = """#![targets("aarch64-macos", "x86_64-linux")]
use macho::commons::in_file;

#[unconfined]
fn main() {
    for number in [0usize, 0xffff_fffe, 0xffff_ffff, 0x1_0000_0000, 0x1_0000_0001, 0xffff_ffff_ffff_ffff] {
        match in_file(number) {
            Ok(size) => println!("{} {}", number, size),
            Err(message) => println!("{} {}", number, message),
        }
    }
}
"""


def check_sizes(work):
    """The size check of the common symbols' object, called by itself: a file that reaches it takes about 256 MB, and many GB to link.
    It is private, so the crate is a copy where only its module and itself are public."""
    at = work / "sizes"
    shutil.copytree(ROOT / "compiler/backend/macho/src", at / "src")
    for name, old in (("lib.rt", "\nmod commons;"), ("commons.rt", "\nfn in_file(")):
        text = (at / "src" / name).read_text()
        if text.count(old) != 1:
            sys.exit(f"{name} has no{old!r}")
        (at / "src" / name).write_text(text.replace(old, "\npub " + old[1:]))
    (at / "main.rt").write_text(SIZES)
    build_driver(at, at / "main.rt", {"compiler/backend/macho": "macho"}, {"macho": at / "src/lib.rt"})
    most = 2**32 - 1
    expected = "".join(f"{it} {it if it <= most else 'the common symbols would take 4 GiB or more'}\n" for it in (0, most - 1, most, most + 1, most + 2, 2**64 - 1))
    result = run([at / "driver"])
    if (result.returncode, result.stdout) != (0, expected):
        faults.append(f"the common symbols' sizes: exit {result.returncode}, {result.stdout!r}")


TABLE = """
/// The symbol table of a program with no objects and these imports, whose names have so many bytes.
pub fn table_of(count: usize, bytes: usize, limit: u64) -> Result<(usize, usize), String> {
    let got_of_local: HashMap<u64, usize> = HashMap::new();
    let world = World {
        inputs: &[], parsed: &[], places: &[], starts: &[], resolutions: &[], got_address: 0, got_of_import: &[],
        got_of_local: &got_of_local, stubs_address: 0, stub_of_import: &[], first_local_slot: 0, tlv_start: 0, tlv_end: 0,
    };
    let imports: Vec<Vec<u8>> = vec![vec![b'x'; bytes]; count];
    let is_weak = vec![false; count];
    let table = symbol_table(&world, &[], &[], imports.as_slice(), is_weak.as_slice(), limit)?;
    Ok((table.names.len(), table.entries.len()))
}

/// Where the file goes on after so many bytes at `at`.
pub fn end_of(at: u64, bytes: usize) -> Result<u64, String> {
    let part = vec![0u8; bytes];
    after(at, part.as_slice())
}
"""
TABLES = """#![targets("aarch64-macos", "x86_64-linux")]
use macho::MachInput;
use macho::executable::{end_of, table_of};
use pool::Pool;

fn said(inputs: Vec<MachInput>, identifier: &[u8]) -> String {
    let pool = Pool::new(1);
    match macho::link_macho_executable(inputs, identifier, "_main".as_bytes(), &pool) {
        Ok(_) => String::from("linked"),
        Err(message) => message,
    }
}

#[unconfined]
fn main() {
    for (count, bytes, limit) in [(2usize, 277usize, 299u64), (2, 277, 300), (2, 277, 301), (20, 1, 319), (20, 1, 320), (20, 1, 321)] {
        match table_of(count, bytes, limit) {
            Ok((names, entries)) => println!("{} {} {}", limit, names, entries),
            Err(message) => println!("{} {}", limit, message),
        }
    }
    for (at, bytes) in [(0xffff_fffeu64, 1usize), (0xffff_fffe, 2), (0xffff_fffe, 3), (0x1_0000_0000, 0)] {
        match end_of(at, bytes) {
            Ok(end) => println!("{} {} {}", at, bytes, end),
            Err(message) => println!("{} {} {}", at, bytes, message),
        }
    }
    for bytes in [65536usize, 65537] {
        let identifier = vec![b'n'; bytes];
        println!("{} {}", bytes, said(Vec::new(), identifier.as_slice()));
    }
    let Ok(arguments) = std::env::try_args() else { return; };
    for path in arguments.skip(1) {
        let Ok(bytes) = std::fs::read(path.as_str()) else { return; };
        println!("{}", said(vec![MachInput { name: String::from("slots.o"), bytes }], "slots".as_bytes()));
    }
}
"""


def check_table(work):
    """Limits that take GiB of input to reach, in a copy of the crate, as in `check_sizes`. The symbol table's, 4 GiB in the linker, is a
    small argument to the same code: before the last symbol there are 300 bytes of names in the first three calls, and 320 of entries
    in the others. The end of the file's other parts is called by itself. The number of GOT slots and stubs is a constant, which is 3
    in the copy and nothing else. And the executable's name, which no file system lets grow so long."""
    at = work / "table"
    shutil.copytree(ROOT / "compiler/backend/macho/src", at / "src")
    text = (at / "src/lib.rt").read_text()
    if text.count("\nmod executable;") != 1:
        sys.exit("lib.rt has no `mod executable;`")
    (at / "src/lib.rt").write_text(text.replace("\nmod executable;", "\npub mod executable;"))
    text = (at / "src/executable.rt").read_text()
    if text.count("const MOST_SLOTS: usize = 1 << 28;") != 1:
        sys.exit("executable.rt has no MOST_SLOTS")
    (at / "src/executable.rt").write_text(text.replace("const MOST_SLOTS: usize = 1 << 28;", "const MOST_SLOTS: usize = 3;") + TABLE)
    for count in (2, 3):
        loads = [it for k in range(count) for it in ((16 * k, k + 1, 2, 1, GOT_PAGE21), (16 * k + 4, k + 1, 2, 1, GOT_PAGEOFF12))]
        (at / f"{count}.o").write_bytes(make([MAIN, *((7 + 2 * k, 1, 0, 0, 0) for k in range(count))], text=LOADS * count, strings=b"\0_main\0a\0b\0c\0", relocations=loads))
    (at / "main.rt").write_text(TABLES)
    build_driver(at, at / "main.rt", {"compiler/backend/macho": "macho", "compiler/pool": "pool"}, {"macho": at / "src/lib.rt"})
    refused = "the executable's symbols would take {0} bytes or more"
    expected = [f"{it} " + refused.format(it) for it in (299, 300)] + ["301 584 48"] + [f"{it} " + refused.format(it) for it in (319, 320)] + ["321 64 336"]
    most = 2**32
    larger = "the executable would take {} bytes or more, and it has to take fewer than 4294967296 (4 GiB)"
    expected += [f"{most - 2} 1 {most - 1}"] + [f"{at_} {bytes_} " + larger.format(at_ + bytes_) for at_, bytes_ in ((most - 2, 2), (most - 2, 3), (most, 0))]
    expected += ["65536 no object defines `_main`", "65537 the executable's name takes more than 65536 bytes"]
    expected += ["linked", "the executable would have 268435456 or more stubs or GOT slots, which take 2 GiB or more"]
    result = run([at / "driver", at / "2.o", at / "3.o"])
    if result.returncode or result.stdout.splitlines() != expected:
        faults.append(f"the late limits: exit {result.returncode}, {result.stdout!r} {result.stderr[:300]!r}")


def check_damaged(work):
    """Real objects, cut short or with a number changed: linked or refused, never a crash."""
    chance = random.Random(1)
    seeds = [it.read_bytes() for it in sorted(work.glob("*-O?/*.c.o"))]
    counts = {0: 0, 1: 0}
    for index in range(DAMAGED):
        data = bytearray(chance.choice(seeds))
        if chance.random() < 0.15:
            del data[chance.randrange(len(data)):]
        else:
            for _ in range(chance.choice([1, 1, 2, 3])):
                # Most numbers that matter are in the header and the commands.
                at = 4 * chance.randrange((min(800, len(data)) if chance.random() < 0.7 else len(data)) // 4 - 1)
                old = struct.unpack_from("<I", data, at)[0]
                new = chance.choice([0, 1, 2**32 - 1, 2**31, 2**31 - 1, old + 1, old - 1, old + 8, len(data), len(data) - 1, len(data) - old, chance.getrandbits(32), old ^ 1 << chance.randrange(32)])
                struct.pack_into("<I", data, at, new % 2**32)
        code, said, seconds, megabytes = link(work, bytes(data))
        if code not in (0, 1) or code == 1 and not said.startswith("error: ") or megabytes > MEGABYTES:
            (work / f"bad-{index}.o").write_bytes(data)
            faults.append(f"damaged object {index}: exit {code}, {megabytes} MB, {said.strip()[:200]!r}")
        else:
            counts[code] += 1
    print(f"{DAMAGED} damaged objects: {counts[1]} refused, {counts[0]} linked")
    if counts[0] == DAMAGED or counts[1] == 0:
        faults.append("no damaged object is refused")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="macho-link.", dir=sys.argv[1] if len(sys.argv) > 1 else None))
    build_driver(work)
    check_valid(work)
    check_control(work)
    check_warnings(work)
    check_bad(work)
    check_halves(work)
    check_sizes(work)
    check_table(work)
    check_damaged(work)
    for it in faults:
        print("FAULT", it)
    print(f"macho_link: {2 * len(VALID)} valid links, {len(WARNED)} for warnings and {len(BAD)} bad objects, {len(faults)} faults")
    sys.exit(bool(faults))
