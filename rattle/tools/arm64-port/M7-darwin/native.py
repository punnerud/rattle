# SPDX-License-Identifier: Apache-2.0
"""Check the real Mach-O system call wrappers, then exercise their ABI.

They are what `runtime/src/macos_arm64/pushed.rt` writes for the proved encoder. Each is compared in full with the words that the proof
gives (`--prove`, by AnTT), and with a frame that is written by hand below and assembled by clang."""
from pathlib import Path
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

rattle = here.parents[2]
runtime = rattle / "compiler/backend/runtime"
obj = Path(sys.argv[1])
code = section(obj.read_bytes())
calls = (runtime / "src/calls.rt").read_text()
symbols = subprocess.check_output(["nm", obj], text=True)
# The Mach-O writer's symbol_prefix puts "runtime." before a routine that starts with l, such as lseek.
addresses = {name: int(addr, 16) for addr, name in
             re.findall(r"^(\w+) [tT] (?:runtime\.)?(\w+)$", symbols, re.M)}
reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
branches = {int(a, 16) for a in re.findall(
    r"^([0-9a-f]+)\s+True\s+long\s+True\s+BR26\s+False\s+_rattle_linux_call$", reloc, re.M)}


def body(source, name):
    """What the function `name` of pushed.rt does, up to its closing brace."""
    found = re.findall(rf"^(?:pub )?fn {name}\(.*?^\{{\n(.*?)^\}}", source, re.M | re.S)
    if len(found) != 1:
        raise ValueError(f"pushed.rt has {len(found)} functions {name}")
    return found[0]


def proved_words():
    """The words of the frame's two halves, as terms of the proof. Which words there are and in which order is read
    from pushed.rt. A word's value is what `runtime/words` ensures of the function that makes it, for every argument."""
    pushed = (runtime / "src/macos_arm64/pushed.rt").read_text()
    values = {"FP": 29, "LR": 30, "SP": 31}
    for name, value in re.findall(r"^(?:pub )?const (\w+): \w+ = ([-+\w ]+);", pushed, re.M):
        try:
            values[name] = eval(value, {"__builtins__": {}}, values)
        except NameError:
            pass  # one that isn't a number of this file, and that a frame can't use
    ensured = {}
    for file in ("pairs.rt", "others.rt"):
        source = (runtime / "words/src" / file).read_text()
        for name, given, value in re.findall(
                r"^pub fn (\w+)\(([^)]*)\) -> Word\n(?:    requires .*\n)*    ensures \{ result ≡ (.*) \}\n\{", source, re.M):
            ensured[name] = re.findall(r"(\w+): (\w+)", given), value

    # A word without arguments is a constant. That RET_X16's is `ret x16` is `is_return_x16` in arm64/runtime_words.
    constants = {name: str(int(bits, 16)) for name, bits in re.findall(
        r"^pub const (\w+): Word = Word \{ bits: (0x[0-9A-F_]+) \};", (runtime / "words/src/others.rt").read_text(), re.M)}

    def term(name, given):
        parameters, value = ensured[name]
        numbers = [eval(it, {"__builtins__": {}}, values) for it in given.split(",")]
        if len(numbers) != len(parameters):
            raise ValueError(f"{name} takes {len(parameters)} arguments")
        for (parameter, kind), number in zip(parameters, numbers):
            shown = str(number)
            if kind == "i64":
                shown = f"(pos {number})" if number >= 0 else f"(negsuc {-number - 1})"
            value = re.sub(rf"\b{parameter}\b", shown, value)
        return value

    def words(name):
        found = []
        for line in body(pushed, name).splitlines():
            line = line.strip()
            put = re.fullmatch(r"w\.put\(runtime_words::(\w+)\((.*)\)\);", line)
            if put:
                found.append(term(*put.groups()))
            elif constant := re.fullmatch(r"w\.put\(runtime_words::(\w+)\);", line):
                found.append(constants[constant[1]])
            elif line == "put_return(w);":
                found += words("put_return")
            elif line and not line.startswith("//"):
                raise ValueError(f"{name} in pushed.rt has a line that isn't understood: {line}")
        return found

    return words("open_frame"), words("close_frame"), term


