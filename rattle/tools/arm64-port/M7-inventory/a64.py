# SPDX-License-Identifier: Apache-2.0
"""Decodes A64 words: decode(word) is (form, text), or None for a word that isn't known here.

`check` has llvm-mc assemble `text`, which must give the word back. `form` leaves out
the numbers of registers and the values of constants, but keeps what can change a proof: the width, the addressing mode, a
shift, and where register 31 is SP. It is written after Arm's encoding tables, not after the model in
compiler/backend/arm64/model, so the two can disagree."""
import subprocess

CONDS = "eq ne hs lo mi pl vs vc hi ls ge lt gt le al nv".split()
SHIFTS = "lsl lsr asr ror".split()
EXTENDS = "uxtb uxth uxtw uxtx sxtb sxth sxtw sxtx".split()


def bits(w, low, count): return w >> low & (1 << count) - 1
def signed(v, count): return v - (1 << count) if v >> count - 1 else v
def x(n): return "xzr" if n == 31 else f"x{n}"
def w_(n): return "wzr" if n == 31 else f"w{n}"
def r(wide, n): return x(n) if wide else w_(n)
def rsp(wide, n): return ("sp" if wide else "wsp") if n == 31 else r(wide, n)
def W(wide): return "X" if wide else "W"


def mask_of(wide, n, immr, imms):
    size = 64 if n else next((s for s, top in ((32, 32), (16, 48), (8, 56), (4, 60), (2, 62)) if imms < top), 0)
    if not size or (n and not wide): return None
    ones, turn = imms % size + 1, immr % size
    if ones == size: return None
    run = (1 << ones) - 1
    turned = run >> turn | (run & (1 << turn) - 1) << size - turn
    return sum(turned << at for at in range(0, 64 if wide else 32, size))


def immediate(w, d, n, wide):
    op = bits(w, 23, 3)
    if op in (0, 1):  # ADR, ADRP
        value = signed(bits(w, 5, 19) << 2 | bits(w, 29, 2), 21)
        if w >> 31: return "ADRP X, page", f"adrp {x(d)}, #{value * 4096}"
        return "ADR X, label", f"adr {x(d)}, #{value}"
    if op == 2:
        sub, sets, sh, value = bits(w, 30, 1), bits(w, 29, 1), bits(w, 22, 1), bits(w, 10, 12)
        name = ("sub" if sub else "add") + "s" * sets
        form = f"{name.upper()} {W(wide)}, {W(wide)}, #imm12"
        if n == 31 or d == 31 and not sets: form += " (SP)"
        if sh: form += ", LSL #12"
        return form, f"{name} {r(wide, d) if sets else rsp(wide, d)}, {rsp(wide, n)}, #{value}" + ", lsl #12" * sh
    if op == 4:
        value = mask_of(wide, bits(w, 22, 1), bits(w, 16, 6), bits(w, 10, 6))
        if value is None: return None
        name = ("and", "orr", "eor", "ands")[bits(w, 29, 2)]
        form = f"{name.upper()} {W(wide)}, {W(wide)}, #mask" + (" (SP)" if d == 31 and name != "ands" else "")
        return form, f"{name} {r(wide, d) if name == 'ands' else rsp(wide, d)}, {r(wide, n)}, #{value:#x}"
    if op == 5:
        opc, hw = bits(w, 29, 2), bits(w, 21, 2)
        if opc == 1 or hw > 1 and not wide: return None
        name = {0: "movn", 2: "movz", 3: "movk"}[opc]
        return f"{name.upper()} {W(wide)}, #imm16", f"{name} {r(wide, d)}, #{bits(w, 5, 16)}" + (f", lsl #{hw * 16}" if hw else "")
    if op == 3: return None
    immr, imms = bits(w, 16, 6), bits(w, 10, 6)
    top = 63 if wide else 31
    if bits(w, 22, 1) != wide or max(immr if op == 6 else 0, imms) > top: return None
    if op == 6:
        opc = bits(w, 29, 2)
        if opc == 3: return None
        name = ("sbfm", "bfm", "ubfm")[opc]
        if name == "bfm": kind = "insert at 0" if immr == 0 else "insert"
        elif immr == 0: kind = "low bits"
        elif imms == top: kind = "ASR" if name == "sbfm" else "LSR"
        elif name == "ubfm" and imms + 1 == immr: kind = "LSL"
        else: kind = "field"
        return f"{name.upper()} {W(wide)}, {W(wide)} ({kind})", f"{name} {r(wide, d)}, {r(wide, n)}, #{immr}, #{imms}"
    if bits(w, 29, 2) or bits(w, 21, 1): return None
    m = bits(w, 16, 5)
    return (f"EXTR {W(wide)}, {W(wide)}, {W(wide)}, #lsb" + (" (ROR)" if m == n else ""),
            f"extr {r(wide, d)}, {r(wide, n)}, {r(wide, m)}, #{imms}")


