#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""check.py: src/Lib.antt gives what this Mac's clang does, for each signature of ../P4.1/gen_table.py.

Each row is a theorem. Then each rule in WRONG is changed, one at a time, and AnTT has to refuse a
row that the change makes false, and nothing but rows. ANTT names the checker (default: this tree's build)."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ANTT = os.environ.get("ANTT", str(ROOT / "rattle/build/cargo-mac/release/antt"))

# The change, and a row that has to be among the refused.
WRONG = [
    ("a pair starts at an even register, as Arm's C.10 has it",
     "step (parts (part 0 8 (x s.words) ∷ part 8 (size - 8) (x (s.words + 1)) ∷ []))\n      (state (s.words + 2)",
     "step (parts (part 0 8 (x (round_up s.words 2)) ∷ part 8 (size - 8) (x (round_up s.words 2 + 1)) ∷ []))\n      (state (round_up s.words 2 + 2)",
     "int_i128"),
    ("a small number on the stack takes 8 bytes, as Arm's C.16 has it",
     "named_kind integer s a = in_words s a.size a.align a.size",
     "named_kind integer s a = in_words s a.size (at_least 8 a.align) (round_up a.size 8)", "packed_ints"),
    ("an aggregate of floats on the stack takes a multiple of 8 bytes, as Arm's C.3 has it",
     "(on_stack (no_vectors s) a.size a.align a.size)",
     "(on_stack (no_vectors s) a.size (at_least 8 a.align) (round_up a.size 8))", "double8_F3_float"),
    ("variadic arguments go in registers, as Arm has it",
     "(cond is_variadic (variadic_kind a.kind s a) (named_kind a.kind s a))", "(named_kind a.kind s a)",
     "printf_int_double"),
    ("a struct on the stack keeps its own size",
     "(in_words s a.size (at_least 8 a.align) (round_up a.size 8))", "(in_words s a.size a.align a.size)",
     "long8_C3_C3"),
    ("a later value takes a register that a pair couldn't", "no_words s = state 8 s.vectors s.bytes",
     "no_words s = s", "long7_i128_long"),
    ("a large struct is passed on the stack itself", "(round_up a.size 8)) (copy s)",
     "(round_up a.size 8)) (on_stack s a.size 8 a.size)", "long8_L3"),
    ("a small number isn't extended", "extends_to_32 a = ltb a.size 4", "extends_to_32 a = false", "char"),
]


def kind(it):
    leaves = it["leaves"]
    if it["type"] in SCALARS:
        return "float" if leaves[0][2] == "f" else "integer"
    sizes = {n for _, n, _ in leaves}
    if all(k == "f" for *_, k in leaves) and len(sizes) == 1 and it["size"] // min(sizes) <= 4:
        return f"(floats {it['size'] // min(sizes)} {min(sizes)})"
    return "composite"


def term(it):
    return f"arg {it['size']} {it['align']} {kind(it)}"


def place(text):
    return f"(stack {text[6:]})" if text.startswith("stack+") else f"({text[0]} {text[1:]})"


def placed(it, parts, names):
    """What clang did, with a value's bytes on the stack as one part."""
    if it.get("by_reference"):
        return f"copied {place(it['by_reference'])}"
    first = (parts[0]["in"] if parts else names[0])
    if first.startswith("stack+"):
        return f"parts (part 0 {it['size']} {place(first)} ∷ [])"
    merged = {}
    for p in parts or [{"from": 8 * i, "size": min(8, it["size"] - 8 * i), "in": n} for i, n in enumerate(names)]:
        start, size = merged.get(p["in"], (p["from"], 0))
        merged[p["in"]] = (start, p["from"] + p["size"] - start)
    # Bytes that no field has, which clang needn't read.
    if first[0] == "x":
        merged = {n: (8 * i, min(8, it["size"] - 8 * i)) for i, n in enumerate(merged)}
    return "parts (" + "".join(f"part {a} {n} {place(r)} ∷ " for r, (a, n) in merged.items()) + "[])"


def rows(table):
    for row in table["rows"]:
        args = row["arguments"]
        named = len(args) if row["variadic_from"] is None else row["variadic_from"]
        claims = []
        if args:
            given = " ∷ ".join(f"({term(a)})" for a in args) + " ∷ []"
            wanted = " ∷ ".join(f"({placed(a, a.get('parts'), a['caller']['in'])})" for a in args) + " ∷ []"
            claims.append(f"arguments {named} ({given}) ≡ ({wanted})")
        result = row["result"]
        if result and "leaves" in result:
            # A variadic signature has only the caller's side.
            is_indirect = result.get("indirect_x8", result["caller_indirect_x8"])
            names = result.get("in", result["caller_in"])
            what = "through_x8" if is_indirect else placed(result, result.get("parts"), names)
            claims.append(f"result ({term(result)}) ≡ {what}")
        for it, said in [(a, a["caller"].get("extension")) for a in args[:named]] + (
                [(result, result["callee_extension"])] if result and "callee_extension" in result else []):
            in_register = "caller" not in it or it["caller"]["in"][0][0] == "x"
            if it["type"] in SCALARS and it["leaves"][0][2] != "f" and in_register:
                claims.append(f"extends_to_32 ({term(it)}) ≡ {'true' if said and 'to 32' in said else 'false'}")
        yield row["id"], claims


def antt(source):
    ran = subprocess.run(["nice", "-n", "10", ANTT, "check", "-j", "1", "--no-cache", str(source)], capture_output=True,
                         text=True, cwd=source.parent)
    return ran.returncode, ran.stdout + ran.stderr


def project(root, name, library, **mounts):
    (root / "src").mkdir(parents=True)
    its = json.loads((HERE / "antt-project.json").read_text())
    its["name"] = name
    its["mounts"] = {"std": str(ROOT / "antt/lib"), "native": str(ROOT / "antt/lib/native"), **mounts}
    (root / "antt-project.json").write_text(json.dumps(its))
    (root / "src/Lib.antt").write_text(library)
    return root / "src"


def check(root, library, table):
    """The rows that AnTT refuses, or None if the rules themselves are, and all of its output."""
    code, output = antt(project(root / "rules", "AppleAbi", library))
    if code:
        return None, output
    lines = ["from AppleAbi use arg, arguments, composite, copied, extends_to_32, float, floats, integer, members,",
             "    named_kind, part, parts, places, result, returned, stack, through_x8, v, variadic_kind, x",
             "from std.Bool use false, true", "from std.List use [], ◌∷◌", "from std.Path use ◌≡◌, refl"]
    owner = {}
    for name, claims in rows(table):
        for index, claim in enumerate(claims):
            for text in ("", f"row_{name}_{index} : {claim}",
                         "unfolding members named_kind places returned variadic_kind", f"row_{name}_{index} = refl"):
                lines.append(text)
                owner[len(lines)] = name
    code, output = antt(project(root / "rows", "AppleAbiRows", "\n".join(lines) + "\n", AppleAbi="../rules"))
    if not code:
        return set(), output
    refused = {owner.get(int(n), "a line that is no row") for n in re.findall(r"^src/Lib\.antt:(\d+)", output, re.M)}
    return refused or None, output


def main():
    global SCALARS
    sys.path.insert(0, str(HERE.parent / "P4.1"))
    from gen_table import SCALARS
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        subprocess.run([sys.executable, "-B", HERE.parent / "P4.1/gen_table.py", folder / "gen", folder / "table.json"],
                       check=True, stdout=subprocess.DEVNULL)
        table = json.loads((folder / "table.json").read_text())
        library = (HERE / "src/Lib.antt").read_text()
        refused, output = check(folder / "right", library, table)
        if refused != set():
            sys.exit(output[-6000:] + f"\nrefused rows: {refused}")
        print(f"{len(table['rows'])} signatures: the rules give what clang does ({table['clang']})")
        failed = False
        for index, (what, old, new, row) in enumerate(WRONG):
            assert library.count(old) == 1, what
            refused, output = check(folder / f"wrong{index}", library.replace(old, new), table)
            fine = refused is not None and row in refused and "a line that is no row" not in refused
            failed |= not fine
            print(f"{'refused' if fine else 'NOT SHOWN'}: {what}: {', '.join(sorted(refused or ['the rules themselves']))}")
            if not fine:
                print(output[-1500:])
        sys.exit(failed)


if __name__ == "__main__":
    main()