def prove(tmp):
    """Asks AnTT whether each word but the BL is the proof's. The BL is held to its relocation below."""
    opened, closed, term = proved_words()
    mounts = {"std": rattle.parent / "antt/lib", "native": rattle.parent / "antt/lib/native",
              "RattleIntegers": rattle / "logic/semantics/integers", "Rattle.runtime_words": tmp / "words"}
    mounts = {name: str(path.resolve()) for name, path in mounts.items()}
    project = lambda name, mounts: json.dumps({"name": name, "mounts": mounts, "native-extensions": ["nat", "char", "string"]})
    src = tmp / "src"
    src.mkdir()
    (tmp / "antt-project.json").write_text(project("A64DarwinWords", mounts))
    # The proof's own files, as a library of their own.
    (tmp / "words/src/specs").mkdir(parents=True)
    for file in ("Pairs.antt", "Others.antt"):
        shutil.copy(runtime / "words/specs" / file, tmp / "words/src/specs")
    (tmp / "words/src/Lib.antt").write_text("pub mod specs\n")
    (tmp / "words/src/specs.antt").write_text("pub mod Others\npub mod Pairs\n")
    (tmp / "words/antt-project.json").write_text(project("RuntimeWords", {**mounts, "Rattle.runtime_words": "."}))
    text = """from Prim.Native.Nat use ◌+◌, ◌*◌, ◌/◌, ◌^◌
from RattleIntegers.Integer use negsuc, pos
from std.List use [], ◌∷◌
from std.Path use refl, ◌≡◌
use Rattle.runtime_words.specs.Others as forms
use Rattle.runtime_words.specs.Pairs as pairs
"""
    for i, (name, words, branch) in enumerate(wrappers):
        n, mask = specs[name]
        expected = opened + [term("mov_w", f"{r}, {r}") for r in range(6) if mask & (1 << r)] + [term("movz", f"6, {n}, 0")]
        if len(expected) != branch or len(words) != branch + 1 + len(closed):
            raise ValueError(f"{name}: the proof has another number of words")
        actual = words[:branch] + words[branch + 1:]
        text += f"""
-- {name}
pub actual-{i} : [ {", ".join(expected + closed)} ] ≡ [ {", ".join(map(str, actual))} ]
actual-{i} = refl
"""
    (src / "Lib.antt").write_text(text)
    subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", src], check=True)
    print(f"The {len(wrappers)} wrappers have the proof's words")


# Written by hand from the frame's description, and not read from pushed.rt.
def frame(load):
    op = "ldp" if load else "stp"
    pairs = ["x2,x3", "x19,x5", "x6,x7", "x8,x9", "x12,x13", "x14,x15"]
    result = [f"{op} {pair},[x4,#{-224 + 16 * i}]" for i, pair in enumerate(pairs)]
    return result + [f"{op} q{i},q{i+1},[x4,#{-128 + i * 16}]" for i in range(0, 8, 2)]


reference = []
actual = bytearray()
wrappers = []
specs = {}
for name, n, mask in re.findall(r'\("([\w]+)", (\d+), (\d+)\)', calls):
    if name == "exit_group":  # hosted's: a branch that doesn't return, so no wrapper
        continue
    start = addresses[name]
    narrow = [i for i in range(6) if int(mask) & (1 << i)]
    branch = 17 + len(narrow)
    if start + 4 * branch not in branches:
        raise ValueError(f"{name}: missing BR26 relocation")
    branches.remove(start + 4 * branch)
    words = list(struct.unpack_from(f"<{branch + 14}I", code, start))
    if words[branch] != 0x94000000:
        raise ValueError(f"{name}: the call isn't a BL that the linker fills in")
    reference += frame(False) + ["mov x19,x4", "mov x3,x1", "mov x0,x7", "mov x1,x6", "mov x4,x8", "mov x5,x9"]
    reference += [f"mov w{i},w{i}" for i in narrow]
    reference += [f"movz x6,#{n}", ".long 0x94000000", "mov x4,x19"] + frame(True)
    reference += ["ldr x16,[x4],#8", "ret x16"]
    actual.extend(code[start:start + 4 * len(words)])
    specs[name] = int(n), int(mask)
    wrappers.append((name, words, branch))

