# SPDX-License-Identifier: Apache-2.0
"""Route Quick's flat instructions to the ARM64 assembler in a build archive."""
from pathlib import Path
import re
import sys

tree = Path(sys.argv[1]).resolve() / "tree"
if (tree / ".git").exists() or not (tree / "rattle/tools/release/build-native.sh").is_file():
    raise SystemExit("expected a fresh native build archive")
src = tree / "rattle/compiler/backend/codegen/quick/src"
enc = src / "encode.rt"
text = enc.read_text()
for old, new in [
    ("        let is_used = self.is_used(label);", """        self.target_word(label, false, condition);
        let is_used = self.is_used(label);"""),
    ("        aim(&mut self.labels, label, here);", """        self.target_word(label, true, ALWAYS);
        aim(&mut self.labels, label, here);"""),
    ("pub struct Encoder {", "pub struct Encoder {\n    native: assembler::Assembler,\n    declined: bool,\n    pub(crate) reason: &'static str,\n    returned: bool,\n    floating: bool,\n    framed: bool,\n    compared: bool,\n    limit: Option<assembler::Unbound>,\n    open: usize,\n    targets: Vec<Option<Target>>,"),
    ("            bytes: Vec::new(),", """            native: assembler::Assembler::new_compact(),
            declined: false,
            reason: "code exceeds assembler limits",
            returned: false,
            floating: false,
            framed: false,
            compared: false,
            limit: None,
            targets: Vec::new(),
            open: 0,
            bytes: Vec::new(),"""),
    ("        self.bytes.clear();", """        self.native.clear();
        self.declined = false;
        self.reason = "code exceeds assembler limits";
        self.returned = false;
        self.floating = false;
        self.framed = false;
        self.compared = false;
        self.limit = None;
        self.open = 0;
        self.targets.clear();
        self.bytes.clear();"""),
]:
    if text.count(old) != 1:
        raise ValueError(old)
    text = text.replace(old, new)
start = text.index("        let count = self.jumps.len();", text.index("    pub fn finish<"))
end = text.index("\n    }", start)
text = text[:start] + """        if !self.returned { self.decline("no native return"); }
        if self.open != 0 { self.decline("unbound branch target"); }
        if self.references.len() != 0 { self.decline("unhandled reference"); }
        if self.declined {
            return None;
        }
        self.overflow_native();
        match self.native.finish() {
            Ok(code) => Some(code),
            Err(_) => None,
        }""" + text[end:]
enc.write_text(text + "".join(Path(__file__).with_name(name).read_text()
                              for name in ("leaf.rt", "frame.rt", "scalar.rt", "neon.rt")))

# ARM64 BL leaves LR in a register. Replace the x86 pushes and implicit
# return-address slot as a unit, including the incoming argument calculation.
frame = src / "emit/frame.rt"
body = frame.read_text()
for name, replacement in [
    ("prologue", """    let size = e.out.enter_native(e.a.used, e.a.frame_size, !e.a.calls.is_empty());
    e.frame = Frame { size, checks_late: false };"""),
    ("epilogue", """    e.out.leave_native(e.a.used, e.frame.size);
    control::ret(e.out);"""),
]:
    begin = body.index("\n{\n", body.index("fn " + name + "<")) + 3
    end = body.index("\n}", begin)
    body = body[:begin] + replacement + body[end:]
frame.write_text(body)
moves = src / "emit/moves.rt"
source = moves.read_text()
old = "let above = e.frame.size + 8 + pushed(e.a.used);"
if source.count(old) != 1:
    raise ValueError("review incoming stack offsets")
moves.write_text(source.replace(old, "let above = e.frame.size;"))

