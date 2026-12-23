# SPDX-License-Identifier: Apache-2.0
"""Check the real Mach-O system call wrappers, then exercise their ABI."""
from pathlib import Path
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

obj = Path(sys.argv[1])
code = section(obj.read_bytes())
calls = (here / "../../../compiler/backend/runtime/src/calls.rt").read_text()
symbols = subprocess.check_output(["nm", obj], text=True)
# The Mach-O writer's symbol_prefix puts "runtime." before a routine that starts with l, such as lseek.
addresses = {name: int(addr, 16) for addr, name in
             re.findall(r"^(\w+) [tT] (?:runtime\.)?(\w+)$", symbols, re.M)}
reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
branches = {int(a, 16) for a in re.findall(
    r"^([0-9a-f]+)\s+True\s+long\s+True\s+BR26\s+False\s+_rattle_linux_call$", reloc, re.M)}
# Ask AnTT to check the actual instruction bytes for the pieces shared
# with the bootstrap. Each fragment is position independent. The direct BL
# and additional saves are checked separately, never erased in execution.
def prove(tmp):
    project = json.loads((here / "antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k,v in project["mounts"].items()}
    (tmp / "antt-project.json").write_text(json.dumps(project))
    src = tmp / "src"
    src.mkdir()
    text = """from RattleMiniA64.Runtime use assembled, moves_low, enters, leaves, movz, moves
from RattleMiniA64.A64.Instructions use X0, X1, X2, X3, X4, X5, X6
from std.List use [], ◌∷◌, ◌++◌
from std.Option use some
from std.Path use refl, ◌≡◌
"""
    for i, (name, words, branch) in enumerate(wrappers):
        n, mask = specs[name]
        k = branch - 10
        fragment = words[:k+2] + words[branch-1:branch] + words[branch+1:branch+2] + words[-2:]
        data = list(struct.pack(f"<{len(fragment)}I", *fragment))
        args = "".join(f"moves_low X{r} X{r} ∷ " for r in range(6) if mask & (1 << r))
        text += f"""
-- {name}
pub actual-{i} : assembled ({args}(enters 192 ++ (movz X6 {n} ∷ moves X6 X0 ∷ leaves 192)))
    ≡ some (record {{ bytes = [ {", ".join(map(str, data))} ]; relocations = [] }})
unfolding RattleMiniA64.Runtime.encoded RattleMiniA64.A64.Encoding.encode RattleMiniA64.A64.Encoding.pair_bits Rattle.object.specs.Code.little_endian
actual-{i} = refl
"""
    (src/"Lib.antt").write_text(text)
    subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", src], check=True)


# The native frame is larger than the bootstrap frame. Compare against clang
# independently, retaining the narrowed arguments and result convention.
def frame(load):
    op = "ldp" if load else "stp"
    result = [f"{op} x0,x1,[sp,#16]", f"{op} x2,x4,[sp,#32]",
              ("ldr" if load else "str") + " x5,[sp,#48]"]
    return result + [f"{op} q{i},q{i+1},[sp,#{64+i*16}]" for i in range(0,8,2)]

reference = []
actual = bytearray()
wrappers = []
specs = {}
for name, n, mask in re.findall(r'\("([\w]+)", (\d+), (\d+)\)', calls):
    if name == "exit_group":  # terminal branch, no returning wrapper
        continue
    start = addresses[name]
    narrow = [i for i in range(6) if int(mask) & (1 << i)]
    offset = start + 4 * (len(narrow) + 10)
    if offset not in branches:
        raise ValueError(f"{name}: missing BR26 relocation")
    branches.remove(offset)
    words = list(struct.unpack_from(f"<{21+len(narrow)}I", code, start))
    if words[len(narrow)+9:len(narrow)+12] != [0xD2800000+32*int(n)+6, 0x94000000, 0xAA0003E6]:
        raise ValueError(f"{name}: wrong number, call or result")
    reference += [f"mov w{i},w{i}" for i in narrow]
    reference += ["stp x29,x30,[sp,#-192]!", "mov x29,sp"] + frame(False)
    reference += [f"movz x6,#{n}", ".long 0x94000000", "mov x6,x0"] + frame(True)
    reference += ["ldp x29,x30,[sp],#192", "ret"]
    actual.extend(code[start:start+4*len(words)])
    specs[name] = int(n), int(mask)
    wrappers.append((name, words, len(narrow)+10))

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
    # Replay checked bytes, replacing only the unresolved BL with a hostile callee.
    asm = [".text", ".globl _main", "_main:", "stp x29,x30,[sp,#-16]!", "mov x29,sp"]
    body = []
    for i, (_, words, branch) in enumerate(wrappers):
        asm.append(f"bl Lwrap{i}")
        asm.append("bl Lcheck")
        body.append(f"Lwrap{i}:")
        body.extend("bl Lclobber" if j == branch else f".long {w}" for j,w in enumerate(words))
    regs = (0, 1, 2, 4, 5)
    seed = [f"mov x{i},#{i+11}" for i in regs]
    seed += [f"movi v{i}.16b,#{i+21}" for i in range(8)]
    asm[4:4] = seed
    asm += ["mov w0,#0", "b Lend", "Lfail:", "mov w0,#1", "Lend:",
            "ldp x29,x30,[sp],#16", "ret", "Lcheck:", "mov x9,sp",
            "cmp x9,x29", "b.ne Lfail", "cmp x6,#99", "b.ne Lfail"]
    for i in regs:
        asm += [f"cmp x{i},#{i+11}", "b.ne Lfail"]
    for i in range(8):
        asm += [f"movi v16.16b,#{i+21}", f"cmeq v16.16b,v16.16b,v{i}.16b",
                "uminv b16,v16.16b", "umov w9,v16.b[0]", "cmp w9,#255", "b.ne Lfail"]
    asm += ["ret", "Lclobber:", "mov x9,sp", "tst x9,#15", "cset x9,eq"]
    asm += [f"mov x{i},#0" for i in range(1,7)]
    asm += [f"movi v{i}.16b,#0" for i in range(8)]
    asm += ["mov x0,#99", "mul x0,x0,x9", "ret"]
    exe = Path(tmp) / "abi"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-", "-o", exe],
                   input="\n".join(asm + body)+"\n", text=True, check=True)
    subprocess.run([exe], timeout=10, check=True)
    print("Preserved x0-x2, x4-x5, q0-q7, FP and SP, returned x6 with aligned calls")