if branches or not wrappers:
    raise ValueError(f"unmatched native call relocations: {len(branches)}")
with tempfile.TemporaryDirectory() as tmp:
    if "--prove" in sys.argv[2:]:
        prove(Path(tmp))
    target = Path(tmp) / "check.o"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", target],
                   input=".text\n"+"\n".join(reference)+"\n", text=True, check=True)
    if section(target.read_bytes()) != actual:
        raise ValueError("native frame bytes differ from clang")
    print(f"Matched {len(wrappers)} native call wrappers and BR26 relocations")
    # Replay checked bytes, replacing only the unresolved BL with a hostile callee. x4 is the encoder's stack, apart from sp.
    saved = (2, 3, 5, 6, 7, 8, 9, 12, 13, 14, 15, 19)
    seed = lambda i: [f"mov x{i},#{i+11}", f"movk x{i},#0x5a5a,lsl #48"]
    same = lambda i: ["mov x16,#%d" % (i+11), "movk x16,#0x5a5a,lsl #48", f"cmp x{i},x16", "b.ne Lfail"]
    asm = [".text", ".globl _main", "_main:", "stp x29,x30,[sp,#-32]!", "str x19,[sp,#16]", "mov x29,sp",
           "sub sp,sp,#1024", "add x4,sp,#768"]
    asm += [line for i in (1, *saved) for line in seed(i)] + [f"movi v{i}.16b,#{i+21}" for i in range(8)]
    called = []
    for i, (name, words, branch) in enumerate(wrappers):
        number, mask = specs[name]
        # A call of the encoder pushes the return address at x4 and jumps.
        asm += [f"adr x16,Lback{i}", "str x16,[x4,#-8]!", f"b Lwrap{i}", f"Lback{i}:", "bl Lcheck"]
        asm += seed(1)
        called.append(f"Lwrap{i}:")
        called += [f"bl Lcallee{i}" if j == branch else f".long {w}" for j, w in enumerate(words)]
        # MIR's arguments are in x7, x6, x2, x1, x8 and x9. A narrow one comes with its upper half cleared.
        called += [f"Lcallee{i}:", "mov x17,#99", "mov x9,sp", "tst x9,#15", "csel x17,x17,xzr,eq"]
        for to, source in enumerate((7, 6, 2, 1, 8, 9)):
            called += [f"mov x9,#{source+11}"] + ([] if mask & (1 << to) else ["movk x9,#0x5a5a,lsl #48"])
            called += [f"cmp x{to},x9", "csel x17,x17,xzr,eq"]
        called += [f"mov x9,#{number}", "cmp x6,x9", "csel x17,x17,xzr,eq", "b Lclobber"]
    asm += ["mov w0,#0", "b Lend", "Lfail:", "mov w0,#1", "Lend:", "mov sp,x29", "ldr x19,[sp,#16]",
            "ldp x29,x30,[sp],#32", "ret", "Lcheck:", "mov x16,sp", "add x17,x16,#1024", "cmp x17,x29", "b.ne Lfail",
            "add x17,x16,#768", "cmp x4,x17", "b.ne Lfail", "cmp x0,#99", "b.ne Lfail"]
    asm += [line for i in saved for line in same(i)]
    for i in range(8):
        asm += [f"movi v16.16b,#{i+21}", f"cmeq v16.16b,v16.16b,v{i}.16b",
                "uminv b16,v16.16b", "umov w16,v16.b[0]", "cmp w16,#255", "b.ne Lfail"]
    asm += ["ret", "Lclobber:"] + [f"mov x{i},#0" for i in range(1, 17)]
    asm += [f"movi v{i}.16b,#0" for i in (*range(8), *range(16, 32))]
    asm += [f"stp q0,q0,[sp,#{-32 * i}]" for i in range(1, 9)] + ["mov x0,x17", "mov x17,#0", "ret"]
    exe = Path(tmp) / "abi"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-", "-o", exe],
                   input="\n".join(asm + called)+"\n", text=True, check=True)
    subprocess.run([exe], timeout=10, check=True)
    print("Gave C its six arguments and the number, returned x0, and kept x2-x9, x12-x15, x19, q0-q7, FP and SP")
