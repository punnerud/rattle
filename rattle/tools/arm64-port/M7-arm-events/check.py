# SPDX-License-Identifier: Apache-2.0
"""Check event proofs and optionally bind them to Quick Mach-O code."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M7-writes"))
from measure import section
from dispatch import dispatch


def extract(obj, linked=None):
    raw = obj.read_bytes()
    code = section(raw)
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    entries = [(int(a, 16), name) for a, name in re.findall(
        r"^([0-9a-fA-F]+) [tT] (.+)$", symbols, re.M)]
    info = subprocess.check_output(["otool", "-rv", obj], text=True)
    header = "Relocation information (__TEXT,__text) "
    text = info.split(header, 1)[1].split("Relocation information", 1)[0]
    # Mach-O long relocations affect four bytes. Conservatively allow
    # up to eight bytes of overlap for other encodings.
    reloc = [(int(a, 16), 4 if length == "long" else 8)
             for a, length in re.findall(r"^([0-9a-fA-F]{8})\s+\S+\s+(\S+)", text, re.M)]
    if len(reloc) != int(text.split()[0]):
        raise ValueError("unrecognized text relocation")

    def body(symbol, offset, size, call=None, at=None):
        candidates = []
        for start, name in entries:
            if name != symbol or (at is not None and start != at):
                continue
            end = min((a for a, _ in entries if a > start), default=len(code))
            pc = start + offset
            if pc % 4 or pc + 4 * size > end:
                continue
            words = list(struct.unpack_from(f"<{size}I", code, pc))
            if call:
                # Duplicate monomorphization names. Select by forward BL target.
                i, target = call
                if pc + 4 * (i + words[i] % (1 << 26)) != target:
                    continue
            if any(pc - width < a < pc + 4 * size for a, width in reloc):
                raise ValueError("relocation overlaps " + name)
            candidates.append((pc, words))
        if len(candidates) != 1:
            raise ValueError("review layout of " + symbol)
        return candidates[0]

    st, publish = body("atomic::publish", 0, 3)
    ld, observe = body("atomic::observe", 0, 5)
    w, writer = body("atomic::main::closure-3::FnOnce::call_once", 20, 5, (4, st))
    r, reader = body("std::thread::join_task", 108, 11, (1, ld))
    # Extend the same slices back to their respective function entries.
    wp, writer_full = body("atomic::main::closure-3::FnOnce::call_once", 0, 10, (9, st))
    rp, reader_full = body("std::thread::join_task", 0, 38, (28, ld))
    if wp + 20 != w or rp + 108 != r:
        raise ValueError("inconsistent entry")
    first, second = writer_full[:5], reader_full[:27]
    start = rp + 76 + 4 * (second[19] % (1 << 26))
    if (start, "std::thread::try_start") not in entries:
        raise ValueError("unexpected thread entry point")

    # The short frame branch must reach the function's own B to _overflow.
    overflow, = (a for a, name in entries if name == "_overflow")

    def below(pc, word):
        disp = word >> 5 & 0x7ffff
        jump, = struct.unpack_from("<I", code, pc + 4 * disp)
        if jump >> 26 != 5 or pc + 4 * disp + 4 * ((jump & 0x3ffffff ^ 0x2000000) - 0x2000000) != overflow:
            raise ValueError("review the stack limit branch")
        return disp

    main, caller = body("atomic::main", 0x1d0, 17, (16, rp))
    thunk_pc, thunk = body("atomic::main::closure-3::FnOnce::call_once.thunk", 0, 3)
    _, prologue = body("std::thread::try_start", 0, 17, at=start)
    _, copy = body("std::thread::try_start", 0xe4, 11, at=start)
    spawn, = (a for a, name in entries if name == "_spawn")
    s1, first_path = body("std::thread::try_start", 0x118, 16, at=start)
    s2, retry_path = body("std::thread::try_start", 0x164, 16, at=start)
    _, keep = body("_spawn", 0x24, 2)
    request_pc, request = body("_spawn", 0xe0, 8)
    callback, entry = body("_spawn", 0x18c, 10)
    _, invoke = body("_spawn", 0x2b0, 4)
    call = request_pc + 32
    # Only this particular BL is expected to carry a text relocation.
    overlap = [a for a, width in reloc if call - width < a < call + 4]
    if (overlap != [call] or not re.search(
            rf"^{call:08x}\s+True\s+long\s+True\s+BR26\s+False\s+_pthread_create$", text, re.M)):
        raise ValueError("expected unique BR26 relocation to _pthread_create")
    branch, = struct.unpack_from("<I", code, call)
    _, add = body("atomic::add", 0, 3)
    _, attempt = body("atomic::attempt", 0, 6)
    verified = dispatch(raw, start, thunk_pc, body, linked)
    return (keep, request, entry, invoke), verified + f"""