def register(w, d, n, wide):
    m, amount, X = bits(w, 16, 5), bits(w, 10, 6), W(wide)
    three = f"{r(wide, d)}, {r(wide, n)}, {r(wide, m)}"
    if bits(w, 24, 5) == 0b01010:
        flips, opc, shift = bits(w, 21, 1), bits(w, 29, 2), bits(w, 22, 2)
        if amount > 31 and not wide: return None
        name = (("and", "bic"), ("orr", "orn"), ("eor", "eon"), ("ands", "bics"))[opc][flips]
        form = f"{name.upper()} {X}, {X + 'ZR' if n == 31 and name in ('orr', 'orn') else X}, {X}"
        return form + (f", {SHIFTS[shift].upper()} #n" if amount or shift else ""), \
            f"{name} {three}" + (f", {SHIFTS[shift]} #{amount}" if amount or shift else "")
    if bits(w, 24, 5) == 0b01011:
        sub, sets = bits(w, 30, 1), bits(w, 29, 1)
        name = ("sub" if sub else "add") + "s" * sets
        if bits(w, 21, 1) == 0:
            shift = bits(w, 22, 2)
            if shift == 3 or amount > 31 and not wide: return None
            return f"{name.upper()} {X}, {X}, {X}" + (f", {SHIFTS[shift].upper()} #n" if amount or shift else ""), \
                f"{name} {three}" + (f", {SHIFTS[shift]} #{amount}" if amount or shift else "")
        option, by = bits(w, 13, 3), bits(w, 10, 3)
        if bits(w, 22, 2) or by > 4: return None
        sp = " (SP)" if n == 31 or d == 31 and not sets else ""
        small = x if wide and option % 4 == 3 else w_
        return (f"{name.upper()} {X}, {X}, {'X' if wide and option % 4 == 3 else 'W'}, {EXTENDS[option].upper()}" + (" #n" if by else "") + sp,
                f"{name} {r(wide, d) if sets else rsp(wide, d)}, {rsp(wide, n)}, {small(m)}, {EXTENDS[option]}" + (f" #{by}" if by else ""))
    top = bits(w, 21, 8)
    if top == 0b11010000 and amount == 0:
        name = ("sbc" if bits(w, 30, 1) else "adc") + "s" * bits(w, 29, 1)
        return f"{name.upper()} {X}, {X}, {X}", f"{name} {three}"
    if top == 0b11010000 and bits(w, 29, 3) == 5 and bits(w, 10, 5) == 1 and not bits(w, 4, 1):
        return "RMIF X, #shift, #mask", f"rmif {x(n)}, #{bits(w, 15, 6)}, #{bits(w, 0, 4)}"
    if top == 0b11010010 and bits(w, 29, 1) and not bits(w, 10, 1) and not bits(w, 4, 1):
        name, by = "ccmp" if bits(w, 30, 1) else "ccmn", bits(w, 11, 1)
        return (f"{name.upper()} {X}, {'#imm5' if by else X}, #nzcv, cond",
                f"{name} {r(wide, n)}, {f'#{m}' if by else r(wide, m)}, #{bits(w, 0, 4)}, {CONDS[bits(w, 12, 4)]}")
    if top == 0b11010100 and not bits(w, 29, 1) and not bits(w, 11, 1):
        name = (("csel", "csinc"), ("csinv", "csneg"))[bits(w, 30, 1)][bits(w, 10, 1)]
        return f"{name.upper()} {X}, {X}, {X}, cond", f"{name} {three}, {CONDS[bits(w, 12, 4)]}"
    if top == 0b11010110 and not bits(w, 29, 1):
        if bits(w, 30, 1):
            name = {0: "rbit", 1: "rev16", 2: "rev32" if wide else "rev", 3: "rev", 4: "clz", 5: "cls"}.get(amount)
            if m or name is None or amount == 3 and not wide: return None
            return f"{name.upper()} {X}, {X}", f"{name} {r(wide, d)}, {r(wide, n)}"
        name = {2: "udiv", 3: "sdiv", 8: "lslv", 9: "lsrv", 10: "asrv", 11: "rorv"}.get(amount)
        return name and (f"{name.upper()} {X}, {X}, {X}", f"{name} {three}")
    if bits(w, 24, 5) == 0b11011 and not bits(w, 29, 2):
        op, o0, a = bits(w, 21, 3), bits(w, 15, 1), bits(w, 10, 5)
        if op == 0:
            name = "msub" if o0 else "madd"
            return f"{name.upper()} {X}, {X}, {X}, " + (X + "ZR" if a == 31 else X), f"{name} {three}, {r(wide, a)}"
        if not wide: return None
        if op in (1, 5):
            name = ("s" if op == 1 else "u") + ("msubl" if o0 else "maddl")
            return f"{name.upper()} X, W, W, " + ("XZR" if a == 31 else "X"), f"{name} {x(d)}, {w_(n)}, {w_(m)}, {x(a)}"
        if op in (2, 6) and not o0 and a == 31:
            name = "smulh" if op == 2 else "umulh"
            return f"{name.upper()} X, X, X", f"{name} {three}"
    return None


