#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""programs.py: lets `macho_image::write` make the programs of ../lemmas/Whole.antt, TableWhole.antt,
SayingWhole.antt and HearingWhole.antt, and runs them.

    RATTLE=... ANTT=... programs.py OUT [FOLDER [PROGRAM...]]

OUT is where ../../check.sh has passed. The objects are the ones that the theorems are about: the prover computes them.
A statement that they are 0 is refused, and the error says what they are instead. The files go to FOLDER, or nowhere.
PROGRAM is main, sum, table, saying or hearing; all of them if none is named.
Each file has to pass `codesign -v`, to write what it should and to end with its status. With a byte of its signature changed, or a byte of its code,
macOS has to refuse it. `hearing` has to take 3 bytes from a pipe and leave the rest.
With `saying` or `hearing`, programs/failing.c calls the same routines for `write` and `read` where the call fails, and `read` with no room.
Each runs with a limit of 20 seconds and of LIMIT KiB of addresses. macOS refuses a limit below about 436,000,000."""
import os, re, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
crate = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(crate.parent))
keep = sys.argv[2] if len(sys.argv) > 2 else None
STATUS = {"main": 42, "sum": 55, "table": 42, "saying": 42, "hearing": 42}; chosen = sys.argv[3:] or list(STATUS); del sys.argv[2:]
import prove

proof = prove.Proof(prove.OUT + "/tree", prove.OUT + "/proved")
must = proof.must; proof.must = lambda *_: None; proof.logic(); proof.must = must  # wrong.py does the same.

CODE = "encode relative_opcode code_bytes little_endian overwrite set_bits word_at"
SLOT = f"""unfolding code_of draft_of copy_lines fill_lines compare_lines remainder_lines read_variant_lines
    write_tag_lines listings number_of power_of_two near_opcode {CODE}"""
MAIN = f"unfolding main_code steps prologue body code_for {CODE}"
SUM = f"""unfolding main_code front rest prologue body clear compare call_add subtract leave
    code_for joined_for draft_for near_opcode {CODE}"""
TABLE = f"""unfolding main_code front rest prologue body clear compare find_table load_entry call_add subtract leave
    code_for joined_for draft_for near_opcode {CODE}"""
SAYING = f"""unfolding main_code front rest prologue body find_table call_write call_exit child_id code_for
    joined_for draft_for near_opcode {CODE}"""

HEARING = SAYING.replace("call_write", "call_read")

def ask(questions):
    """What each of these computes to. The prover shows 100 errors at a time."""
    return [it for at in range(0, len(questions), 100) for it in ask_some(questions[at:at + 100])]

def ask_some(questions):
    """What each of these computes to: (module, expression, `unfolding` line)."""
    texts = {f"lemmas/{m}.antt": (crate / f"lemmas/{m}.antt").read_text().replace("\nfrom ", "\nfrom Rattle.arm64_darwin.specs.Lemmas.Encoded use piece, size, written_code\nfrom ", 1)
                                 .replace("Code use Code, little_endian, overwrite\n", "Code use Code, little_endian\n")
                                 .replace("Code use Code, little_endian\n", "Code use Code, little_endian, overwrite, set_bits, word_at\n")
             for m in ("Main", "SumCode", "TableCode", "SayingCode", "HearingCode")}
    for m in ("Encoded", "Objects"): texts[f"lemmas/{m}.antt"] = (crate / f"tests/{m}.antt").read_text()
    texts["specs/Lemmas.antt"] = (crate / "specs/Lemmas.antt").read_text() + "pub mod Encoded\npub mod Objects\n"
    where = {}
    for n, (module, expression, unfolding) in enumerate(questions):
        file = f"lemmas/{module}.antt"
        texts[file] += f"\nasked{n} : {expression} ≡ 0\n{unfolding}\nasked{n} = refl\n"
        where[module, texts[file].count("\n")] = n
    folder = f"{proof.src}/{prove.A}darwin/"
    try:
        for file, text in texts.items():
            if os.path.lexists(folder + file): os.remove(folder + file)
            Path(folder + file).write_text(text)
        said = proof.contracts("arm64_darwin")[1]
    finally:
        for file in texts:
            os.remove(folder + file)
            if (crate / file).exists(): os.symlink(crate / file, folder + file)
    answers = [0] * len(questions); errors = re.split(r"(?m)^error: ", said)[1:]
    # One that is 0 gives no error, so none may be left out.
    if not re.search(rf"found {len(errors)} errors?\b", said): sys.exit("not every error is here:\n" + said[-2000:])
    for error in errors:
        at = re.search(r"--> \S*/lemmas/(\w+)\.antt:(\d+):", error); number = re.search(r"(?:and the other has\s+`|`Path ℕ )(\d+)(?:`| 0`)", error)
        if not at or not number or (at[1], int(at[2])) not in where: sys.exit("no number in:\n" + error)
        answers[where[at[1], int(at[2])]] = int(number[1])
    return answers

def values(wanted):
    """The bytes of each of these: name -> (module, expression, `unfolding` line)."""
    lengths = ask([(module, f"size ({it})", unfolding) for module, it, unfolding in wanted.values()])
    pieces = [(name, part) for name, n in zip(wanted, lengths) for part in range(n // 64 + 1)]
    answers = ask([(wanted[name][0], f"piece {part} ({wanted[name][1]})", wanted[name][2]) for name, part in pieces])
    out = {name: 0 for name in wanted}
    for (name, part), answer in zip(pieces, answers): out[name] |= answer << 512 * part
    for (name, number), n in zip(out.items(), lengths):
        data = number.to_bytes(n + 1, "little")
        if data[n] != 1: sys.exit(f"{name} doesn't end where it should")
        out[name] = data[:n]
    return out

CONSTANTS, FUNCTION, TRAP, SETTINGS = 258, 261, 262, 263  # as in arm64_witness's Layout.antt

def symbols(data):
    """The items of `outline`: the bytes of each symbol, and the rest if it isn't code."""
    at = 0
    while at < len(data):
        first = at; kind = data[at]
        at += {0: 9, 1: 9, 3: {9: 10, 10: 3}.get(data[at + 1], 2)}[kind]; symbol = data[first:at]
        if data[at:at + 5] != bytes(5): sys.exit("an item with a name")
        at += 5; kind = data[at]; start = at; at += 1
        if kind in (1, 2):
            size = struct.unpack_from("<Q", data, at + 1)[0]; at += 1 + 8 + size + 8
            at += 1 + data[at] * (8 + 9 + 8) + 8
        elif kind == 3: at += 16
        elif kind != 0: sys.exit(f"an item of kind {kind}")
        yield symbol, None if kind == 0 else data[start:at]