pub runtime : Bootstrap {request_pc+20} {callback} {keep} {request} {entry} {invoke}
runtime = (refl, refl, refl, refl, refl)

pub external_call : let bl : ℕ = {branch} in bl ≡ 0x94000000
external_call = refl

pub emitted : Layout quick {writer[4]} {reader[1]} {writer} {publish} {reader} {observe}
emitted = (refl, refl, refl, refl)

pub writer_call : Calls {w+16} {writer[4]} {st}
writer_call = (refl, omega, refl)

pub reader_call : Calls {r+4} {reader[1]} {ld}
reader_call = (refl, omega, refl)

pub entries : Entry {below(wp + 8, first[2])} {below(rp + 8, second[2])} {second[19]} {second[25]} {first} {second}
entries = (refl, refl)

pub start_call : Calls {rp+76} {second[19]} {start}
start_call = (refl, omega, refl)

pub main_call : Calls {main+64} {caller[16]} {rp}
main_call = (refl, omega, refl)

pub captured : Capture {caller[16]} {caller} {thunk} × ({thunk_pc+8} + 8 ≡ {wp})
captured = ((refl, refl), refl)

pub started : Start {below(start + 8, prologue[2])} {prologue} {copy}
started = (refl, refl)

pub direct : Spawn {first_path[3]} {first_path} × Calls {s1+12} {first_path[3]} {spawn}
direct = (refl, (refl, omega, refl))

pub retried : Spawn {retry_path[3]} {retry_path} × Calls {s2+12} {retry_path[3]} {spawn}
retried = (refl, (refl, omega, refl))

pub preludes : Prelude {add} {attempt}
preludes = (refl, refl)
""".replace("[", "[ ").replace("]", " ]")


def probe(work, keep, request, entry, invoke):
    def words(seq):
        return ".long " + ", ".join(map(hex, seq))

    # Preserve the measured ADR distance. Replace the BR26 relocation
    # with an assembler call and supply our own prologue and epilogues.
    asm = work / "pthread.s"
    asm.write_text(f"""