def branches(w, d, n, wide):
    if bits(w, 26, 5) == 5:
        name = "bl" if wide else "b"
        return f"{name.upper()} label", f"{name} #{signed(bits(w, 0, 26), 26) * 4}"
    if bits(w, 25, 6) == 0b011010:
        name = "cbnz" if bits(w, 24, 1) else "cbz"
        return f"{name.upper()} {W(wide)}, label", f"{name} {r(wide, d)}, #{signed(bits(w, 5, 19), 19) * 4}"
    if bits(w, 25, 6) == 0b011011:
        name, at = "tbnz" if bits(w, 24, 1) else "tbz", bits(w, 31, 1) << 5 | bits(w, 19, 5)
        return f"{name.upper()} {W(wide)}, #bit, label", f"{name} {r(wide, d)}, #{at}, #{signed(bits(w, 5, 14), 14) * 4}"
    if bits(w, 24, 8) == 0x54 and not bits(w, 4, 1): return "B.cond label", f"b.{CONDS[w & 15]} #{signed(bits(w, 5, 19), 19) * 4}"
    if bits(w, 25, 7) == 0b1101011 and bits(w, 10, 11) == 0b11111000000 and not d and bits(w, 21, 4) < 3:
        name = ("br", "blr", "ret")[bits(w, 21, 4)]
        return f"{name.upper()} X", "ret" if name == "ret" and n == 30 else f"{name} {x(n)}"
    if bits(w, 21, 11) == 0b11010100001 and not bits(w, 0, 5): return "BRK #imm16", f"brk #{bits(w, 5, 16):#x}"
    if bits(w, 21, 11) == 0b11010100000 and bits(w, 0, 5) == 1: return "SVC #imm16", f"svc #{bits(w, 5, 16):#x}"
    known = {0xD503201F: ("NOP", "nop"), 0xD503203F: ("YIELD", "yield"), 0xD500401F: ("CFINV", "cfinv"), 0xD500405F: ("AXFLAG", "axflag"),
             0xD500403F: ("XAFLAG", "xaflag"), 0xD5033FDF: ("ISB SY", "isb"), 0xD5033BBF: ("DMB ISH", "dmb ish"), 0xD50339BF: ("DMB ISHLD", "dmb ishld"),
             0xD5033ABF: ("DMB ISHST", "dmb ishst"), 0xD5033F5F: ("CLREX", "clrex")}
    if w in known: return known[w]
    if bits(w, 5, 27) == 0b110101010011101101000010000: return "MRS X, NZCV", f"mrs {x(d)}, nzcv"
    if bits(w, 5, 27) == 0b110101010001101101000010000: return "MSR NZCV, X", f"msr nzcv, {x(d)}"
    if bits(w, 5, 27) == 0b110101010011101111010000010 or bits(w, 5, 27) == 0b110101010011101111010000011:
        ro = bits(w, 5, 1)
        return f"MRS X, TPIDR{'RO' * ro}_EL0", f"mrs {x(d)}, tpidr{'ro' * ro}_el0"
    return None


