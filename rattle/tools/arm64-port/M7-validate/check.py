#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check named baseline unsigned integer leaves against the MIR and executable from a proved build."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PORT = HERE.parent
for project in ("M7-mir-step", "M7-grammar", "M7-execution", "M7-symbols"):
    sys.path.insert(0, str(PORT / project))

from boundary import Reader, checked, item_id, read_program
from checksum_source import validator_source
from coverage_pages import numbers, pages_source
from execution_source import excerpt, machine_source
from symbols import symbols


def directory(data, layers=None):
    """Propose byte boundaries. Directory.antt checks the index from both ends."""
    reader = Reader(checked(data))
    reader.take(12)
    units = []
    offsets = {}
    for _ in range(reader.count()):
        streams = []
        functions = []
        for kind in ("function", "declaration"):
            start = reader.pos
            positions = []
            for _ in range(reader.count()):
                pos = reader.pos
                positions.append(pos)
                ident = reader.take(8)
                label = reader.take(reader.count())
                if layers is not None and kind == "function":
                    functions.append((pos, label.decode()))
                n = reader.number(4)
                offsets[ident] = (kind, label, pos, reader.pos)
                reader.take(n)
            entries = numbers(positions) if positions else "[]"
            streams.append(f"({start}, {reader.pos}, {entries})")
        units.append("(" + ", ".join(streams) + ")")
        if layers is not None:
            layers.append(functions)
    return "[ " + ",\n    ".join(units) + " ]", offsets


def propose(name, body):
    """Propose a supported shape. The proof compares every byte of the body."""
    literal = None
    if len(body) == 56:
        op, tags = 36, (10, 17, 39, 44)
        literal = int.from_bytes(body[45:53], "little")
    elif len(body) == 49:
        op, tags = 38, (10, 12, 19, 41)
    elif len(body) == 72:
        if (body[39] in (23, 25) and body[8] < 4
                and all(body[i] == body[8] for i in (10, 12, 19, 41))):
            return dict(bits=8 << body[8], literal=None, minus=None, select=body[39] == 25,
                        operator="max" if body[39] == 25 else "min")
        raise ValueError(f"unsupported body for {name}")
    elif len(body) == 46:
        op = body[36] - 21
        if 0 <= op < 6 and body[8] < 4 and body[10] == body[38] == body[8]:
            return dict(bits=8 << body[8], literal=None, minus=None, compare=op,
                        operator=("==", "!=", "<", "<=", ">", ">=")[op])
        raise ValueError(f"unsupported body for {name}")
    elif len(body) == 48:
        # MIR opcodes in numeric order. The ARM64 model numbers XOR before OR.
        op = {10: "&", 11: "|", 12: "^"}.get(body[38])
        if op and body[8] < 4 and all(body[i] == body[8] for i in (10, 12, 19, 40)):
            return dict(bits=8 << body[8], literal=None, minus=None, operator=op, logical="&^|".index(op))
        raise ValueError(f"unsupported body for {name}")
    else:
        raise ValueError(f"unsupported body for {name}")
    if (body[8] > 3 or body[op] not in (0, 1) or body[op + 1] != 0
            or any(body[i] != body[8] for i in tags)):
        raise ValueError(f"unsupported body for {name}, expected strict unsigned addition or subtraction")
    return dict(bits=8 << body[8], literal=literal, minus=body[op] == 1, operator="+-"[body[op]])