# Leave the emitter's label accounting intact. Unknown operations decline the
# entire function. No bytes from the x86 encoder can reach the returned Code.
supported = {
    ("floats", "to_float"): "out.quick_to_float(width, to, from);",
    ("floats", "to_integer"): "out.quick_to_integer(width, to, from);",
    ("floats", "add_product"): "out.quick_fma(false, width, to, left, right);",
    ("floats", "add_products"): "out.quick_fma(true, width, to, left, right);",
    ("vectors", "shift"): "out.shift_lanes(operator, width, to, from, count);",
    ("vectors", "signs"): "out.lane_signs(width, to, from);",
    ("vectors", "shuffle"): "out.native.quick_shuffle(super::fp_reg(to), super::fp_reg(from), order);",
    ("control", "trap"): "out.native.emit(assembler::Instruction::Ud2); out.returned = true;",
    ("control", "jump_to_symbol"): "out.terminal_symbol(symbol);",
    ("control", "enter_table"): "out.compared = false; out.native.quick_table();",
    ("control", "pause"): "out.native.emit(assembler::Instruction::Pause);",
    ("words", "count"): "out.count_word(which, width, to, from);",
    ("words", "swap_bytes"): "out.reverse_word(width, own);",
    ("vectors", "lanes"): "out.vector_lanes(code, width, to, from);",
    ("vectors", "spread"): "out.native.quick_spread(width, super::fp_reg(to), bits);",
    ("floats", "load_vector"): "out.vector_access(true, to, from);",
    ("floats", "store_vector"): "out.vector_access(false, from, to);",
    ("floats", "to_xmm"): "out.fp_bits(true, width, to, from);",
    ("floats", "from_xmm"): "out.fp_bits(false, width, from, to);",
    ("floats", "load_float"): "out.fp_memory(true, width, super::fp_reg(to), from);",
    ("floats", "store_float"): "out.fp_memory(false, width, super::fp_reg(from), to);",
    ("floats", "clear_float"): "out.native.quick_clear(super::fp_reg(to));",
    ("floats", "move_float"): "out.native.quick_vector_copy(super::fp_reg(to), super::fp_reg(from));",
    ("floats", "on_floats"): "out.fp_op(opcode, width, to, to, from);",
    ("floats", "of_floats"): "out.fp_op(opcode, width, to, left, right);",
    ("floats", "round"): "out.fp_round(way, width, own);",
    ("floats", "compare_floats"): "out.fp_compare(width, left, right);",
    ("control", "call_symbol"): "out.native_call(Some(symbol));",
    ("control", "call_pointer"): "out.native_call(None);",
    ("control", "call_descriptor"): "out.call_via_descriptor();",
    ("control", "address_of"): "out.symbol_address(to, symbol);",
    ("words", "store_constant"): "out.store_literal(width, to, word);",
    ("words", "exchange"): "out.swap_registers(first, second);",
    ("control", "ret"): "out.native.emit(assembler::Instruction::Ret); out.returned = true;",
    ("words", "constant"): "out.literal(to, word);",
    ("words", "test"): "out.test_word(width, own);",
    ("words", "set_byte"): "out.set_word(condition, to);",
    ("words", "move_if"): "out.select_word(condition, to, from);",
    ("words", "move_unless_below"): "out.select_word(3, to, from);",
    ("words", "store"): "out.access_word(false, width, to, from);",
    ("words", "mov"): "out.copy_word(width, to, from);",
    ("words", "lea"): "out.address_word(width, to, from);",
    ("words", "shift"): "out.shift_word(operator, width, own, count);",
    ("words", "shift_by"): "out.variable_shift(operator, width, to, from, count);",
    ("words", "multiply_by"): "out.product_by(width, to, from, word);",
    ("words", "multiply"): "out.product(width, to, from);",
    ("words", "wide"): "out.wide_word(operator, width, from);",
    ("words", "release"): "out.atomic_word(flat_ir::ATOMIC_STORE, width, to, from);",
    ("words", "sync"): "out.atomic_word(which, width, word, own);",
    ("words", "spread_sign"): "out.native.emit(assembler::Instruction::Cqo);",
    ("words", "extend"): "out.extend_word(to, from, width, is_signed);",
    ("words", "alu"): "out.binary(operator, width, to, from);",
    ("words", "immediate"): "out.immediate_word(operator, width, to, word);",
}
seen = set()
for module in ("control", "words", "floats", "vectors"):
    file = src / "encode" / (module + ".rt")
    source = file.read_text()
    def lower(match):
        key = (module, match[2])
        seen.add(key)
        body = supported.get(key, f'out.decline("unsupported {module}.{match[2]}");')
        return match[1] + "\n    out.bytes.push(0);\n    " + body + "\n}"
    result = re.sub(r"^(pub fn (\w+)<level l>\(out: &mut Encoder.*?^\{).*?^\}", lower, source, flags=re.M | re.S)
    file.write_text(result)
if len(seen) != 56 or not supported.keys() <= seen:
    raise ValueError("review Quick encoder entry points")

asm = tree / "rattle/compiler/backend/arm64/assembler/src"
with (asm / "assembler.rt").open("a") as out:
    out.write(Path(__file__).with_name("indexed.rt").read_text())
encoding = asm / "encode.rt"
body = encoding.read_text()
if body.count("\nfn add_offset(") != 1:
    raise ValueError("review ARM64 offset lowering")
encoding.write_text(body.replace("\nfn add_offset(", "\npub(crate) fn add_offset("))