def memory(w, d, n, wide):
    size, vector, opc, m = bits(w, 30, 2), bits(w, 26, 1), bits(w, 22, 2), bits(w, 16, 5)
    base, B = rsp(True, n), "SP" if n == 31 else "X"
    if bits(w, 24, 6) == 0b001000:  # exclusive, ordered, CAS
        o2, L, o1, o0, a = bits(w, 23, 1), bits(w, 22, 1), bits(w, 21, 1), bits(w, 15, 1), bits(w, 10, 5)
        end, t = {0: "b", 1: "h"}.get(size, ""), r(size == 3, d)
        T = "X" if size == 3 else "W"
        if a != 31: return None
        if o1 and o2:
            name = "cas" + "a" * L + "l" * o0 + end
            return f"{name.upper()} {T}, {T}, [{B}]", f"{name} {r(size == 3, m)}, {t}, [{base}]"
        if o1: return None
        if o2:
            if m != 31 or not o0: return None
            name = ("ldar" if L else "stlr") + end
            return f"{name.upper()} {T}, [{B}]", f"{name} {t}, [{base}]"
        if L:
            if m != 31: return None
            name = ("ldaxr" if o0 else "ldxr") + end
            return f"{name.upper()} {T}, [{B}]", f"{name} {t}, [{base}]"
        name = ("stlxr" if o0 else "stxr") + end
        return f"{name.upper()} W, {T}, [{B}]", f"{name} {w_(m)}, {t}, [{base}]"
    if bits(w, 27, 3) == 0b101 and bits(w, 25, 1) == 0:  # pairs
        mode, L, t2, value = bits(w, 23, 2), bits(w, 22, 1), bits(w, 10, 5), signed(bits(w, 15, 7), 7)
        if vector:
            if size == 3: return None
            T, log = "SDQ"[size], size + 2
            name = lambda i: f"{T.lower()}{i}"
        else:
            if size not in (0, 2): return None
            T, log = ("X", 3) if size == 2 else ("W", 2)
            name = (lambda i: x(i)) if size == 2 else (lambda i: w_(i))
        op = ("ldp" if L else "stp") if mode else ("ldnp" if L else "stnp")
        value <<= log
        at = {0: f"[{base}, #{value}]", 2: f"[{base}, #{value}]", 1: f"[{base}], #{value}", 3: f"[{base}, #{value}]!"}[mode]
        if mode in (0, 2) and not value: at = f"[{base}]"
        AT = {0: f"[{B}, #imm7]", 2: f"[{B}, #imm7]", 1: f"[{B}], #imm7", 3: f"[{B}, #imm7]!"}[mode]
        return f"{op.upper()} {T}, {T}, {AT}", f"{op} {name(d)}, {name(t2)}, {at}"
    if bits(w, 24, 6) in (0b011000, 0b011100):  # literals
        if vector: name, t, T = ("ldr", f"{'sdq'[size]}{d}", "SDQ"[size]) if size < 3 else (None, 0, 0)
        else: name, t, T = {0: ("ldr", w_(d), "W"), 1: ("ldr", x(d), "X"), 2: ("ldrsw", x(d), "X"), 3: (None, 0, 0)}[size]
        return name and (f"{name.upper()} {T}, literal", f"{name} {t}, #{signed(bits(w, 5, 19), 19) * 4}")
    if bits(w, 27, 3) != 0b111: return None
    if not vector and bits(w, 24, 1) == 0 and bits(w, 21, 1) and bits(w, 10, 2) == 0:  # LSE
        op3 = bits(w, 12, 3)
        name = ("ldadd ldclr ldeor ldset ldsmax ldsmin ldumax ldumin".split()[op3] if not bits(w, 15, 1) else "swp" if op3 == 0 else None)
        if name is None: return None
        name += "a" * bits(w, 23, 1) + "l" * bits(w, 22, 1) + {0: "b", 1: "h"}.get(size, "")
        S = "X" if size == 3 else "W"
        return f"{name.upper()} {S}, {S}, [{B}]", f"{name} {r(size == 3, m)}, {r(size == 3, d)}, [{base}]"
    if vector:
        log = 4 if opc & 2 else size
        if opc & 2 and size: return None
        T, t, load, end = "BHSDQ"[log], f"{'bhsdq'[log]}{d}", opc & 1, ""
        signs = False
    else:
        log, load = size, opc != 0
        if size == 3 and opc == 2: return ("PRFM #op, [X, #imm]", f"prfm pldl1keep, [{base}]") if w == 0xF9800000 | n << 5 else None
        if size >= 2 and opc == 3: return None
        signs = opc >= 2
        T = "X" if size == 3 or opc == 2 else "W"
        t, end = r(T == "X", d), ("sb", "sh", "sw")[size] if signs else {0: "b", 1: "h"}.get(size, "")
    op = "ldr" if load else "str"
    if bits(w, 24, 1):
        value = bits(w, 10, 12) << log
        return f"{op.upper()}{end.upper()} {T}, [{B}, #uimm12]", f"{op}{end} {t}, [{base}" + (f", #{value}]" if value else "]")
    if bits(w, 21, 1):
        mode, option, by = bits(w, 10, 2), bits(w, 13, 3), bits(w, 12, 1)
        if mode != 2 or option not in (2, 3, 6, 7): return None
        index = x(m) if option % 4 == 3 else w_(m)
        ext = EXTENDS[option] if option != 3 else "lsl"
        tail = f", {ext} #{log}" if by else "" if option == 3 else f", {ext}"
        return (f"{op.upper()}{end.upper()} {T}, [{B}, {'X' if option % 4 == 3 else 'W'}" + (f", {ext.upper()}" if option != 3 or by else "") + (" #log]" if by else "]"),
                f"{op}{end} {t}, [{base}, {index}{tail}]")
    mode, value = bits(w, 10, 2), signed(bits(w, 12, 9), 9)
    if mode == 2: return None
    if mode == 0:
        op = "ldur" if load else "stur"
        return f"{op.upper()}{end.upper()} {T}, [{B}, #simm9]", f"{op}{end} {t}, [{base}" + (f", #{value}]" if value else "]")
    if mode == 1: return f"{op.upper()}{end.upper()} {T}, [{B}], #simm9", f"{op}{end} {t}, [{base}], #{value}"
    return f"{op.upper()}{end.upper()} {T}, [{B}, #simm9]!", f"{op}{end} {t}, [{base}, #{value}]!"