def inputs(executable, names, proof_dir=None, validate_entry=False):
    proof_dir = proof_dir or executable.with_name(executable.name + ".build") / "prove"
    build = proof_dir / executable.name
    path = build.with_name(build.name + ".mir")
    if not path.is_file():
        raise ValueError("missing proof driver MIR")
    data = path.read_bytes()
    binary = executable.read_bytes()
    if build.read_bytes() != binary:
        raise ValueError("executable differs from proof driver output")
    subprocess.run(["codesign", "--verify", executable], check=True)
    _, main, items = read_program(data)
    if main not in items or items[main][0] != "function":
        raise ValueError("verdict has no function for its entry ID")
    groups, offsets = directory(data)
    candidates = symbols(binary)
    if "_overflow" not in candidates:
        raise ValueError("expected a unique linked stack trap")
    overflow, trap_row = candidates["_overflow"]
    top = None
    if validate_entry:
        from entrypoint import inspect_entry
        top = inspect_entry(main, items, offsets, candidates)
        if top["callee"] not in names:
            names = [*names, top["callee"]]
    if not names:
        raise ValueError("name a function or use --validate-entry")
    selected = []
    for name in names:
        label = name.encode()
        key = item_id(label)
        if key not in items or items[key][:2] != ("function", label):
            raise ValueError(f"missing function {name} in the verdict")
        if sum(entry[1] == label for entry in items.values()) != 1:
            raise ValueError(f"ambiguous function {name} in the verdict")
        if name + ".thunk" not in candidates:
            raise ValueError(f"expected a unique linked thunk for {name}")
        pc, row = candidates[name + ".thunk"]
        if binary[pc - (1 << 32):][:4] == bytes.fromhex("85801ff8"):  # stur x5, [x4, #-8]
            raise ValueError("this validator reads the older encoder's code, and the compiler wrote this with the proved one, "
                             "which compiler/backend/arm64/prove.py covers. Use one that build-native.sh --quick-arm64 made")
        body = items[key][2]
        shape = propose(name, body)
        selected.append(dict(name=name, pos=offsets[key][2], payload=offsets[key][3],
                             pc=pc, row=row, trap=overflow, trap_row=trap_row, **shape))
    if len({s["pc"] for s in selected}) != len(selected):
        raise ValueError("requested functions must have distinct entry addresses")
    return data, binary, groups, selected, top


def case(item):
    path = "[ " + ", ".join(numbers(n.encode()) for n in item["name"].split("::")) + " ]"
    n = item["pos"]
    pc = item["pc"]
    minus = str(item["minus"]).lower()
    c = item["literal"]
    lane = {8: "byteLane", 16: "half", 32: "single", 64: "full"}[item["bits"]]
    args = f"{n} {pc} {item['trap']}"
    if "select" in item:
        args += f" {lane} {str(item['select']).lower()}"
        evidence, agreement, sound = "SelectEvidence", "SelectAgreement", "select-sound"
        accepts = "(refl, refl)"
    elif "compare" in item:
        args += f" {lane} {item['compare']}"
        evidence, agreement, sound = "CompareEvidence", "CompareAgreement", "compare-sound"
        accepts = "(refl, refl, refl)"
    elif "logical" in item:
        args += f" {lane} {item['logical']}"
        evidence, agreement, sound = "LogicalEvidence", "LogicalAgreement", "logical-sound"
        accepts = "(refl, refl, refl)"
    elif c is None:
        args += f" {lane} {minus}"
        evidence, agreement, sound = "PairEvidence", "PairAgreement", "pair-sound"
        accepts = "(refl, refl)"
    elif item["bits"] != 8:
        args += f" {lane} {minus} {c}"
        evidence, agreement, sound = "WideEvidence", "WideAgreement", "wide-sound"
        accepts = "(refl, refl, refl, refl), omega"
    else:
        args += f" {minus} {c}"
        evidence, agreement, sound = "Evidence", "Agreement", "sound"
        accepts = "(refl, refl), refl"
    return path, args, evidence, agreement, sound, accepts


def entry(i, item):
    path, args, evidence, agreement, sound, accepts = case(item)
    return f"""
pub evidence-{i} : {evidence} groups {path} {args}
unfolding child_id
evidence-{i} = (verified-index, refl, refl, refl, refl, valid-image, omega, omega, refl,
    omega, omega, (refl, refl), {accepts},
    certify (thunkName {path}) {item["pc"]} {item["row"]} refl, trap-site)

pub agreement-{i} : (checksum-ok ≡ true) × {agreement} {args}
agreement-{i} = (verified-sum, {sound} groups {path} {args} evidence-{i})
"""


