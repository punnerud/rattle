# SPDX-License-Identifier: Apache-2.0
"""Run one decoded baseline call from its Mach-O bytes inside AnTT."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
mir = here.parent/"M7-mir-step"
steps = here.parent/"M7-steps"
sys.path[:0] = [str(mir), str(here.parent/"M7-writes")]
from boundary import Reader, verify
from wire import stage_wire
from replay_records import stage as stage_replay, negative as reject_replay
from coverage_pages import stage as stage_coverage, negative as reject_coverage
from measure import section
layout_dir = here.parent / "M7-layout"
sys.path.insert(0, str(layout_dir))
from macho_facts import trace_words
from checked_layout import execution_layout
sys.path.insert(0, str(here.parent/"M7-fixups"))
from fixup_facts import stream_source

family = len(sys.argv) == 4 and sys.argv[2] == "--literal"
literal = int(sys.argv[3]) if family else 41
if not family and len(sys.argv) != 2:
    raise SystemExit("usage: check.py M7_PATH_DIRECTORY [--literal N]")
work = Path(sys.argv[1])
exe = work/"p"
caller, callee = verify(work/"mylib.mir", work/"p.build/prove/p.mir", literal)
text = section(exe.read_bytes())
layout = subprocess.check_output(["otool", "-l", exe], text=True)
base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
verdict = (work/"p.build/prove/p.mir").read_bytes()
# A fixed input window. AnTT determines the endpoint of the eighth unit.
image = {"caller": caller, "callee": callee, "window": verdict[:1024]}
# Python locates the second window after the large intervening unit.
# AnTT decodes units 9, 11, 12 and 13 and requires exact shapes.
reader = Reader(verdict)
reader.take(12)
if reader.count() != 15:
    raise ValueError("unexpected unit count")
seen = {}
for _ in range(10):
    reader.unit(seen)
start = reader.pos
for _ in range(3):
    reader.unit(seen)
image["lease-window"] = verdict[start:reader.pos]
for line in (work/"p.build/prove/objects.tsv").read_text().splitlines():
    if line.startswith(("crate\tapp\t", "crate\tmylib\t", "crate\tglobal\t")):
        _, crate, directory = line.split("\t")
        key = "lib" if crate == "mylib" else crate
        image[key+"-file"] = (work/(crate+".mir")).read_bytes()
        with (Path(directory)/(crate+".rto")).open("rb") as obj:
            image[key+"-object"] = obj.readline(64)
for field, pc, size in [("child", 0x100004010, 68), ("parent", 0x100004070, 60),
                        ("overflow", 0x1000041C0, 4)]:
    if not base <= pc <= base + len(text) - size:
        raise ValueError(field)
    image[field] = text[pc-base:pc-base+size]

expected, trace = trace_words(exe)
if not trace or len(expected) != 33:
    raise ValueError("expected all 33 words of the linked call")
if family:
    if exe.read_bytes() != (work/"p.build/prove/p").read_bytes():
        raise ValueError("changed driver executable")
    subprocess.run(["codesign", "--verify", exe], check=True)
    if (work/"end").read_text() != f"returned {literal+1}\n" or subprocess.run(
            [exe], timeout=20).returncode != literal + 1:
        raise ValueError("unexpected interpreter or native result")
    expected[0x10000408C] = 0xD2800000 + 32 * literal
layout_src = execution_layout(exe.read_bytes(), expected)
layout_src = "from MirStep.Entries use fixed-image, text-intact\nfrom std.Path use ap, ◌∙◌\n" + layout_src + "\n" + (here/"Fetch.antt").read_text()
for i, pc in enumerate(sorted(expected)):
    layout_src += f"""
pub proved-{i} : (z : ℕ) → text-end + z ≤ 2 ^ 64 →
    program-word z ({pc} + z) ≡ {expected[pc]}