def scalar(w, d, n, wide):
    ftype, m = bits(w, 22, 2), bits(w, 16, 5)
    if bits(w, 24, 7) == 0b0011111 and not wide and ftype < 2:
        F = "SD"[ftype]; f = F.lower()
        name = (("fmadd", "fmsub"), ("fnmadd", "fnmsub"))[bits(w, 21, 1)][bits(w, 15, 1)]
        return f"{name.upper()} {F}, {F}, {F}, {F}", f"{name} {f}{d}, {f}{n}, {f}{m}, {f}{bits(w, 10, 5)}"
    if bits(w, 24, 7) != 0b0011110 or not bits(w, 21, 1) or ftype > 1: return None
    F = "SD"[ftype]; f = F.lower(); low = bits(w, 10, 6)
    if low == 0:
        op = m
        name = {0b11000: "fcvtzs", 0b11001: "fcvtzu", 0b00010: "scvtf", 0b00011: "ucvtf", 0b00110: "fmov", 0b00111: "fmov", 0b00000: "fcvtns", 0b01000: "fcvtps",
                0b10000: "fcvtms", 0b00100: "fcvtas"}.get(op)
        if name is None or name == "fmov" and wide != ftype: return None
        if name in ("scvtf", "ucvtf") or op == 0b00111: return f"{name.upper()} {F}, {W(wide)}", f"{name} {f}{d}, {r(wide, n)}"
        return f"{name.upper()} {W(wide)}, {F}", f"{name} {r(wide, d)}, {f}{n}"
    if wide: return None
    if low == 0b001000 and not bits(w, 0, 3):
        name, zero = "fcmpe" if bits(w, 4, 1) else "fcmp", bits(w, 3, 1)
        if zero and m: return None
        return f"{name.upper()} {F}, {'#0.0' if zero else F}", f"{name} {f}{n}, {'#0.0' if zero else f'{f}{m}'}"
    if bits(w, 10, 5) == 0b10000:
        op = bits(w, 15, 6)
        name = {0: "fmov", 1: "fabs", 2: "fneg", 3: "fsqrt", 8: "frintn", 9: "frintp", 10: "frintm", 11: "frintz", 12: "frinta", 14: "frintx", 15: "frinti"}.get(op)
        if name: return f"{name.upper()} {F}, {F}", f"{name} {f}{d}, {f}{n}"
        to = {4: "S", 5: "D", 7: "H"}.get(op)
        return to and to != F and (f"FCVT {to}, {F}", f"fcvt {to.lower()}{d}, {f}{n}") or None
    if bits(w, 10, 3) == 4 and not bits(w, 5, 5):
        v = bits(w, 13, 8); e = (v >> 4 & 7 ^ 4) - 3
        return f"FMOV {F}, #imm8", f"fmov {f}{d}, #{(-1) ** (v >> 7) * (16 + v % 16) / 16 * 2.0 ** e:.8f}"
    if bits(w, 10, 2) == 1:
        name = "fccmpe" if bits(w, 4, 1) else "fccmp"
        return f"{name.upper()} {F}, {F}, #nzcv, cond", f"{name} {f}{n}, {f}{m}, #{bits(w, 0, 4)}, {CONDS[bits(w, 12, 4)]}"
    if bits(w, 10, 2) == 3: return f"FCSEL {F}, {F}, {F}, cond", f"fcsel {f}{d}, {f}{n}, {f}{m}, {CONDS[bits(w, 12, 4)]}"
    if bits(w, 10, 2) == 2:
        name = {0: "fmul", 1: "fdiv", 2: "fadd", 3: "fsub", 4: "fmax", 5: "fmin", 6: "fmaxnm", 7: "fminnm", 8: "fnmul"}.get(bits(w, 12, 4))
        return name and (f"{name.upper()} {F}, {F}, {F}", f"{name} {f}{d}, {f}{n}, {f}{m}")
    return None