def stage(work, data, binary, groups, selected, top=None, *, diagnostic=False, all_families=False):
    # Use the two checked-in base modules directly. No pre-existing mounts
    # or compiler-specific generated types are needed for the external check.
    base = work / "base/src"
    (base / "specs").mkdir(parents=True)
    (base / "Lib.antt").write_text("pub mod specs\n")
    (base / "specs.antt").write_text("pub mod Text\npub mod Item\n")
    for f in ("Text.antt", "Item.antt"):
        shutil.copyfile(PORT.parents[1]/"compiler/base/specs"/f, base/"specs"/f)
    steps = PORT / "M7-denotation"
    config = json.loads((steps / "antt-project.json").read_text())
    config["name"] = "Validate"
    config["mounts"]["Rattle.base"] = str(work/"base")
    config["mounts"]["RattleLemmas"] = "../../../compiler/lemmas"
    if top is not None:
        config["mounts"].update(A64Resolve="../M7-resolve", RattleMachine="../../../logic/semantics/machine",
                                RattleMemory="../../../logic/semantics/memory")
    config["mounts"]["A64Dispatch"] = "../M7-denotation"
    if top and top.get("twice"):
        config["mounts"].update(A64TwoCalls="../M7-two-calls", ValidateTwo="../M7-validate-two")
    config["mounts"]["ValidateLeaf"] = "../M7-validate-leaf"
    config["mounts"]["DarwinMemory"] = "../M7-memory"
    config["mounts"]["DarwinFrame"] = "../M7-frame-preservation"
    config["mounts"] = {k: str((steps/v).resolve()) for k,v in config["mounts"].items()}
    (base.parent / "antt-project.json").write_text(json.dumps({
        "name": "ValidationBase",
        "mounts": {"Rattle.base": ".", "std": config["mounts"]["std"]},
        "native-extensions": config["native-extensions"]
    }, indent=2))
    (work / "antt-project.json").write_text(json.dumps(config, indent=2))
    src = work / "src"
    src.mkdir()
    (src / "Pages.antt").write_text(pages_source(data))
    (src / "Image.antt").write_text(pages_source(binary))
    template = machine_source().replace("Rattle.mir.specs.Image", "Validate.Image")
    # The validator takes addresses from its input. No fixture addresses.
    template = template[:template.index("abbrev pub child :")] + template[template.index("abbrev pub checked :"):]
    (src / "Machine.antt").write_text(template)
    shutil.copyfile(PORT/"M7-symbols/Symbols.antt", src/"Symbols.antt")
    cover = "M7-execution/Coverage.antt"
    page = "\n".join([
        excerpt(cover, "abbrev pub same :", "-- SHARED DECODERS"),
        excerpt(cover, "abbrev pub page :", "abbrev pub accepted :"),
        excerpt(cover, "abbrev pub page-sizes :", "abbrev pub stream :"),
        excerpt(cover, "abbrev pub trailer :", "-- GROUPS"),
        excerpt("M7-execution/Wire.antt", "abbrev pub absent-id :", "abbrev pub prefix-ids :"),
    ])
    (src / "Directory.antt").write_text((HERE / "Directory.antt").read_text().replace("PAGE_OPERATIONS", page))
    (src / "Integrity.antt").write_text(validator_source())
    payload = excerpt("M7-mir-step/Payload.antt", "abbrev pub callee-prefix :", "abbrev pub argument :")
    (src / "Bridge.antt").write_text((HERE / "Bridge.antt").read_text().replace("PAYLOAD_MODEL", payload))
    lib = """pub mod Pages
pub mod Image
pub mod Machine
pub mod Directory
pub mod Integrity
pub mod Symbols
pub mod Bridge
from Validate.Symbols use certify, Named, thunkName, overflowName
from Validate.Directory use Groups, complete
from Validate.Integrity use checksum-ok, verified-sum
from Validate.Machine use valid-image
from Validate.Bridge use Evidence, Agreement, sound
from Rattle.base.specs.Item use child_id
from std.List use [], ◌∷◌
from std.Bool use true, false
from std.Path use ◌≡◌, refl

abbrev pub groups : Groups
groups = """ + groups + """

pub verified-index : complete groups ≡ true
verified-index = refl
""" + f"""
pub trap-site : Named overflowName {selected[0]["trap"]}
trap-site = certify overflowName {selected[0]["trap"]} {selected[0]["trap_row"]} refl
"""
    two_inputs = any(s["literal"] is None for s in selected)
    if all_families or two_inputs or any(s["bits"] != 8 for s in selected):
        packed = (steps / "WidePacked.antt").read_text()
        (src / "Wide.antt").write_text((HERE / "Wide.antt").read_text().replace("WIDE_PACKED", packed))
        lib = lib.replace("pub mod Bridge", """pub mod Bridge
pub mod Wide
from Validate.Wide use byteLane, half, single, full, Evidence as WideEvidence, Agreement as WideAgreement, sound as wide-sound""")
    for name in ("Pair", "Logical", "Compare", "Select"):
        key = name.lower()
        if not all_families and not any(
                s["literal"] is None and (key in s or (key == "pair" and s["minus"] is not None))
                for s in selected):
            continue
        source = "Binary" if name == "Pair" else name
        packed = (steps / f"{source}Packed.antt").read_text()
        template = (HERE / f"{name}.antt").read_text()
        (src / f"{name}.antt").write_text(template.replace(source.upper() + "_PACKED", packed))
        lib = lib.replace("pub mod Wide", f"""pub mod Wide
pub mod {name}
from Validate.{name} use Evidence as {name}Evidence, Agreement as {name}Agreement, sound as {key}-sound""")
    lib += "".join(entry(i, s) for i, s in enumerate(selected))
    if top is not None:
        from entrypoint import stage_call
        lib = stage_call(src, lib, top, selected, binary, diagnostic=diagnostic)
    (src / "Lib.antt").write_text(lib)
    return src