proved-{i} z fits = checked-at z {pc} fits refl ∙ fetch-{i} z fits
"""
config = json.loads((steps/"antt-project.json").read_text())
config["name"] = "MirStep"
config["mounts"]["A64Steps"] = "."
config["mounts"]["DarwinMemory"] = "../M7-memory"
config["mounts"]["DarwinFrame"] = "../M7-frame-preservation"
config["mounts"] = {k: str((steps/v).resolve()) for k, v in config["mounts"].items()}
imports = """pub mod Format
pub mod Utf8
pub mod Primitives
pub mod Parser
pub mod Shape
pub mod Shapes
pub mod Sound
pub mod Pages
pub mod Coverage
pub mod Replay
from MirStep.Replay use replayed, replayed-all, tail-ids
from MirStep.Coverage use audit, reviewed
from MirStep.Format use Format as Decoder, return, fail, ◌>>=◌
from MirStep.Primitives use compact, little_endian, raw_bytes, list_of, repeat, short_byte_string, byte_string, text
pub mod Entries
from MirStep.Entries use pointer-end, fixed-image, final-pointers
pub mod Loaded
from MirStep.Loaded use program-word, post-fetch, text-end, """ + ", ".join(f"proved-{i}" for i in range(len(expected))) + """
pub mod Flags
from MirStep.Flags use ge, compare
from native.Bool use leb
from DarwinMemory use load
from Rattle.base.specs.Item use item_id, child_id
from native.List use get_or, length
from std.List use ◌++◌
from RattleLemmas.Widths use w8, w32
from std.Path use subst⁻¹, sym, ap, ◌∙◌
from Prim.Native.Nat use ◌≤◌
from Prim.Native.Nat use ◌*◌, ◌/◌, ◌%◌, ◌-◌, ◌^◌
from A64Steps use target26
from A64Branches use holds
"""
payload = imports + (mir/"Payload.antt").read_text()
core = "\n".join((here/name).read_text() for name in ("AddFlags.antt", "Run.antt", "Slide.antt", "Leaf.antt", "Stack.antt", "Literal.antt", "Wire.antt", "Packed.antt", "Companions.antt", "Envelope.antt"))
machine = "\n".join((core, (here/"Bytes.antt").read_text(), (here/"Pointer.antt").read_text(), (here/"Range.antt").read_text(),
                     (here/"Outcomes.antt").read_text(), (here/"Saves.antt").read_text()))
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    (root/"antt-project.json").write_text(json.dumps(config))
    src = root/"src"
    src.mkdir()
    stage_wire(src)
    groups = stage_coverage(src, Reader(verdict))
    records = stage_replay(src, work, verdict)
    (src/"Entries.antt").write_text(stream_source(exe.read_bytes()))
    (src/"Loaded.antt").write_text(layout_src)
    shutil.copyfile(mir/"Lib.antt", src/"Increment.antt")
    shutil.copyfile(here.parent/"M7-flags/src/Lib.antt", src/"Flags.antt")
    inputs = "".join(f"\nabbrev pub {k} : List ℕ\n{k} = [ {', '.join(map(str,v))} ]\n" for k,v in image.items())
    inputs += f"""