SAME = {(0, 0b10000): "add", (1, 0b10000): "sub", (0, 0b10011): "mul", (1, 0b10001): "cmeq", (0, 0b10001): "cmtst", (0, 0b00110): "cmgt", (0, 0b00111): "cmge", (1, 0b00110): "cmhi",
        (1, 0b00111): "cmhs", (0, 0b01101): "smin", (0, 0b01100): "smax", (1, 0b01101): "umin", (1, 0b01100): "umax", (0, 0b00001): "sqadd",
        (1, 0b00001): "uqadd", (0, 0b00101): "sqsub", (1, 0b00101): "uqsub", (0, 0b01000): "sshl", (1, 0b01000): "ushl", (0, 0b10111): "addp",
        (1, 0b01110): "uabd", (0, 0b01110): "sabd", (0, 0b10010): "mla", (1, 0b10010): "mls", (0, 0b10110): "sqdmulh"}
WITHOUT_LONG = "mul smin smax umin umax uabd sabd mla mls sqdmulh".split()
FLOATS = {(0, 0, 0b11010): "fadd", (0, 1, 0b11010): "fsub", (1, 0, 0b11011): "fmul", (1, 0, 0b11111): "fdiv", (0, 0, 0b11100): "fcmeq", (1, 0, 0b11100): "fcmge",
          (1, 1, 0b11100): "fcmgt", (0, 0, 0b11001): "fmla", (0, 1, 0b11001): "fmls", (0, 0, 0b11110): "fmax", (0, 1, 0b11110): "fmin", (1, 0, 0b11010): "faddp"}
ONES = {(0, 0b00000): "rev64", (1, 0b00000): "rev32", (0, 0b00001): "rev16", (0, 0b00101): "cnt", (0, 0b01011): "abs", (1, 0b01011): "neg", (0, 0b10010): "xtn", (1, 0b10010): "sqxtun",
        (0, 0b10100): "sqxtn", (1, 0b10100): "uqxtn", (0, 0b00010): "saddlp", (1, 0b00010): "uaddlp", (0, 0b01001): "cmeq0", (0, 0b01000): "cmgt0", (0, 0b01010): "cmlt0"}
FLOAT_ONES = {(1, 1, 0b11111): "fsqrt", (0, 0, 0b11000): "frintn", (0, 0, 0b11001): "frintm", (0, 1, 0b11000): "frintp", (0, 1, 0b11001): "frintz", (0, 0, 0b11101): "scvtf",
              (0, 1, 0b11011): "fcvtzs", (1, 0, 0b11101): "ucvtf", (1, 1, 0b11011): "fcvtzu", (0, 1, 0b01111): "fabs", (1, 1, 0b01111): "fneg"}