.text
.p2align 2
.globl _launch
_launch:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    sub sp, sp, #64
    stp x19, x20, [sp, #16]
    stp x21, x28, [sp, #32]
    str x3, [sp, #48]
    mov x19, x2
    mov x21, #48
    {words(keep)}
    {words(request[:5])}
Ladr:
    {words(request[5:])}
    bl _pthread_create
    cbnz w0, Lreturn
    ldr x9, [sp]
    ldr x10, [sp, #48]
    str x9, [x10]
Lreturn:
    ldp x19, x20, [sp, #16]
    ldp x21, x28, [sp, #32]
    add sp, sp, #64
    ldp x29, x30, [sp], #16
    ret
    .space 152 - (. - Ladr)
Lcallback:
    {words(entry)}
    {words(invoke)}
    ldr x19, [sp, #8]
    add sp, sp, #64
    ldp x29, x30, [sp], #16
    ret
""")
    exe = work / "pthread"
    subprocess.run(["clang", "-arch", "arm64", "-O2", "-Wall", "-Werror",
                    HERE / "probe.c", asm, "-o", exe], check=True)
    subprocess.run([exe], timeout=20, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("obj", nargs="?", type=Path)
    parser.add_argument("--no-probe", action="store_true", help="omit the native pthread build")
    parser.add_argument("--linked", type=Path, help="also check the matching linked Quick executable")
    args = parser.parse_args()
    if args.linked and not args.obj:
        parser.error("--linked requires quick.o")
    os.nice(10)
    project = json.loads((HERE / "antt-project.json").read_text())
    project["mounts"] = {k: str((HERE / v).resolve()) for k, v in project["mounts"].items()}
    source = (HERE / "src/Lib.antt").read_text()
    if args.obj:
        slices, emitted = extract(args.obj, args.linked)
        source += emitted

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "antt-project.json").write_text(json.dumps(project))
        (root / "src").mkdir()

        def check(text, failure=None):
            (root / "src/Lib.antt").write_text(text)
            run = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", "src/Lib.antt"],
                                 cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if failure is None:
                if run.returncode or "0 rejected, 0 with holes" not in run.stdout:
                    raise RuntimeError(run.stdout)
                print(run.stdout.splitlines()[0], flush=True)
            else:
                rejected = re.findall(r"in `(bad-[a-zA-Z0-9_-]+)`", run.stdout)
                if (run.returncode != 1 or set(rejected) != set(failure)
                        or f"{len(failure)} rejected, 0 with holes" not in run.stdout):
                    raise RuntimeError(f"missing {set(failure)-set(rejected)}: {run.stdout[:1500]} {run.stdout[-800:]}")
                print(f"Rejected {len(failure)} independent mutations", flush=True)

        check(source)
        if args.obj and not args.no_probe:
            probe(root, *slices)
        mutations = [
            ("hot = reuse 0xF85F00C1", "hot = reuse observe", "reuse_order"),
            ("g.source 2 ≡ 0", "g.source 2 ≡ 4", "reuse_shape"),
            ("¬ External (reuse observe)", "¬ External hot", "acquired_impossible"),
            ("frame_mem (fp - 8) - 24", "frame_mem (fp - 8) - 16", "hot_address"),
            ("(root - 24) j (load 8 m (root - 24)) →",
             "(root - 16) j (load 8 m (root - 16)) →", "published_reuse"),
            ("Po g p spawn", "Po g spawn p", "at_entry"),
            ("Po g entry q", "Po g q entry", "at_entry"),
            ("g.version p ≤ g.version x", "g.version p < g.version x", "at_entry"),
            ("g.opcode r ≡ 0xF85F00C1", "g.opcode r ≡ observe", "ordinary_ready"),
            ("shared after p 6", "shared after p 5", "created_worker"),
            ("root - 24) ≡ 0", "root - 32) ≡ 0", "runner_histories"),
            ("answers 8, load 8 ram (root + 32)", "answers 8, load 8 ram (root + 24)",
             "layout_requests"),
            ("root - 24 ≤ b", "root - 32 ≤ b", "past_other_slots"),
            ("cond (eqb (load 8 m a) 0", "cond (eqb (load 8 m a) 1", "publish_slot"),
            ("SlotSeen ram j 6 32", "SlotSeen ram j 5 32", "installed_view"),
            ("next - 16) ≡ root", "next - 24) ≡ root", "dispatch_inputs"),
            ("table - index * 8 - 8", "table - index * 8 - 16", "slot_subs"),
            ("tail_offset last fp ≡ 32", "tail_offset last fp ≡ 16", "keep_tables"),
            ("load 8 post (f - 8) ≡ load 8 m (f - 8)",
             "load 8 post (f - 8) ≡ load 8 m (f - 16)", "final_table_size"),
            ("t ≡ fp - 320", "t ≡ fp - 304", "frame_spacing"),
            ("size + 464 ≤ fp", "size + 448 ≤ fp", "worker_limits"),
            ("load 8 ram (fp - 120) ≡ final_sp", "load 8 ram (fp - 112) ≡ final_sp", "frame_slots"),
            ("load 8 ram (fp - 56) ≡ work_sp", "load 8 ram (fp - 80) ≡ work_sp", "live_slots"),
            ("ram (fp - 96) ≡ s", "ram (fp - 88) ≡ s", "free_frame"),
            ("post.ram (w + i) ≡ call.ram (w + i)", "post.ram (w + i) ≡ call.ram (w + i + 1)",
             "finish_worker"),
            ("post.pc ≡ call.x 30", "post.pc ≡ call.x 29", "finish_worker"),
            ("load 8 out (fp - 48) ≡ lo", "load 8 out (fp - 48) ≡ hi", "tail_saved"),
            ("tail_offset out fp ≡ 32", "tail_offset out fp ≡ 24", "recover_tail"),
            ("out.ram (w + i) ≡ m (s + i)", "out.ram (w + i) ≡ m (s + i + 1)", "continue_work"),
            ("eqb rd 29", "eqb rd 28", "step_fp"),
            ("d + 48 ≤ a", "d + 47 ≤ a", "outside_load"),
            ("out (t + i) ≡ m (s + i)", "out (t + i) ≡ m (s + i + 1)", "task_bytes"),
            ("setup_steps image 9 mid", "setup_steps image 9 cpu", "join_tasks"),
            ("imm quick.payload_literal ≡ 42", "imm quick.payload_literal ≡ 41", "decode"),
            ("base quick.get_data ≡ 8", "base quick.get_data ≡ 0", "decode"),
            ("0x54000061 % 32 ≡ 1", "0x54000061 % 32 ≡ 0", "branches"),
            ("reads g quick 5 ≡ 42", "reads g quick 5 ≡ 43", "delivery"),
            ("cond (writes word arg old) 2 1", "cond (writes word arg old) 2 2", "cas_read_only"),
            ("(next_pc miss ≡ 0)", "(next_pc miss ≡ 28)", "loop"),
            ("sample (retry n regs link) link 0", "setreg (retry n regs link) 20 0", "retained"),
            ("g.slot (6 + i) < g.slot 4", "g.slot 4 < g.slot (6 + i)", "earlier"),
            ("0xAA0603F4 20 ≡ 42", "0xAA0603F4 20 ≡ 43", "completed"),
            ("mov first 0xAA0103E0", "mov first 0xAA0003E0", "producer"),
            ("restore saved work 0xF9401FF3) 0xF9401BF4",
             "restore saved work 0xF9401FF3) 0xF94017F4", "preserved"),
            ("src dest 0xF94007E8 0xF9000268", "src dest 0xF9400BE8 0xF9000268", "handoff"),
            ("mov temp 0xAA1303E1 1", "mov temp 0xAA1403E1 1", "spawned"),
            ("(target ≡ pc + 152)", "(target ≡ pc + 140)", "callback_args"),
            ("(capture 1 ≡ reader 2)", "(capture 1 ≡ reader 3)", "callback_job"),
            ("copy_slots 16 0 work final_area", "copy_slots 8 0 work final_area", "worker_arguments"),
            ("actual (12 / 4)", "actual (8 / 4)", "resolve_method"),
            ("chunk first first s d 16 32", "chunk first first s d 16 31", "long_path"),
            ("chunk m m s d 0 8) s d 8 8", "chunk m m s d 0 8) s d 8 7", "short_path"),
            ("chunk first first s d 0 32", "chunk first first s d 0 31", "task_path"),
            ("plan 48 1 16", "plan 48 1 8", "copy_sizes"),
            ("bt 340 0x540001A8 ≡ 392", "bt 340 0x540001A8 ≡ 388", "copy_control"),
            ("n ≤ (d + 2 ^ 64 - s)", "n + 1 ≤ (d + 2 ^ 64 - s)", "forward_copy"),
            ("(d + 32 ≤ s)", "(d + 33 ≤ s)", "far_apart"),
            ("n ≤ i + 32", "n ≤ i + 33", "unread"),
            ("SafeFront s d n", "(d ≤ s) ⊎ (s + n ≤ d + 1)", "step_up"),
            ("p ≤ q + w", "p ≤ q + w + 1", "last_move"),
            ("(d + (q + 8)) ≡ pair_at m s d q", "(d + (q + 7)) ≡ pair_at m s d q", "words_snapshot"),
            ("s ≤ d → pos + w ≤ n", "d ≤ s → pos + w ≤ n", "prepend_move"),
            ("(s ≤ d) × (d < s + n)", "(s < d) × (d < s + n)", "safe_back"),
            ("cond (leb 8 n) 8", "cond (leb 8 n) 4", "edge_limits"),
            ("chunk m (chunk m m s d 0 w)", "chunk (chunk m m s d 0 w) (chunk m m s d 0 w)", "edges_ok"),
            ("back_offset 0xAD3C7C1E ≡ 128", "back_offset 0xAD3C7C1E ≡ 96", "reverse_pairs"),
            ("bt 188 0x540007C3 ≡ 436", "bt 188 0x540007C3 ≡ 440", "reverse_branches"),
            ("remaining - (pos + size)", "remaining - pos", "backward_address"),
            ("r ≡ 128 * count + left", "r ≡ 127 * count + left", "bulk_up"),
            ("Rear image (pc + 60) s d n m left → Rear", "Rear image (pc + 56) s d n m left → Rear", "bulk_down"),
            ("(pc + 36) s d n cpu.ram", "(pc + 32) s d n cpu.ram", "exit_loop"),
            ("chunk cpu.ram cpu.ram s d (n - 32) 32)", "chunk cpu.ram cpu.ram s d (n - 31) 32)", "pair_reverse"),
            ("chunk cpu.ram cpu.ram s d (n - 32) 32)", "chunk cpu.ram cpu.ram s d (n - 31) 32)", "last_trace"),
            ("(out.ram ≡ pair_at (pair_at cpu.ram s d 0) s d (n - 16))",
             "(out.ram ≡ pair_at (pair_at cpu.ram s d 0) s d (n - 15))", "words_trace"),
            ("two_steps cpu.ram s d p (p + 8))", "two_steps cpu.ram s d p (p + 7))", "half_forward"),
            ("two_steps cpu.ram s d (r - 8) (r - 16))", "two_steps cpu.ram s d (r - 16) (r - 8))", "half_reverse"),
            ("0 s d r cpu.ram", "0 s d (r + 1) cpu.ram", "again_reverse"),
            ("392 (pc + 12)) s d n", "392 (pc + 8)) s d n", "close_pc"),
            ("(walk ops cpu).x 6 ≡ cpu.x 6", "(walk ops cpu).x 3 ≡ cpu.x 3", "walk_gap"),
            ("four_moves cpu.ram s d p (p + 32) (p + 64) (p + 96))", "four_moves cpu.ram s d p (p + 32) (p + 64) (p + 95))", "bulk_forward"),
            ("four_moves cpu.ram s d (n - 32) (n - 64) (n - 96) (n - 128))", "four_moves cpu.ram s d (n - 32) (n - 64) (n - 96) (n - 127))", "bulk_reverse"),
            ("(out.pc ≡ cpu.x 30)", "(out.pc ≡ cpu.x 29)", "return_edge"),
            ("(s + n) (d + n) n cpu.ram", "(s + n) d n cpu.ram", "ends_trace"),
            ("cond (forward_guard s d n) 196 436)", "cond (forward_guard s d n) 436 196)", "guard_trace"),
            ("Loaded image pc ops → cpu.pc ≡ pc", "Loaded image pc ops → cpu.pc ≡ pc + 4", "fetch_block"),
            ("Fore image (pc + 36) s d n m x left → Fore", "Fore image (pc + 40) s d n m x left → Fore", "loop_up"),
            ("Rear image (pc + 36) s d n m left → Rear", "Rear image (pc + 40) s d n m left → Rear", "loop_down"),
            ("n < 32 →", "n < 34 →", "words_up"),
            ("(Far s d n → Fore", "(Far s (d + 1) n → Fore", "close_up"),
            ("Finish image (start_cpu cpu 0 s d n) cpu.ram", "Finish image (start_cpu cpu 4 s d n) cpu.ram", "full_trace"),
            ("x = setreg cpu.x 30 (cpu.pc + 4)", "x = setreg cpu.x 30 (cpu.pc + 8)", "bl_entry"),
            ("branch_to (origin + target)", "branch_to target", "step_place"),
            ("cond (eqb word atomic) true", "cond (eqb word atomic) false", "add_pair"),
        ]
        if args.obj:
            pc = re.search(r"writer_call : Calls (\d+)", source)[1]
            mutations.extend([
                (str(0x540007C3), str(0x540007C2), "retained_program"),
                (str(0xAD3C7C1E), str(0xAD3D7C1E), "retained_program"),
                ("out.pc ≡ cpu.x 30", "out.pc ≡ cpu.x 29", "fetched_move"),
                (f"writer_call : Calls {pc}", f"writer_call : Calls {int(pc)+4}", "writer_call"),
                (str(0x54000061), str(0x54000060), "emitted"),
                (str(0xC8DFFD06), str(0xF9400106), "emitted"),
                (str(0xAA0203F4), str(0xAA0303F4), "entries"),
                (str(0x5400078B), str(0x5400078A), "entries"),
                (str(0xF90003E3), str(0xF90007E3), "entries"),
                (str(0xF9001BF4) + ", " + str(0xF90003E0),
                 str(0xF90017F4) + ", " + str(0xF90003E0), "started"),
                (str(0xF9400401), str(0xF9400001), "captured"),
                (str(0xF9400660), str(0xF9400260), "runtime"),
                (str(0x100004C2), str(0x10000462), "runtime"),
                (str(0xD2800223), str(0xD2800203), "preludes"),
            ])
            for name, old, new in [
                ("lr_loop_false", str(0x91008000), str(0x9100801e)),
                ("op_entry", str(0x54000562), str(0x54000563)),
                ("op_guard", str(0xEB0100C6), str(0xEB0000C6)),
                ("op_edge_4", str(0xB81FC003), str(0xB81FE003)),
                ("op_bulk_false", str(0xAD427C3E), str(0xAD417C3E)),
                ("op_half_true", str(0xD1004021), str(0x91004021)),
                ("op_close_long", str(0xB10080DF), str(0xB1007CDF)),
                ("op_close_short", str(0x540001A8), str(0x540001A2)),
                ("op_last", str(0xAD3F7C1E), str(0xAD3E7C1E)),
                ("op_words", str(0xF85F0026), str(0xF85F8026)),
                ("op_again_true", str(0x17FFFF6D), str(0x17FFFF6E)),
                ("op_loop_false", str(0x17FFFFF8), str(0x17FFFFF7)),
                ("copy_reverse", str(0xAD3F7C1E), str(0xAD3E7C1E)),
                ("copy_bulk", str(0xD1020042), str(0xD1010042)),
                ("copy_edges", str(0x785FE023), str(0x785FF023)),
                ("copy_loops", str(0xAD007C1E), str(0xAD00781E)),
                ("copy_last", str(0xAD7F7C3E), str(0xAD7E7C3E)),
                ("copy_words", str(0xF81F0006), str(0xF81F8006)),
                ("copy_close", str(0x17FFFF94), str(0x17FFFF93)),
                ("copy_entry", str(0x540007C3), str(0x540007C2)),
                ("copy_small", str(0xF81F8003), str(0xF81FC003)),
                ("runner_method", "9, 7, 17, 12", "9, 7, 17, 8"),
                ("dispatch_call", str(0xF85D80C6), str(0xF85E00C6)),
                ("selected", "18446744073709551610", "18446744073709551609"),
            ]:
                line, = (line for line in source.splitlines() if line.startswith(f"pub {name} :"))
                mutations.append((line, line.replace(old, new, 1), name))
            for role in ("job", "task", "work", "final"):
                site, branch = re.search(
                    rf"pub bl_{role} : \(copy_image_words.read (\d+) ≡ (\d+)\)", source).groups()
                mutations.append((f"{site} {branch})", f"{site} {int(branch)^1})", "landing_" + role))
                mutations.append((f"({site} + 4)", f"({site} + 8)", "bl_" + role))
            address = int(re.search(r"resume_worker mid (\d+) here", source).group(1))
            mutations.append((f"resume_worker mid {address} here",
                              f"resume_worker mid {address + 4} here", "job_then_task"))
            tail = int(re.search(r"resume_worker pair.1 (\d+) pair.7", source).group(1))
            for index, word, replacement in (
                    (3, 0xF85C8091, 0xF85D0091),  # previous field offset
                    (7, 0xF9400426, 0xF9400026),  # reread low word
                    (8, 0xF81D83A6, 0xF81D03A6)):  # overwrite low word
                location = tail + index * 4
                mutations.append((f"{location} {word})", f"{location} {replacement})", "actual_tail"))
            # Corrupt one real prefix instruction per check. Address disambiguates
            # identical words at distinct sites in the sparse image.
            for role, distance, word, replacement in (
                    ("job", 6, 0xF81A83A6, 0xF81A83A5),   # STUR X5 instead of X6
                    ("task", 5, 0xAB110021, 0xAB100021),  # ADDS from X16
                    ("work", 2, 0xF9401042, 0xF9401442),  # descriptor +40
                    ("final", 5, 0xF85883A0, 0xF85803A0)):  # FP-128
                site = int(re.search(
                    rf"pub bl_{role} : \(copy_image_words.read (\d+)", source).group(1))
                address = site - distance * 4
                mutations.append((f"{address} {word})", f"{address} {replacement})",
                                  "arguments_" + role))
            free = int(re.search(r"let start = advance_to cpu (\d+)", source).group(1))
            for index, word, replacement, theorem in (
                    (8, 0xF81C03A6, 0xF81B83A6, "release_setup"),
                    (13, 0xF85A03A0, 0xF85A03A1, "release_setup"),
                    (16, 0xF81983A6, 0xF81903A6, "release_resume")):
                address = free + index * 4
                mutations.append((f"{address} {word})", f"{address} {replacement})", theorem))
            branch = int(re.search(rf" {free + 56} (\d+)\)", source).group(1))
            mutations.append((f"{free + 56} {branch})", f"{free + 56} {branch ^ 1})", "release_bl"))
            for name, old, new in (
                    ("shape_task", 0xD10007E6, 0xD1000BE6),  # SUB SP,#2
                    ("shape_work", 0xF27CECC6, 0xF27BE8C6),  # changed ANDS mask
                    ("shape_job", 0x5400004A, 0x5400006A),  # bypass SP update
                    ("shape_temp", 0xF9400C63, 0xF9401063),  # wrong descriptor
                    ("shape_final", 0xF81883B0, 0xF81903B0)):  # aliased spill
                mutations.append((str(old), str(new), name))
            mutations.append(("reserve_block alloc_job fp 48", "reserve_block alloc_job fp 32",
                              "project_frame"))
            for old, new in (
                    ("capture_inputs = [ 15, 15 ]", "capture_inputs = [ 3, 15 ]"),
                    ("run_inputs = [ 3, 2, 3 ]", "run_inputs = [ 3, 3, 3 ]"),
                    ("13, 16, 15, 0, 1", "13, 16, 11, 0, 1"),  # no non-null niche
                    ("15, 19, 6, 19, 7", "15, 19, 6, 19, 3"),  # lost Claim bool
                    ("15, 19, 2, 19, 6", "15, 19, 2, 19, 3")):  # lost Job Child
                mutations.append((old, new, "layout_values"))
            for name in ("runner_job_type", "nested_task_type", "claim_option"):
                line, = (line for line in source.splitlines() if line.startswith(f"pub {name} :"))
                disp = re.search(r"Leads \d+ (\d+) ", line).group(1)
                mutations.append((f" {disp} ", f" {int(disp) + 2} ", name))
            program, = (line for line in source.splitlines() if line.startswith("runner_program = ["))
            words = [int(w) for w in re.findall(r"\d+", program)]
            for index, replacement in ((8, 49), (17, 13), (57, 13), (60, 6)):
                changed = words.copy()
                changed[index] = replacement
                mutations.append((program, f"runner_program = [ {', '.join(map(str, changed))} ]",
                                  "run_ready"))
            for name in ("direct", "retried"):
                line, = (line for line in source.splitlines() if line.startswith(f"pub {name} :"))
                mutations.append((line, line.replace(str(0xF9401BF4), str(0xF94017F4)), name))
        if args.linked:
            for name in ("loaded_runner", "loaded_cache_0", "loaded_builtin"):
                lo = re.search(rf"pub {name} : LinkedPair \d+ \d+ (\d+)", source).group(1)
                mutations.append((f" {lo} ", f" {int(lo)^1024} ", name))
            for name, old, new in (
                    ("reuse_code", 0xF85E8063, 0xF85F0063),
                    ("reuse_code", 0xC8F0FE20, 0xC8F07E20),
                    ("runtime_barrier", 0xD5033BBF, 0xD503201F),
                    ("linked_bootstrap", 0x100004C2, 0x100004A2),
                    ("linked_ready", 0xC8DFFE21, 0xF85F00C1),
                    ("linked_fresh_job", 0xC8DFFE21, 0xF85F00C1),
                    ("linked_fresh_job", 0xC8DFFE21, 0xC85F7E21),
                    ("linked_guard", 0xC8DFFE21, 0xF85F00C1),
                    ("linked_guard", 0xD10040D1, 0xD10060D1),
                    ("linked_job_stores", 0xF9001670, 0xF9001270),
                    ("loaded_entry", 0xF81F03A0, 0xF81F03A1),
                    ("nonplain_target", 0xC8F0FE20, 0xC8F0FC20),
                    ("nonplain_target", 0xD50339BF, 0xD503201F),
                    ("linked_fill", 0xC8F0FE20, 0xC8F07E20),
                    ("term_advance", 0xB1001021, 0xB1000C21),
                    ("layout_items", 0x79400021, 0x79400421),
                    ("ready_operand", 0xD2800031, 0xD2800051),
                    ("field_base", 0xB1001421, 0xB1001021),
                    ("size_source", 0xD2800001, 0xD2800021)):
                mutations.append((str(old), str(new), name))
            mutations.append(("actual : List ℕ = [ 0, 1, 8, 8 ]",
                              "actual : List ℕ = [ 1, 1, 8, 8 ]", "builtin_sizes"))
        # Isolate each mutation in its own declaration and clone only
        # the definitions between the edit and the affected theorem.
        # The unmutated clones must first pass with the identical names.
        dependencies = {
            "reuse_order": ["hot"],
            "reuse_shape": ["ReuseShape"],
            "hot_address": ["hot_job"],
            "at_entry": ["Transferred"],
            "run_ready": ["runner_program"],
            "runner_histories": ["InitialRunner"],
            "publish_slot": ["fill_once"],
            "installed_view": ["ColdSlots"],
            "final_table_size": ["FinalTableStable"],
            "layout_values": ["capture_inputs", "run_inputs", "type_arc", "type_claim", "type_job",
                              "measured_layout"],
            "frame_spacing": ["Spacing"],
            "worker_limits": ["FrameInput"],
            "frame_slots": ["FrameSlots"],
            "project_frame": ["actual_frame"],
            **{"shape_" + r: ["alloc_" + r] for r in ("task", "work", "job", "temp", "final")},
            "finish_worker": ["FreeReturns"],
            "release_bl": ["copy_image_words"],
            "release_setup": ["copy_image_words"],
            "release_resume": ["copy_image_words"],
            "actual_tail": ["copy_image_words"],
            "continue_work": ["WorkResult"],
            "step_fp": ["safe_dest", "keeps_lr"],
            "outside_load": ["OutsideJob"],
            "join_tasks": ["JobTask"],
            "bl_entry": ["bl_step"], "step_place": ["shifted"],
            "retained_program": ["copy_image_words"],
            "far_apart": ["Far"], "edge_limits": ["edge_width"], "edges_ok": ["edges"],
            "long_path": ["job_copy"], "task_path": ["task_copy"], "short_path": ["small_copy"],
            "cas_read_only": ["rmw"], "retained": ["retry"],
            "preserved": ["resume"], "handoff": ["job", "packed"],
            "worker_arguments": ["copied"], "resolve_method": ["select_method"],
            "add_pair": ["writes", "rmw"],
        }
        for role in ("job", "task", "work", "final"):
            dependencies["landing_" + role] = ["copy_image_words"]
            dependencies["arguments_" + role] = ["copy_image_words"]
        controls, negatives, labels = [], [], []
        for i, (old, new, failure) in enumerate(mutations):
            names = dependencies.get(failure, []) + [failure]
            blocks = []
            for name in names:
                block, = (b for b in source.split("\n\n") if f"pub {name} :" in b)
                blocks.append(block)
            original = "\n\n".join(blocks)
            if old == new or original.count(old) != 1:
                raise RuntimeError(old)
            pattern = r"\b(" + "|".join(names) + r")\b"
            prefix = f"bad-{i}-"
            controls.append(re.sub(pattern, prefix + r"\1", original))
            negatives.append(re.sub(pattern, prefix + r"\1", original.replace(old, new)))
            labels.append(prefix + failure)
        check(source + "\n\n" + "\n\n".join(controls))
        check(source + "\n\n" + "\n\n".join(negatives), labels)


if __name__ == "__main__":
    main()