abbrev pub fixture-arg : ℕ
fixture-arg = {literal}
abbrev pub fixture-result : ℕ
fixture-result = fixture-arg + 1
"""
    (src/"Lib.antt").write_text(payload + inputs + machine)
    cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", src]
    subprocess.run(cmd, check=True, timeout=900)
    # The positive run checked every module. For each refusal request only
    # the target file, skipping diagnostic retries on intentionally bad terms.
    bad_cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-advice", src/"Lib.antt"]
    reject_replay(src, bad_cmd[:-1], records)
    reject_coverage(src, bad_cmd[:-1], verdict, groups)
    # Reject reading from the neighbouring word after rebasing. Checking
    # Loaded separately keeps a failed fetch from cascading into the CPU proof.
    key = "little (fixed-image (mapped-text z) z) pc"
    if layout_src.count(key) != 1:
        raise ValueError("review post-rebase reader")
    (src/"Loaded.antt").write_text(layout_src.replace(key, key[:-2] + "(pc + 4)"))
    damaged = subprocess.run(bad_cmd[:-1] + [src/"Loaded.antt"], text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
    if damaged.returncode != 1 or "in `checked-at`" not in damaged.stdout:
        raise ValueError(damaged.stdout[:900])
    print("Rejected adjacent post-rebase instruction", flush=True)
    (src/"Loaded.antt").write_text(layout_src)
    mutants = {}

    def add_mutant(theorem, before, after):
        # Keep the original lemmas available so each refusal is independent.
        start = machine.index("pub " + theorem + " :")
        decl = machine[start:].split("\n\n", 1)[0]
        if before not in decl or before == after:
            raise ValueError((theorem, before))
        label = f"bad-{len(mutants)}-{theorem}"
        mutants[label] = decl.replace(before, after, 1).replace(
            "pub " + theorem + " :", "pub " + label + " :").replace(
            "\n" + theorem + " ", "\n" + label + " ")

    def check_mutants(base=core):
        (src/"Lib.antt").write_text(payload + inputs + base + "\n\n" +
                                    "\n\n".join(mutants.values()) + "\n")
        bad = subprocess.run(bad_cmd,
                             text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        missing = [label for label in mutants if f"in `{label}`" not in bad.stdout]
        if bad.returncode != 1 or missing or "in `consistent-replay`" in bad.stdout:
            raise ValueError((missing, bad.stdout[-1200:]))
        print("Rejected", *mutants, flush=True)
        mutants.clear()

    # Mutate the inputs to the actual replay predicate inside AnTT. This
    # bypasses the Python checksum and fixture rejection paths entirely.
    replay = ["envelope", "app-file", "lib-file", "global-file",
              "app-object", "lib-object", "global-object"]
    for label, field, i in [
        ("object-version", "app-object", 8),
        ("object-kind", "lib-object", 24),
        ("mir-version", "global-file", 9),
        ("versions-size", "app-file", 28),
        ("limits", "lib-file", 46),
        ("functions", "app-file", 58),
        ("argument", "app-file", 59 + 13 + 9 + 47),
        ("reordered-body", "app-file", 481),
        ("declaration", "global-file", 113),
        ("lease", "global-file", 145),
        ("global-foreign", "global-file", -9),
        ("global-checksum-length", "global-file", -1),
        ("foreign-count", "lib-file", -9),
        ("short-checksum", "app-file", -1),
    ]:
        data = image[field]
        if i < 0:
            i += len(data)
        value = [] if label in {"short-checksum", "global-checksum-length"} else [data[i] ^ 1]
        change = f"(take {i} {field} ++ [ {', '.join(map(str, value))} ] ++ drop {i+1} {field})"
        args = " ".join(change if key == field else key for key in replay)
        name = "bad-replay-" + label
        mutants[name] = f"pub {name} : replay-ok {args} ≡ true\n{name} = refl"
    mutants["bad-replay-extra-prefix"] = """pub bad-replay-extra-prefix :
    replay-ok (envelope ++ [ 0 ]) app-file lib-file global-file app-object lib-object global-object ≡ true
bad-replay-extra-prefix = refl"""
    # Change the entry ID consistently in the verdict header, first named
    # item and replay unit. Only the path-derived ItemId should reject it.
    entry = image["window"][4] ^ 1
    forged = f"(take 4 envelope ++ [ {entry} ] ++ take 9 (drop 5 envelope) ++ [ {entry} ] ++ drop 15 envelope)"
    app = f"(take 59 app-file ++ [ {entry} ] ++ drop 60 app-file)"
    base = core.split("pub entry-matches :", 1)[0]
    base += f"""
pub consistent-replay : replay-ok {forged} {app} lib-file global-file app-object lib-object global-object ≡ true
consistent-replay = refl
"""
    mutants["bad-entry-id"] = f"""pub bad-entry-id : linked-items {forged} {app} ≡ true
unfolding child_id
bad-entry-id =
    let others : companions (expected-wire {forged}) ≡ true = companions-accepted.0 in
    rw (others, companions-accepted.1) refl"""
    for i in [96, 285, 775]:
        value = image["window"][i] ^ 1
        label = f"bad-companion-path-{i}"
        mutants[label] = f"""pub {label} :
    companion-paths (expected-wire (take {i} envelope ++ [ {value} ] ++ drop {i+1} envelope)) ≡ true