def vectors(w, d, n, wide):
    q, u, size, m = bits(w, 30, 1), bits(w, 29, 1), bits(w, 22, 2), bits(w, 16, 5)
    def lane(log, all=q): return f"{(16 if all else 8) >> log}{'bhsd'[log]}"
    def out(name, *shapes, tail=""):
        regs = [d, n, m]
        return (f"{name.upper()} " + ", ".join(s.upper() for s in shapes) + tail.split("#")[0] + ("#n" if "#" in tail else ""),
                f"{name}.{shapes[0]} " + ", ".join(f"v{i}" for i, _ in zip(regs, shapes)) + tail)
    if wide: return None
    if bits(w, 24, 5) == 0b11110:  # scalar forms of SIMD
        if q and bits(w, 21, 1) and bits(w, 10, 6) == 0b111001 and size < 2 and not u: return f"FCMEQ {'SD'[size]}, {'SD'[size]}, {'SD'[size]}", f"fcmeq {'sd'[size]}{d}, {'sd'[size]}{n}, {'sd'[size]}{m}"
        if q and not u and bits(w, 21, 3) == 0 and bits(w, 10, 6) == 1 and m & 15:
            log = (m & -m).bit_length() - 1
            return f"DUP {'BHSD'[log]}, {'BHSD'[log]}[i]", f"mov {'bhsd'[log]}{d}, v{n}.{'bhsd'[log]}[{m >> log + 1}]"
        return None
    if bits(w, 24, 5) == 0b01111:
        if bits(w, 19, 5) == 0 and bits(w, 10, 2) == 1:  # MOVI and the like
            value, mode = bits(w, 16, 3) << 5 | n, bits(w, 12, 4)
            if mode == 14:
                if u and q: return "MOVI 2D, #mask", f"movi.2d v{d}, #{sum(255 << 8 * i for i in range(8) if value >> i & 1):#018x}"
                if not u: return f"MOVI {lane(0).upper()}, #imm8", f"movi.{lane(0)} v{d}, #{value:#x}"
                return "MOVI D, #mask", f"movi d{d}, #{sum(255 << 8 * i for i in range(8) if value >> i & 1):#018x}"
            if mode < 8 and mode % 2 == 0:
                name = "mvni" if u else "movi"
                return f"{name.upper()} {lane(2).upper()}, #imm8" + (", LSL #n" if mode else ""), f"{name}.{lane(2)} v{d}, #{value:#x}" + (f", lsl #{mode * 4}" if mode else "")
            return None
        if bits(w, 23, 1) == 0 and bits(w, 10, 1) and bits(w, 19, 4):
            amount, op = bits(w, 16, 7), bits(w, 11, 5)
            log = (amount >> 3).bit_length() - 1
            if log == 3 and not q: return None
            if op == 0b01010 and not u: return out("shl", lane(log), lane(log), tail=f", #{amount - (8 << log)}")
            if op == 0: return out("ushr" if u else "sshr", lane(log), lane(log), tail=f", #{(16 << log) - amount}")
            if op == 0b10100 and log < 3: return out(("u" if u else "s") + "shll" + "2" * q, lane(log + 1, 1), lane(log), tail=f", #{amount - (8 << log)}")
            if op == 0b10000 and not u and log < 3: return out("shrn" + "2" * q, lane(log), lane(log + 1, 1), tail=f", #{(16 << log) - amount}")
        return None
    if bits(w, 24, 5) != 0b01110: return None
    op = bits(w, 11, 5)
    if bits(w, 21, 1) == 0:
        if bits(w, 10, 1) and size == 0 and bits(w, 15, 1) == 0:  # copies
            if not m & 15 or m & 15 == 8 and not q and bits(w, 11, 4) < 2: return None
            log = (m & -m).bit_length() - 1; at, L, l = m >> log + 1, "BHSD"[log], "bhsd"[log]
            imm4 = bits(w, 11, 4)
            if u: return q and (f"INS {L}[i], {L}[j]", f"ins.{l} v{d}[{at}], v{n}[{imm4 >> log}]")
            G, g = ("X", x) if log == 3 else ("W", w_)
            if imm4 == 0: return f"DUP {lane(log).upper()}, {L}[i]", f"dup.{lane(log)} v{d}, v{n}[{at}]"
            if imm4 == 1: return f"DUP {lane(log).upper()}, {G}", f"dup.{lane(log)} v{d}, {g(n)}"
            if imm4 == 3: return q and (f"INS {L}[i], {G}", f"ins.{l} v{d}[{at}], {g(n)}")
            if imm4 == 7 and q == (log == 3): return f"UMOV {G}, {L}[i]", f"umov.{l} {g(d)}, v{n}[{at}]"
            if imm4 == 5 and log < 2 + q: return f"SMOV {W(q)}, {L}[i]", f"smov.{l} {r(q, d)}, v{n}[{at}]"
            return None
        if not u and bits(w, 10, 2) == 2 and not bits(w, 15, 1):
            name = {1: "uzp1", 2: "trn1", 3: "zip1", 5: "uzp2", 6: "trn2", 7: "zip2"}.get(bits(w, 12, 3))
            return name and (q or size < 3) and out(name, *[lane(size)] * 3) or None
        if not u and size == 0 and bits(w, 10, 2) == 0 and not bits(w, 15, 1):
            count, name = bits(w, 13, 2), "tbx" if bits(w, 12, 1) else "tbl"
            table = ", ".join(f"v{(n + i) % 32}" for i in range(count + 1))
            return f"{name.upper()} {lane(0).upper()}, {{{count + 1}}}, {lane(0).upper()}", f"{name}.{lane(0)} v{d}, {{ {table} }}, v{m}"
        if u and size == 0 and not bits(w, 15, 1) and not bits(w, 10, 1) and (q or not bits(w, 14, 1)):
            return f"EXT {lane(0).upper()}, {lane(0).upper()}, {lane(0).upper()}, #n", f"ext.{lane(0)} v{d}, v{n}, v{m}, #{bits(w, 11, 4)}"
        return None
    if bits(w, 10, 1):
        if op == 0b00011:
            name = (("and", "bic", "orr", "orn"), ("eor", "bsl", "bit", "bif"))[u][size]
            form = f"{name.upper()} {lane(0).upper()}, {lane(0).upper()}, {lane(0).upper()}"
            return form, f"{name}.{lane(0)} v{d}, v{n}, v{m}"
        if op >= 0b11000:
            name = FLOATS.get((u, size >> 1, op)); log = 2 + size % 2
            return name and (q or log == 2) and out(name, *[lane(log)] * 3) or None
        name = SAME.get((u, op))
        if name == "mul" and u: return None
        if size == 3 and (not q or name in WITHOUT_LONG) or name == 'sqdmulh' and not size: return None
        return name and out(name, *[lane(size)] * 3)
    if bits(w, 17, 4) == 0 and bits(w, 10, 2) == 2:
        code = bits(w, 12, 5)
        if code == 0b00101 and u: return size < 1 and (f"NOT {lane(0).upper()}, {lane(0).upper()}", f"not.{lane(0)} v{d}, v{n}") or None
        if code in (0b10110, 0b10111) and not u:
            to = size % 2
            if code == 0b10110: return out("fcvtn" + "2" * q, lane(1 + to), lane(2 + to, 1))
            return out("fcvtl" + "2" * q, lane(2 + to, 1), lane(1 + to))
        name = FLOAT_ONES.get((u, size >> 1, code)); log = 2 + size % 2
        if name: return out(name, lane(log), lane(log))
        name = ONES.get((u, code))
        if name is None: return None
        if name in ("xtn", "sqxtun", "sqxtn", "uqxtn"): return size < 3 and out(name + "2" * q, lane(size), lane(size + 1, 1)) or None
        if name.endswith("addlp"): return size < 3 and out(name, lane(size + 1), lane(size)) or None
        if name.endswith("0"): return f"{name[:-1].upper()} {lane(size).upper()}, {lane(size).upper()}, #0", f"{name[:-1]}.{lane(size)} v{d}, v{n}, #0"
        return out(name, lane(size), lane(size))
    if bits(w, 17, 4) == 0b1000 and bits(w, 10, 2) == 2:
        name = {(0, 0b11011): "addv", (0, 0b00011): "saddlv", (1, 0b00011): "uaddlv", (0, 0b01010): "smaxv", (1, 0b01010): "umaxv", (0, 0b11010): "sminv", (1, 0b11010): "uminv"}.get((u, bits(w, 12, 5)))
        if name is None or size == 3: return None
        to = "bhsd"[size + ("addl" in name)]
        return f"{name.upper()} {to.upper()}, {lane(size).upper()}", f"{name}.{lane(size)} {to}{d}, v{n}"
    if bits(w, 10, 2) == 0:
        name = {0b0000: "addl", 0b0001: "addw", 0b0010: "subl", 0b1100: "mull", 0b1000: "mlal", 0b0101: "abal", 0b0111: "abdl"}.get(bits(w, 12, 4))
        if name is None or size == 3: return None
        return out(("u" if u else "s") + name + "2" * q, lane(size + 1, 1), lane(size + 1, 1) if name == "addw" else lane(size), lane(size))
    return None


