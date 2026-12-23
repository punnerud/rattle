#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""wrong.py [NAME...]: makes a wrong change to each form of lemmas/Others.antt, and sees that its lemma is refused.

It needs $ANTT. Each change is to the word that a function gives: another instruction, swapped fields, or an offset that is off.
A lemma here says what `decode` makes of a number, so the change is made there, and the refusal has to be at that lemma, for that
reason. The functions' contracts tie the same numbers to what the functions return (../../runtime/words). Unchanged, the
module has to be accepted."""
import json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.realpath(__file__)); RATTLE = os.path.realpath(HERE + "/../../../..")
BACKEND = RATTLE + "/compiler/backend"

# The lemma, what stands there and what is put in its place. What changes is only the public claim.
WRONG = [
    ("is_add_from_stack", "0x910003E0", "0x110003E0", "ADD of 32 bits"),
    ("is_add_to_stack", "0x9100001F", "0xB100001F", "ADDS, which writes to no register"),
    ("is_add_number", "sum_constant true false false imm", "sum_constant true false false (imm * 4096)", "the number shifted"),
    ("is_mov_sp", "some (add_stack d n 0)", "some (add_stack n d 0)", "the registers swapped"),
    ("is_subtract_from_stack", "0xD10003E0", "0x910003E0", "ADD"),
    ("is_subtract_to_stack", "0xD100001F", "0xF100001F", "CMP, which writes to no register"),
    ("is_subtract_number", "0xD1000000", "0xF1000000", "SUBS"),
    ("is_add", "0x8B000000", "0xAB000000", "ADDS"),
    ("is_subtract", "m * 2 ^ 16 + n * 2 ^ 5", "n * 2 ^ 16 + m * 2 ^ 5", "the operands swapped"),
    ("is_compare", "0xEB00001F", "0xAB00001F", "CMN"),
    ("is_divide", "0x9AC00800", "0x9AC00C00", "SDIV"),
    ("is_multiply", "0x9B007C00", "0x9B00FC00", "MNEG"),
    ("is_low_byte", "0x12001C00", "0x12003C00", "a mask of 16 bits"),
    ("is_rounded", "0x927CEC00", "0x927DF000", "a mask that rounds to 8"),
    ("is_move", "0xAA0003E0", "0xAA2003E0", "MVN"),
    ("is_half_move", "0x2A0003E0", "0xAA0003E0", "MOV of 64 bits"),
    ("is_number", "0xD2800000", "0x92800000", "MOVN"),
    ("is_part", "part * 2 ^ 21", "(3 - part) * 2 ^ 21", "another part of the register"),
    ("is_load_ahead", "0xF9400000", "0xB9400000", "LDR of 32 bits"),
    ("is_store_ahead", "0xF9000000", "0xF9400000", "LDR"),
    ("is_load_after", "0xF8400400", "0xF8400C00", "LDR that moves the base first"),
    ("is_store_before", "0xF8000C00", "0xF8000400", "STR that moves the base afterwards"),
    ("is_load_near", "0xF8400000", "0xF8400C00", "LDR that moves the base"),
    ("is_jump", "0x14000000", "0x94000000", "BL"),
    ("is_call", "0x94000000", "0x14000000", "B, which leaves no return address"),
    ("is_jump_if", "0x54000000", "0x54000010", "BC.cond"),
    ("is_jump_zero", "0xB4000000", "0xB5000000", "CBNZ"),
    ("is_jump_nonzero", "0xB5000000", "0xB4000000", "CBZ"),
    ("is_near_address", "low + 4 * high", "high + 4 * low", "the parts of the distance swapped"),
    ("is_page", "0x90000000", "0x10000000", "ADR"),
    ("is_call_of", "0xD63F0000", "0xD61F0000", "BR"),
    ("is_jump_to", "0xD61F0000", "0xD63F0000", "BLR"),
    ("is_return", "0xD65F03C0", "0xD65F0200", "RET X16"),
    ("is_break", "0xD4200000", "0xD503201F", "NOP"),
    ("is_undefined", "decode 0 ≡", "decode 0xD503201F ≡", "NOP"),
    ("near_leads", "steps_by 256 1 offset)", "(steps_by 256 1 offset + 1))", "an offset that is one more"),
    ("address_leads", "signed 21", "signed 20", "a field that is one bit shorter"),
    ("jump_leads", "signed 28", "signed 27", "a field that is one bit shorter"),
    ("test_leads", "signed 21", "signed 20", "a field that is one bit shorter"),
    ("call_leads", "extended 28", "extended 27", "a field that is one bit shorter"),
    ("zero_leads", "extended 21", "extended 20", "a field that is one bit shorter"),
    ("is_adr", "steps_by (2 ^ 20) 1 offset))", "steps_by (2 ^ 20) 1 offset / 4))", "the distance in words"),
]


def lay(at, text):
    """Two small projects: the numbers, and the lemmas about them."""
    mounts = {"std": f"{RATTLE}/../antt/lib", "native": f"{RATTLE}/../antt/lib/native", "RattleLemmas": f"{RATTLE}/compiler/lemmas",
              "Arm64": f"{BACKEND}/arm64/model", **{f"Rattle{n}": f"{RATTLE}/logic/semantics/{n.lower()}" for n in ("Ieee", "Integers", "Language")}}
    specs = open(f"{BACKEND}/runtime/words/specs/Others.antt").read()
    for name, more, files in (("runtime_words", {}, {"Lib": "pub mod specs\n", "specs": "pub mod Others\n", "specs/Others": specs}),
                              ("arm64_runtime_words", {"Rattle.runtime_words": "../runtime_words"}, {"Lib": "pub mod Others\n", "Others": text})):
        for file, content in files.items():
            os.makedirs(os.path.dirname(f"{at}/{name}/src/{file}"), exist_ok=True); open(f"{at}/{name}/src/{file}.antt", "w").write(content)
        json.dump({"name": name, "mounts": {**mounts, **more, f"Rattle.{name}": "."}, "native-extensions": ["nat", "char", "string"]},
                  open(f"{at}/{name}/antt-project.json", "w"))
    return f"{at}/arm64_runtime_words/src/Others.antt"


def check(at, text):
    r = subprocess.run(["nice", "-n", "10", os.environ["ANTT"], "check", "-j", "2", "--no-advice", lay(at, text)], capture_output=True, text=True)
    said = r.stdout + r.stderr
    # What only rests on a refused lemma is told apart by its kind.
    first = [m[1] for m in re.finditer(r"Others\.antt:\d+:\d+: (?!DependsOnUnadmitted|warning|note)\w+: in `([^`]+)`", said)]
    return r.returncode, first, said


def main():
    text, bad = open(HERE + "/lemmas/Others.antt").read(), 0
    lemmas = set(re.findall(r"^\s*pub (\w+) :", text, re.M)); untried = lemmas - {w[0] for w in WRONG} - {"is_add_imm", "is_sub_imm", "is_store_by", "is_load_by", "is_page_of"}
    if untried: sys.exit(f"no wrong change for {', '.join(sorted(untried))}")
    with tempfile.TemporaryDirectory() as at:
        code, first, said = check(at, text)
        if code: sys.exit("the module itself is refused:\n" + said[-3000:])
        for name, was, wrong, what in WRONG:
            if sys.argv[1:] and name not in sys.argv[1:]: continue
            # The lemma from its name to its proof.
            m = re.search(rf"^ *pub {name} :.*?(?=^ *(?:unfolding|{name})\b)", text, re.M | re.S); claim = m[0]
            if was not in claim: print(f"BAD {name}: it doesn't have `{was}`"); bad += 1; continue
            code, first, said = check(at, text[:m.start()] + claim.replace(was, wrong, 1) + text[m.end():])
            good = code == 1 and first[:1] == [name]; bad += not good
            print(f"{'refused' if good else 'BAD'}: {name}, {what}" + ("" if good else f" (exit {code}, at {first[:3]})"), flush=True)
    print(f"{bad} surprises"); sys.exit(bad > 0)


if __name__ == "__main__": main()