def definitions():
    """The files that the app reads, one for each program."""
    wanted = {"outline": ("Objects", "outline", "unfolding outline items built_in_bytes child_id"),
              "table outline": ("Objects", "table_outline", "unfolding table_outline items built_in_bytes child_id table_compiled table_case"),
              "saying outline": ("Objects", "saying_outline", "unfolding saying_outline items built_in_bytes child_id saying_compiled saying_case"),
              "hearing outline": ("Objects", "hearing_outline", "unfolding hearing_outline items built_in_bytes child_id hearing_compiled hearing_case"),
              "write": ("Objects", "written_code (moving_code loads_write)", "unfolding code_bytes little_endian"),
              "read": ("Objects", "written_code asking_code", "unfolding code_bytes little_endian"),
              "exit": ("Objects", "written_code (leaving_code loads_exit)", "unfolding code_bytes little_endian"),
              "saying": ("SayingCode", "written_code main_code", SAYING), "hearing": ("HearingCode", "written_code main_code", HEARING),
              "opening": ("Objects", "written_code opening", "unfolding code_bytes little_endian"),
              "panic": ("Objects", "written_code panic_code", ""), "table": ("TableCode", "written_code main_code", TABLE),
              "start": ("Objects", "written_code the_start", "unfolding code_bytes little_endian"),
              "callee": ("Objects", "written_code callee", "unfolding code_bytes little_endian"),
              "branching": ("Objects", "written_code branching_code", "unfolding code_bytes little_endian"),
              "main": ("Main", "written_code main_code", MAIN), "sum": ("SumCode", "written_code main_code", SUM)}
    slots = [n for n in range(1, SETTINGS) if n not in (FUNCTION, CONSTANTS)]
    wanted |= {f"slot {n}": ("Objects", f"in_slot {n}", SLOT) for n in slots}
    unused = {it for name in STATUS if name not in chosen for it in (name, f"{name} outline")}
    global parts; parts = values({name: it for name, it in wanted.items() if name not in unused})
    function = lambda n: bytes([0]) + struct.pack("<Q", n)
    # The symbols of the runtime's items, in the order of their slots, and the others.
    code = {bytes([3, 0]): "start", function(1): "callee", function(3): "branching", bytes([3, 7]): "slot 1", bytes([3, 13]): "slot 2", bytes([3, 14]): "slot 3",
            bytes([3, 16]): "slot 4", bytes([3, 1]): f"slot {TRAP}", **{bytes([3, 10, n]): f"slot {n + 5}" for n in range(256)}}
    for program in chosen:
        items = list(symbols(parts[f"{program} outline" if program in ("table", "saying", "hearing") else "outline"]))
        # Their names are hashes. They are in the order of Slots.antt.
        code |= dict(zip([symbol for symbol, _ in items if symbol[:2] == bytes([3, 9])], ("write", "exit", "read"), strict=True))
        if program in ("table", "saying", "hearing"): code |= {bytes([3, 0]): "opening", bytes([3, 12]): "panic"}
        out = struct.pack("<I", len(items))
        for symbol, rest in items:
            out += symbol + bytes(5) + (rest or bytes([0]) + parts[{**code, function(0): program}[symbol]])
        yield program, out