def decode(w):
    d, n, wide = bits(w, 0, 5), bits(w, 5, 5), bits(w, 31, 1)
    if w < 65536: return "UDF #imm16", f"udf #{w}"
    top = bits(w, 25, 4)
    if top in (8, 9): return immediate(w, d, n, wide)
    if top in (10, 11): return branches(w, d, n, wide)
    if top % 8 == 5: return register(w, d, n, wide)
    if top % 8 == 7:
        if bits(w, 28, 1) and bits(w, 24, 5) >= 0b11110 and not bits(w, 29, 2): return scalar(w, d, n, wide) or vectors(w, d, n, wide)
        return vectors(w, d, n, wide)
    if top & 5 == 4: return memory(w, d, n, wide)
    return None


LLVM = "/opt/homebrew/opt/llvm/bin/llvm-mc"


def llvm(words, mc=LLVM):
    """What llvm says of each word, or None."""
    given = "".join(" ".join(f"{b:#04x}" for b in w.to_bytes(4, "little")) + "\n" for w in words)
    said = subprocess.run([mc, "--disassemble", "--show-encoding", "-triple=arm64-apple-macos", "-mattr=+v8.5a,+fullfp16"],
                          input=given, capture_output=True, text=True)
    return listing(said.stdout, words)


def listing(text, words):
    found = {}
    for line in text.splitlines():
        text, _, code = line.partition("; encoding: [")
        if code: found[int.from_bytes(bytes(int(b, 16) for b in code.split("]")[0].split(",")), "little")] = " ".join(text.split())
    return [found.get(w) for w in words]


def check(words, mc=LLVM):
    """The words where llvm disagrees: it assembles our text to another word or none, or knows a word that we don't."""
    words = list(words)
    ours = [decode(w) for w in words]
    known = [(w, o[1]) for w, o in zip(words, ours) if o]
    said = subprocess.run([mc, "-triple=arm64-apple-macos", "-mattr=+v8.5a,+fullfp16", "--filetype=asm", "--show-encoding"],
                          input="".join(t + "\n" for _, t in known), capture_output=True, text=True)
    wrong = [(w, t, "assembles to something else") for (w, t), it in zip(known, listing(said.stdout, [w for w, _ in known])) if it is None]
    strange = [w for w, o in zip(words, ours) if not o]
    return wrong + [(w, None, it) for w, it in zip(strange, llvm(strange)) if it]