# RBP maps to x29, which must remain the frame pointer throughout a call.
allocation = src / "allocate.rt"
body = allocation.read_text()
old = "pub const KEPT_WORDS: u32 = 0b11_0000_0010_1000;"
if body.count(old) != 1:
    raise ValueError("review Quick register allocation")
allocation.write_text(body.replace(old, old.replace("0010_1000", "0000_1000")))

# The ABI passes floats in v0-v7. Keep v8-v15 available to the caller.
instruction = asm / "instruction.rt"
body = instruction.read_text()
anchor = "    Xmm7 = 7,"
if body.count(anchor) != 1:
    raise ValueError("review Quick floating-point register map")
extra = "".join(f"\n    Xmm{i} = {i+8}," for i in range(8, 16))
instruction.write_text(body.replace(anchor, anchor + extra + "\n    Temporary = 24,"))

# Preserve the first unsupported operation for --notes. Earlier phases still
# report their own reasons even if the recycled encoder previously declined.
lib = src / "lib.rt"
body = lib.read_text()
old = "        self.reached.cause(self.reader.l.is_supported)"
if body.count(old) != 1:
    raise ValueError("review Quick diagnostics")
lib.write_text(body.replace(old, """        if let Reached::Encoding = self.reached {
            return Cause { pass: "ARM64 Quick", reason: self.encoder.reason };
        }
""" + old))

# Only Divide has a zero/sign-extended dividend. DivideLong must retain
# the separate high word, so never route generic wide opcode 6 to UDIV.
division = src / "emit/words.rt"
body = division.read_text()
ordinary = "words::wide(out, (op.x & SIGNED) + 6, op.width, direct(R11));"
if body.count(ordinary) != 1 or body.count("words::spread_sign(out);") != 1:
    raise ValueError("review Quick dividend preparation")
division.write_text(body.replace(ordinary, "words::ordinary_divide(out, op.width, op.x & SIGNED != 0);"))
with (src / "encode/words.rt").open("a") as out:
    out.write("""
pub fn ordinary_divide(out: &mut Encoder, width: u8, signed: bool) {
    out.bytes.push(0);
    out.compared = false;
    if width == 8 {
        let divisor = assembler::Register::R11;
        out.native.emit(if signed {
            assembler::Instruction::Idiv(divisor)
        } else {
            assembler::Instruction::Div(divisor)
        });
    } else {
        if width == 4 {
            out.native.quick_divide32(signed);
            return;
        }
        out.decline("unsupported division width");
    }
}
""")

# A release store has an entry point of its own, which is STLR here. A plain store must never stand in for it.
body = (src / "emit/accesses.rt").read_text()
if body.count("ATOMIC_STORE => words::release(out, op.width, word, RAX),") != 1 or "words::store(" in body:
    raise ValueError("review Quick atomic stores")

# Keep the unsigned clamp, but leave the entry number unscaled. ARM64
# branches occupy four bytes and quick_table scales the index itself.
scaling = src / "emit/scaling.rt"
body = scaling.read_text()
scale = """    let five_times = Rm {
        base: RAX,
        index: RAX,
        scale: 2,
        offset: 0,
    };
    words::lea(out, 8, RAX, five_times);
"""
if body.count(scale) != 1 or (src / "emit/tables.rt").read_text().count("    scale(out);\n") != 1:
    raise ValueError("review Quick jump table stride")
scaling.write_text(body.replace(scale, "    let _ = out;\n"))

# The native prologue never emits individual x86 register pushes.
body = frame.read_text()
adjust = "    move_rsp(e.out, ADD, pushed(e.a.used));"
if body.count(adjust) != 1:
    raise ValueError("review Quick terminal calls")
frame.write_text(body.replace(adjust, ""))

# FloatToInt needs a scratch distinct from v16 (live) and v24 (memory input).
machine = asm / "machine.rt"
body = machine.read_text()
temp = "const FLOAT_TEMP: u32 = 16;"
if body.count(temp) != 1:
    raise ValueError("review ARM64 conversion scratch")
machine.write_text(body.replace(temp, "const FLOAT_TEMP: u32 = 25;"))

# Compile the fixed packed sequences once, during the opt-in archive build.
# The installed compiler needs neither Python nor clang to emit them.
sys.dont_write_bytecode = True
from packed import generate
with enc.open("a") as out:
    out.write(generate())

if "const ADD_WITH_CARRY: u8 = 2;" not in (src / "emit/choosing.rt").read_text():
    raise ValueError("review Quick carry opcode")