def check(work, exe, names, negative, proof_dir=None, validate_entry=False, *, all_families=False):
    data, binary, groups, selected, top = inputs(exe, names, proof_dir, validate_entry)
    src = stage(work, data, binary, groups, selected, top, all_families=all_families)
    compiler = os.environ.get("ANTT", str(PORT.parents[1]/"build/cargo-mac/release/antt"))
    cmd = [compiler, "check", "--no-cache", "-j", "1", src]
    output = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(output.stdout, end="", flush=True)
    output.check_returncode()
    for path in sorted(src.glob("*.antt")):
        pattern = re.escape(str(path)) + r": [1-9][0-9]* declaration\(s\) admitted, 0 rejected, 0 with holes"
        if not re.search("^" + pattern, output.stdout, re.M):
            raise ValueError(f"missing clean proof result for {path.name}")
    rejected = 0
    if negative:
        from mutations import mutations
        # An earlier failure in startup would hide the rejection at the
        # selected proof. Isolate the same evidence in a disposable project,
        # check it unmodified, then reuse unchanged dependencies for probes.
        # The complete positive certificate above always runs without a cache.
        with tempfile.TemporaryDirectory(dir=work) as folder:
            probe = stage(Path(folder), data, binary, groups, selected,
                          None if top is None else top.copy(), diagnostic=True)
            control = [compiler, "check", "-j", "1", probe]
            subprocess.run([*control[:-1], "--no-advice", probe / "Lib.antt"], check=True)
            rejected = mutations(probe, control, data, binary, selected[0], top)
    verdict = (proof_dir or exe.with_name(exe.name + ".build") / "prove") / (exe.name + ".mir")
    if exe.read_bytes() != binary or verdict.read_bytes() != data:
        raise ValueError("input changed during validation")
    report = {
        "scope": "selected unsigned integer leaves, conditional on stack, operand and runtime assumptions",
        "verdict_sha256": hashlib.sha256(data).hexdigest(),
        "executable_sha256": hashlib.sha256(binary).hexdigest(),
        "functions": selected,
        "rejected_mutations": rejected,
    }
    if top is not None:
        report["entry"] = top
        report["scope"] += (", including two successive calls to the same leaf from the MIR entry"
                            if top.get("twice") else ", including one direct call from the MIR entry")
        arguments = ", ".join(str(top[k]) for k in ("argument", "second") if k in top)
        call = f'{top["callee"]}({arguments})'
        if top.get("twice"):
            call += f' then {top["callee"]}({top["intermediate"]})'
        print(f'Checked entry {top["name"]} at {top["pc"]:#x} calling {call}')
        print(f'Checked the startup wrapper and its return of {top["result"]} in W0')
        if top["darwin_stack_suffix"]:
            print("Checked the recognized Darwin stack helper suffix under its external call contracts")
        else:
            print("Different Darwin stack helper layout. Assuming the full helper contract.")
    (work / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    for s in selected:
        op = s["operator"]
        rhs = "y" if s["literal"] is None else str(s["literal"])
        expr = f"{op}(x, y)" if "select" in s else f"x {op} {rhs}"
        print(f'Checked {s["name"]} at {s["pc"]:#x}, u{s["bits"]} {expr}, MIR offset {s["pos"]}')
    print(f"Validated {len(selected)} selected function(s). The rest of the program is outside this result.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("functions", nargs="*", help="fully qualified names such as mylib::small")
    parser.add_argument("--validate-entry", action="store_true",
                        help="check the MIR entry, its supported direct calls and returns")
    parser.add_argument("--work", type=Path, help="retain the generated proof in a new directory")
    parser.add_argument("--mutations", action="store_true", help="check that damaged MIR and machine bytes fail")
    parser.add_argument("--proof-dir", type=Path, help="proof driver directory when using a custom --work")
    args = parser.parse_args()
    if not (args.validate_entry or args.functions):
        parser.error("name a function or use --validate-entry")
    exe = args.executable.resolve(strict=True)
    if args.work:
        args.work.mkdir()
        check(args.work.resolve(), exe, args.functions, args.mutations, args.proof_dir, args.validate_entry)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), exe, args.functions, args.mutations, args.proof_dir, args.validate_entry)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        raise SystemExit(f"validation failed: {e}") from e