unfolding child_id
{label} = refl"""
    # Replace one ID at a time without changing the 340-item count.
    for i, j in [(0, 9), (8, 339), (9, 10), (293, 294), (295, 330), (338, 339)]:
        name = f"bad-alias-{i}-{j}"
        mutants[name] = f"""pub {name} :
    distinct-ids (take {i} inventory ++ [ get_or inventory {j} 0 ] ++ drop {i+1} inventory) ≡ true
{name} = refl"""
    add_mutant("small-units", "wire-unit.read leftover", "wire-unit.read (drop 1 leftover)")
    add_mutant("small-units", "repeat wire-unit 3", "repeat wire-unit 2")
    add_mutant("small-units", "read lease-window", "read (lease-window ++ [ 0 ])")
    for i in [0, 4, 13, 30, 78]:
        changed = f"(take {i} lease-window ++ [ 255 ] ++ drop {i+1} lease-window)"
        add_mutant("companions-accepted", "checked-lease lease-window", "checked-lease " + changed)
    for name in [b"global::extern-allocate", b"global::extern-deallocate",
                 b"global::extern-reallocate", b"global::extern-allocate_zeroed",
                 b"app::__default_allocator::HEAP", b"global::extern-Held"]:
        # Preserve wire framing, damage only the first payload byte.
        i = image["window"].index(name) + len(name) + 4
        changed = f"(take {i} envelope ++ [ 255 ] ++ drop {i+1} envelope)"
        add_mutant("companions-accepted", "expected-wire envelope", "expected-wire " + changed)
    add_mutant("wire-checked", "expected-wire envelope, leftover", "expected-wire envelope, drop 1 leftover")
    add_mutant("wire-checked", "wire-prefix.read window", "wire-prefix.read (drop 1 window)")
    add_mutant("wire-framing", "length envelope - 1", "length envelope - 0")
    add_mutant("wire-framing", "[ 255, 15, 0, 0, 0 ]", "[ 15 ]")
    add_mutant("wire-names", "0xed, 0xa0", "0xed, 0x9f")
    add_mutant("wire-names", "0xf4, 0x90", "0xf4, 0x8f")
    add_mutant("wire-names", "2, 0xe2", "3, 0xe2")
    # Malformed functions must fail shape validation. Syntactically
    # valid changes to the callee and operator must fail the projection.
    for field, i, replacement in [("caller", 27, 255), ("callee", 29, 24)]:
        damaged = f"(take {i} {field} ++ [ {replacement} ] ++ drop {i+1} {field})"
        add_mutant("packed-checked", "packed-valid "+field, "packed-valid "+damaged)
    add_mutant("packed-checked", "packed-valid caller", "packed-valid (caller ++ [ 0 ])")
    for field, op, i, value in [
        ("caller", "argument", 30, 0), ("caller", "argument", 57, 1),
        ("callee", "increment", 36, 1), ("callee", "increment", 37, 1),
        ("callee", "increment", 41, 1), ("callee", "increment", 55, 0),
    ]:
        changed = f"(take {i} {field} ++ [ {value} ] ++ drop {i+1} {field})"
        add_mutant("packed-checked", f"packed-{op} {field}", f"packed-{op} {changed}")
    check_mutants(base)

    for theorem, before, after in [
        ("pair-bytes", "i < 16", "i ≤ 16"),
        ("caller-ready", "floor + 16", "floor + 15"),
        ("child-ready", "floor + 112", "floor + 111"),
        ("child-ready", "g m) x 1", "g m) x 2"),
        ("denied-first", "s < floor + 16", "s ≤ floor + 16"),
        ("denied-second", "s < floor + 112", "s ≤ floor + 112"),
        ("denied-second", "0x100004010 + z", "0x100004014 + z"),
        ("denied-second", "(outer s f l m)", "m"),
        ("protected", "floor + 16 ≤ k", "floor + 15 ≤ k"),
        ("spill-bytes", "child-fp 32", "child-fp 128"),
        ("guarded-indirect", "0x100028010", "0x100028000"),
        ("stop-first", "g m) x 0", "g m) x 1"),
        ("stop-first", "l a (s - 16", "l x (s - 16"),
        ("stop-second", "0x100004094 + z", "0x100004090 + z"),
        ("stop-second", "x (u - 96) false", "a (u - 96) false"),
        ("stop-second", "g m) x 8", "g m) x 7"),
        ("stop-return", "g m) x 23", "g m) x 22"),
        ("stop-return", "final-for z s f l x", "final-for z s f l a"),
        ("indirect-outcome", "ltb gap 96", "ltb gap 97"),
        ("indirect-outcome", "ltb gap 208", "ltb gap 207"),
        ("indirect-outcome", "0x100028010", "0x100028000"),
        ("indirect-outcome", "gap ≤ s", "gap ≤ s + 1"),
        ("indirect-outcome", "x < 42", "x < 43"),
        ("variant-match", "(variant-app x)", "(variant-app (x + 1))"),
        ("variant-read", "variant-envelope x ++ leftover", "variant-envelope (x + 1) ++ leftover"),
        ("variant-packed", "some x", "some (x + 1)"),
        ("contract-eval", "ltb x 42", "ltb x 43"),
        ("contract-reject", "contract-result 42", "contract-result 41"),
        ("variant-fetch", "0x10000408C + z", "0x100004088 + z"),
        ("variant-fetch", "32 * x", "32 * x + 1"),
        ("contract-range", "x < 42", "x < 43"),
        ("contract-range", "x (x + 1) true", "x (x + 2) true"),
        ("indirect-range", "0x100028010", "0x100028000"),
        ("original-range", "take 30 child", "take 29 child"),
        ("literal-entry", "take 6 child", "take 5 child"),
        ("literal-call", "x < 255", "x ≤ 255"),
        ("literal-call", "take 23 child", "take 22 child"),
        ("literal-mir", "argument body ≡ some x", "argument body ≡ some (x + 1)"),
        ("literal-linked", "with-literal z k t fixture-arg", "with-literal z k t (fixture-arg + 1)"),
        ("verdict-literal", "a b fixture-arg g m", "a b (fixture-arg + 1) g m"),
        ("mov-arg-step", "v < 65536", "v ≤ 65536"),
        ("mov-arg-step", "t.lr v t.acc", "t.lr (v + 1) t.acc"),
        ("mov-arg-guards", "0xD2800001 ≡ false", "0xD2800001 ≡ true"),
        ("mov-arg-guards", "0xD2A00000 ≡ false", "0xD2A00000 ≡ true"),
        ("add-byte-flag", "x < 256", "x < 2 ^ 64"),
        ("add-boundaries", "plus-ge (2 ^ 63) ≡ false", "plus-ge (2 ^ 63) ≡ true"),
        ("indirect-verdict", "cpu l s f l", "cpu f s f l"),
        ("indirect-verdict", "s ≤ x → out.mem", "s - 8 ≤ x → out.mem"),
        ("indirect-verdict", "pos out.acc", "pos (out.acc + 1)"),
        ("indirect-first", "take 7 child", "take 6 child"),
        ("indirect-second", "take 15 child", "take 14 child"),
        ("indirect-child", "0x100028000", "0x100028010"),
        ("indirect-caller", "0x100028010", "0x100028000"),
        ("rx-only", "z % 4 ≡ 0", "z % 2 ≡ 0"),
        ("rx-linked-load", "take 30 child", "take 31 child"),
        ("linked-load", "load 8 (returned-bytes", "load 7 (returned-bytes"),
        ("aligned-write", "p % 8 ≡ 0", "p % 4 ≡ 0"),
        ("aligned-write", "offset : addr ≡ p → x % 8 ≡ x - p", "offset : addr ≡ p → x % 8 ≡ x - p + 1"),
        ("final-for-agree", "s - 144 = omega", "s - 143 = omega"),
        ("return-bytes", "take 30 child", "take 29 child"),
        ("first-trap-bytes", "saved-bytes s f l", "saved-bytes s l f"),
        ("second-trap-bytes", "nested-bytes z s f l", "nested-bytes z s l f"),
        ("leaf-mir", "x % 256 < 255 →", "x % 256 < 256 →"),
        ("leaf-return", "k + 112 ≤ s →", "k + 111 ≤ s →"),
        ("leaf-return", "cpu l s f l x (x % 256 + 1)", "cpu l s f l x (x + 1)"),
        ("leaf-trap", "s < k + 112 →", "s < k + 113 →"),
    ]:
        add_mutant(theorem, before, after)
    check_mutants(machine)
    # Copy the eighth function ID over the first declaration's ID. Both
    # selected bodies and the direct call operand are left intact.
    duplicate = bytearray(image["window"])
    decl = duplicate.index(b"app::__default_allocator::HEAP") - 9
    func = duplicate.index(b"mylib::next") - 9
    duplicate[decl:decl+8] = duplicate[func:func+8]
    # Keep the MIR and machine model fixed when corrupting a linked word.
    for name, field, offset, bit, theorem in [
        ("duplicate callee ID", "window", decl, None, "entry-matches"),
        ("change the verdict limits", "window", 0, 1, "entry-matches"),
        ("change the entry point", "window", 4, 1, "entry-matches"),
        ("change the caller length", "window", 32, 1, "companions-accepted"),
        ("change the call target", "window", 66, 1, "entry-matches"),
        ("change an intervening unit count", "window", 95, 1, "companions-accepted"),
        ("change the callee ID", "window", 907, 1, "entry-matches"),
        ("move both parent spill accesses", "parent", 40, None, "footprint"),
        ("wrong call destination", "parent", 32, 1, "agreement"),
        ("wrong argument", "parent", 28, 32, "agreement"),
        ("reload the wrong spill", "child", 51, 0, "agreement"),
        ("missing restore", "child", 60, 1, "agreement"),
        ("wrong return register", "parent", 56, 32, "agreement"),
        ("broken overflow branch", "child", 20, 1, "guards"),
        ("unknown trap", "overflow", 0, 1, "guards"),
        ("changed verdict", "caller", 47, 1, "agreement"),
    ]:
        original = image[field]
        altered = bytearray(original)
        if field == "window" and bit is None:
            altered = duplicate
        elif bit is None:
            # Reuse the child's STUR/LDUR pair at -32. The result is unchanged.
            altered[offset:offset+8] = image["child"][48:56]
        elif bit:
            altered[offset] ^= bit
        else:
            # Replace LDUR X6,[X29,#-32] with LDUR X6,[X29,#-24].
            altered[48:52] = original[40:44]
        old = f"{field} = [ {', '.join(map(str, original))} ]"
        new = f"{field} = [ {', '.join(map(str, altered))} ]"
        if old == new or inputs.count(old) != 1:
            raise ValueError(name)
        # Check the targeted theorem before the general guard proofs. A broken
        # PC can make elaborating unrelated symbolic execution paths expensive.
        prefix = core if field == "window" else machine.split("abbrev pub parent-check", 1)[0]
        (src/"Lib.antt").write_text(payload + inputs.replace(old, new) + prefix)
        bad = subprocess.run(bad_cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{name}: {bad.stdout[:600]}")
        if theorem == "footprint" and any(f"in `{other}`" in bad.stdout
                                            for other in ("agreement", "preserved", "guards")):
            raise ValueError("spill move also changed control flow or the result")
        print("Rejected", name, flush=True)
    for theorem, before, after in [
        ("first-guard", "proved-17 z space", "proved-18 z space"),
        ("outer-trap", "proved-22 z space", "proved-23 z space"),
        ("enter-call", "let ret : lr ≡ 0x100004094 + z", "let ret : lr ≡ 0x100004094"),
        ("finish", "0x100004098, 0x10000409C ]", "0x100004098, 0x1000040A0 ]"),
    ]:
        add_mutant(theorem, before, after)
    check_mutants()
    for theorem, before, after in [
        ("slid-call", "0x10000404c, 0x100004050, 0x100004094,", "0x10000404c, 0x100004050, 0x100004098,"),
        ("slid-return", "3992 (0x100004094 + z)", "3992 0x100004094"),
        ("slid-traps", "0x10000401C, 0x100004020, 0x100004024, 0x1000041C0 ]", "0x10000401C, 0x100004020, 0x100004024, 0x1000041C4 ]"),
    ]:
        if core.count(before) != 1:
            raise ValueError(before)
        (src/"Lib.antt").write_text(payload + inputs + core.replace(before, after))
        bad = subprocess.run(bad_cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{theorem}: {bad.stdout[:600]}")
        print("Rejected wrong address in", theorem, flush=True)
    # The saved LR at SP - 8 may differ from the initial word on all three paths.
    for theorem, before, after in [
        ("caller-frame", "s ≤ x →", "s - 8 ≤ x →"),
        ("inner-frame", "s ≤ x →", "s - 8 ≤ x →"),
        ("outer-frame", "s ≤ x →", "s - 8 ≤ x →"),
        ("caller-below", "x + 144 < s", "x + 144 ≤ s"),
        ("inner-below", "x + 112 < s", "x + 112 ≤ s"),
        ("outer-below", "x + 16 < s", "x + 16 ≤ s"),
    ]:
        add_mutant(theorem, before, after)
    # Crossing a guard by one byte must invalidate the corresponding proof.
    for theorem, before, after in [
        ("linked-return", "k + 208 ≤ s →\n    run-at", "k + 207 ≤ s →\n    run-at"),
        ("inner-trap", "k + 96 ≤ s → s < k + 208", "k + 96 ≤ s → s < k + 209"),
        ("outer-trap", "k ≤ s → s < k + 96", "k ≤ s → s < k + 97"),
        ("enough", "k ≤ 3888", "k ≤ 3889"),
        ("parent-short", "4000 < k", "3999 < k"),
        ("child-short", "3888 < k", "3887 < k"),
    ]:
        add_mutant(theorem, before, after)
    check_mutants()