def app(work):
    """`programs/main.rt`, compiled, with this source tree's crates."""
    sys.path.insert(0, str(Path(prove.REPO) / "rattle/tests/rattle-mac"))
    import macho_link
    macho_link.RATTLE = os.environ.get("RATTLE_REAL") or prove.RATTLE
    macho_link.build_driver(work, crate / "tests/programs/main.rt", {"compiler/backend/macho/image": "macho_image", "compiler/backend/object": "object",
                                                                     "compiler/encoding": "encoding", "compiler/pool": "pool"})
    return work / "driver"

LIMIT = 450000000
def run(*words):
    return subprocess.run(["/bin/sh", "-c", f'ulimit -v {LIMIT} || exit 99; exec "$0" "$@"', *words], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)

def failing(work):
    """The routines for `write` and `read`, called where they fail. Their distances are the assembler's to fill in."""
    for name, size, gaps in (("write", 94, (45, 52, 59)), ("read", 190, (46, 53, 60, 141, 148, 155))):
        words = struct.unpack_from(f"<{size}I", parts[name], 4)
        if any(words[at] for at in gaps): sys.exit(f"the distances of {name} aren't where they should be")
        (work / f"{name}.inc").write_text("".join('".long ' + ("_imports - (. + 4)" if at in gaps else hex(word)) + '\\n"\n' for at, word in enumerate(words)))
    subprocess.run(["cc", "-w", "-I", work, "-o", work / "failing", crate / "tests/programs/failing.c"], check=True)
    r = run(work / "failing"); tell(r.returncode == 0, f"failing ends with {r.returncode}\n{r.stdout.decode()}{r.stderr.decode()}")

bad = 0
def tell(good, text):
    global bad; bad += not good; print("ok " if good else "BAD", text, flush=True)

with tempfile.TemporaryDirectory() as at:
    work = Path(at); driver = app(work)
    for name, data in definitions():
        status = STATUS[name]
        imports = {"table": ["_sigaction"], **dict.fromkeys(("saying", "hearing"), ["_sigaction", "_read", "_write", "___error", "_OSAtomicAdd32", "_pread"])}.get(name, [])
        (work / f"{name}.definitions").write_bytes(data); file = work / name
        r = run(driver, file, work / f"{name}.definitions", "__exit", *imports)
        if r.returncode: tell(False, f"{name}: {r.stderr.decode()}"); continue
        file.chmod(0o755)
        signed = subprocess.run(["codesign", "-v", "--strict", file], capture_output=True, text=True)
        tell(signed.returncode == 0, f"{name}: codesign {signed.stderr.strip() or 'has nothing to say'}")
        if name == "hearing":
            reads, writes = os.pipe(); os.write(writes, b"abcde"); os.close(writes)
            r = subprocess.run(["/bin/sh", "-c", f'ulimit -v {LIMIT} || exit 99; exec "$0"', file], stdin=reads, capture_output=True, timeout=20)
            left = os.read(reads, 9); os.close(reads); tell(left == b"de", f"hearing: leaves {left} of b'abcde' in the pipe")
        else: r = run(file)
        tell(r.returncode == status and r.stdout == (bytes([7, 14, 21]) if name == "saying" else b"") and not r.stderr,
             f"{name}: {file.stat().st_size} bytes, writes {list(r.stdout)} and ends with {r.returncode}")
        if keep: shutil.copy(file, keep)
        bytes_there = bytearray(file.read_bytes())
        # A hash in the signature, and a byte of the start code's page.
        text = next(struct.unpack_from("<Q", bytes_there, i + 40)[0] for i in range(32, 32 + 7 * 72, 72) if bytes_there[i + 8:i + 21] == b"__RATTLE_TEXT")
        for what, place in (("its signature", len(bytes_there) - 40), ("its code", text)):
            wrong = work / f"{name}-wrong"; changed = bytearray(bytes_there); changed[place] ^= 1
            wrong.unlink(missing_ok=True); wrong.write_bytes(changed); wrong.chmod(0o755)
            r = run(wrong)
            tell(r.returncode < 0, f"{name} with a byte of {what} changed: " + (f"killed by signal {-r.returncode}" if r.returncode < 0 else f"ends with {r.returncode}"))
    if {"saying", "hearing"} & set(chosen): failing(work)
print(f"{'FAILED' if bad else 'passed'}: {bad} surprises"); sys.exit(bad > 0)
