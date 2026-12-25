# SPDX-License-Identifier: Apache-2.0
"""Bind the fixture's Quick recipe links, relocation pairs and worker slices."""
import struct

from copy_trace import check_copy


def dispatch(raw, start, thunk, body, linked=None):
    def get(fmt, offset):
        return struct.unpack_from("<" + fmt, raw, offset)

    # Names alone cannot select between several monomorphizations.
    pos = 32
    for _ in range(get("I", 16)[0]):
        cmd, size = get("II", pos)
        if cmd == 25:  # LC_SEGMENT_64 in this MH_OBJECT
            sections = [get("16s16sQQ8I", pos + 72 + i * 80)
                        for i in range(get("I", pos + 64)[0])]
        elif cmd == 2:  # LC_SYMTAB
            symbols, count, strings, length = get("4I", pos + 8)
        pos += size

    def info(index):
        if index >= count:
            raise ValueError("bad relocation symbol")
        name, kind, section, _, addr = get("IBBHQ", symbols + index * 16)
        if name >= length or kind & 0x0e != 0x0e:
            raise ValueError("expected defined symbol")
        return raw[strings + name:strings + length].split(b"\0", 1)[0].decode(), section, addr

    def rels(section):
        _, _, _, _, _, _, offset, n, *_ = sections[section - 1]
        result = {}
        for i in range(n):
            pc, flags = get("II", offset + 8 * i)
            result.setdefault(pc, []).append((flags >> 24, flags & 0xffffff))
        return result

    text, data = rels(1), rels(3)
    text_offset = sections[0][4]
    if (sections[0][2] or sections[0][0].rstrip(b"\0") != b"__text"
            or sections[2][0].rstrip(b"\0") != b"__data"):
        raise ValueError("review section layout")

    def target(table, pc, kinds, name, section, which=0):
        refs = table.get(pc, [])
        if [kind for kind, _ in refs] != kinds:
            raise ValueError(f"unexpected relocation at {pc:#x}")
        index = refs[which][1]
        label, sec, addr = info(index)
        if label != name or sec != section:
            raise ValueError(f"expected {name} in section {section}")
        return addr

    def page_pair(pc, name, section, reg):
        high = target(text, pc, [0x3d], name, section)
        low = target(text, pc + 4, [0x4c], name, section)
        if high != low or get("II", text_offset + pc) != (0x90000000 + reg, 0x91000000 + 33 * reg):
            raise ValueError("bad PAGE21/PAGEOFF12 base")
        return high

    def label(addr, name):
        if (name, 1, addr) not in defined:
            raise ValueError(f"missing {name} at {addr:#x}")

    defined = {info(i) for i in range(count) if get("B", symbols + 16*i + 4)[0] & 14 == 14}
    output = []

    def emit(name, statement, proof="refl"):
        output.append(f"\npub {name} : {statement}\n{name} = {proof}\n")

    def exact(name, words, expected):
        actual = ", ".join(map(str, words))
        emit(name, f"let actual : List ℕ = [ {actual} ] in actual ≡ [ {expected} ]")

    def units(name, pc, expected):
        slots = expected.split()
        exact(name, get(f"{len(slots)}H", text_offset + pc), ", ".join(slots))

    def link(name, pc, symbol):
        disp, = get("Q", text_offset + pc)
        dest = (pc + disp) % (1 << 64)
        label(dest, symbol)
        emit(name, f"Leads {pc} {disp} {dest}")
        return dest

    if linked:
        reader, = (a for label, sec, a in defined if label == "_table_6" and sec == 1)
        if page_pair(reader+0x174, "_table_built_in", 2, 3) != sections[1][2]:
            raise ValueError("unexpected builtin table base")
    starter = start
    shortcut = "std::thread::try_start.shortcut"
    table = page_pair(start + 0x48, shortcut, 5, 1)
    for offset in (0x128, 0x178):
        if page_pair(start + offset, shortcut, 5, 3) != table:
            raise ValueError("different shortcut on spawn path")
    recipe = page_pair(start + 0x70, "std::thread::try_start", 1, 0)
    _, cold = body("std::thread::try_start", 0x50, 8, at=start)
    exact("cold_check", cold, "0xCA0600C6, 0xEA0600DF, 0xD3407CC6, 0xC8DFFC26, 0xAA0603E3, 0xEA03007F, 0x540000A1, 0xD503201F")
    pc, call = body("std::thread::try_start", 0x78, 1, at=start)
    init, = (a for label, sec, a in defined if label == "_table_0" and sec == 1)
    emit("cold_init", f"Calls {pc} {call[0]} {init}", "(refl, omega, refl)")
    units("starter_header", recipe, "1 0 1 0 0 0 0 8 65 2")
    units("starter_second", recipe+28, "15 15 49 6")
    units("witness_register", recipe+44, "3 33 10")
    witness = link("witness_link", recipe+50, "atomic::main::closure-3::FnOnce")
    units("worker_apply", recipe+58, "113 14")
    run = link("run_link", recipe+62, "std::thread::run")
    units("worker_sources", recipe+70, "3 2 3 10 6 0 14")
    units("runner_header", run, "0 5 7")
    worker = link("worker_pc", run+6, "std::thread::run.thunk")
    if page_pair(worker+64, "std::thread::run", 1, 0) != run:
        raise ValueError("different run table at callback")
    units("runner_first", run+14, "8 65 2")
    units("runner_second", run+28, "4 8 81 9")
    units("runner_third", run+44, "0 4 8 49 13")
    units("runner_method", run+62, "9 7 17 12 0")
    units("witness_header", witness, "4 0 3 3 1 0 10 20 22 24")
    units("method_apply", witness+48, "0 33 0")
    closure = "atomic::main::closure-3::FnOnce::call_once"
    plain = link("method_link", witness+54, closure)
    units("plain_header", plain, "1 0 1")
    sub = target(text, plain+6, [0x1e, 0x0e], closure, 1)
    storage = target(text, plain+6, [0x1e, 0x0e], closure, 3, 1)
    index = storage - sections[2][2]
    ptr = target(data, index, [0x0e], closure + ".thunk", 1)
    addend, = get("Q", text_offset+plain+6)
    if get("Q", sections[2][4]+index) != (0,):
        raise ValueError("nonzero thunk addend")
    emit("selected", f"Plain {plain} {sub} {addend} {storage} {ptr} {thunk}",
         "(refl, refl, refl, refl)")

    for base, size in ((recipe, 84), (run, 70), (witness, 62), (plain, 6)):
        if any(base <= a < base + size for a in text):
            raise ValueError("unexpected relocation in recipe")
    emit("resolved_thunk", f"""(methods : Regions) (scratch arguments slots code : Regs) →
        methods {witness} 0 ≡ {storage} + 8 → code {storage} ≡ {ptr} →
        code (select_method {witness} methods scratch arguments slots - 8) ≡ {thunk}""",
         f"resolve_method {witness} {storage} {ptr}")

    # Follow the type graph of the selected worker, not homonymous
    # monomorphizations. These fields use local 64-bit signed displacements.
    capture = link("capture_type", recipe + 20, "atomic::main::closure-3")
    task = link("runner_task_type", run + 20, "std::thread::Task")
    job = link("runner_job_type", run + 36, "std::thread::Job")
    if link("nested_task_type", job + 42, "std::thread::Task") != task:
        raise ValueError("different nested Task type")
    child = link("nested_child_type", job + 58, "std::thread::Child")
    claim = link("nested_claim_type", task + 42, "std::thread::orphans::Claim")
    link("claim_joiner", claim + 42, "std::thread::Joiner")
    link("claim_once", claim + 56, "core::sync::set_once::SetOnce")
    arc = link("claim_arc", claim + 70, "std::sync::arc::Arc")
    option = link("claim_option", claim + 84, "core::option::Option")
    units("capture_row_end", capture + 38, "0")
    units("child_row_end", child + 38, "0")
    units("job_task_row", job + 38, "65 2")
    units("job_child_row", job + 50, "4 8 49 6")
    units("job_row_end", job + 66, "0 0")
    units("task_claim_row", task + 38, "49 2")
    units("task_row_end", task + 50, "4 0")
    units("claim_joiner_row", claim + 38, "49 2")
    units("claim_once_row", claim + 50, "0 49 6")
    units("claim_arc_row", claim + 64, "2 49 2")
    units("claim_option_row", claim + 78, "6 49 6")
    units("claim_row_end", claim + 92, "2 0")
    units("option_variants", option, "3 1 8 19 2 1 0 0 0 0 14 16 19 0 0 0 0 1 0 0")
    for addr, length in ((capture, 40), (job, 70), (child, 40), (task, 54),
                         (claim, 96), (arc, 34), (option, 40)):
        if any(addr <= a < addr + length for a in text):
            raise ValueError("unexpected relocation inside worker type recipe")

    def type_units(name, addr, count):
        raw = get(f"{count}H", text_offset + addr)
        output.append(f"\nabbrev pub {name} : List ℕ\n{name} = [ {', '.join(map(str, raw))} ]\n")

    for name, address, nargs, a, b in (
            ("closure", capture, 2, 0, 4), ("claim", claim, 1, 6, 7),
            ("child", child, 1, 11, 11), ("task", task, 2, 0, 2),
            ("job", job, 3, 2, 6)):
        type_units("type_" + name, address, 19)
        emit("fields_" + name, f"type_pair type_{name} {nargs} {a} {b}")
    type_units("type_arc", arc, 17)
    emit("field_arc", "type_arc ≡ [ 3, 1, 6, 16, 1, 1, 0, 0, 0, 0, 13, 16, 15, 0, 1, 0, 0 ]")
    type_units("capture_inputs", recipe + 28, 2)
    type_units("run_inputs", recipe + 70, 3)
    type_units("run_prefix", run, 16)
    type_units("runner_program", run, 61)
    if any(run <= a < run + 122 for a in text):
        raise ValueError("unexpected relocation in worker program")
    emit("run_ready", "ReachedReady runner_program", "λ root answers locals m. (refl, refl, refl, refl, refl)")
    output.append("""
abbrev pub measured_layout : List ℕ
measured_layout = recipe_sizes capture_inputs run_inputs type_closure type_arc type_claim
    type_child type_task type_job run_prefix
""")
    emit("layout_values", "measured_layout ≡ [ 48, 32, 16, 0, 0, 32, 0, 16 ]")

    copy_sites = []

    def slice_words(name, offset, pattern):
        words = pattern.split()
        pc, actual = body("std::thread::run.thunk", offset, len(words), at=worker)
        expected = []
        for i, word in enumerate(words):
            if word.startswith("@"):
                symbol = word[1:]
                dest, = (a for label, sec, a in defined if label == symbol and sec == 1)
                emit(f"{name}_call_{i}", f"Calls {pc+4*i} {actual[i]} {dest}", "(refl, omega, refl)")
                if symbol == "rattle_copy":
                    _, successor = body("std::thread::run.thunk", offset + 4 * (i+1), 1, at=worker)
                    copy_sites.append((pc + 4*i, actual[i], successor[0]))
                expected.append(str(actual[i]))
            else:
                expected.append("0x" + word)
        exact(name, actual, ", ".join(expected))

    # SUB X17, X6, #16 and LDAR X1, [X17] read the ready slot.
    slice_words("worker_input", 0x1c, "AA0003E6 F81E83A6 AA0703E6 D10040D1 C8DFFE21 F100003F 540000C1 D503201F AA0603E1")
    slice_words("worker_table", 0x48, "@_table_0 F81F83A6 F85F83A3 F85F0063")
    slice_words("job_task", 0x140, """F85E83A6 F81A83A6 F85A83A1 F85B03A0 F85F83A2 F85E8042 F85F8042 @rattle_copy
                F85B03A1 F85F83A4 F85E8084 F85D0091 AB110021 F85E03A0 F85F83A2 F85F0042 F85F8042 @rattle_copy""")
    slice_words("work_copy", 0x1ac, "F85E03A1 F85F83A4 F85F0084 F85D0091 AB110021 F85C83A0 F85F83A2 F9401042 F85F8042 @rattle_copy")
    slice_words("dispatch_call", 0x1f8, """F85E83A6 F81A03A6 F85F83A7 F85E00E7 F85A03A0 @alloc::alloc::deallocate_one.thunk
                F85D83A6 F81983A6 F85883A0 F85C83A1 F85F83A2 F9401042 F85F8042 @rattle_copy
                F85F83A6 F85D80C6 AA0603E7 F85883A0 F85F83A8 F9401108 F85F0108 F2670108 54000120 D503201F
                F85F83A8 F9401108 F85F8108 F100211F 54000068 D503201F F9400000 D10423A1 F85903A8 F85F80E6 D63F00C0""")
    # All instruction words through the final branch to the entry.
    checked = set()
    def copy_block(name, offset, pattern):
        expected = pattern.split()
        _, actual = body("rattle_copy", offset, len(expected))
        checked.update(range(offset, offset + 4 * len(expected), 4))
        exact(name, actual, ", ".join("0x" + word for word in expected))

    copy_block("copy_small", 0, """F100445F 54000562 D503201F F100205F 54000123 D503201F
               F9400026 AB020021 F85F8023 F9000006 AB020000 F81F8003 D65F03C0""")
    copy_block("copy_entry", 176, """AA0003E6 EB0100C6 EB0200DF 540007C3 D503201F F100805F 54000443 D503201F
               F102005F 540001C3 D503201F""")
    copy_block("copy_edges", 52, """F100105F 54000123 D503201F B9400026 AB020021 B85FC023 B9000006 AB020000 B81FC003 D65F03C0
               F100085F 54000123 D503201F 79400026 AB020021 785FE023 79000006 AB020000 781FE003 D65F03C0
               F100045F 54000123 D503201F 39400026 AB020021 385FF023 39000006 AB020000 381FF003 D65F03C0 D65F03C0""")
    copy_block("copy_bulk", 220, """AD407C3E AD007C1E AD417C3E AD017C1E AD427C3E AD027C1E AD437C3E AD037C1E
               91020000 91020021 D1020042 17FFFFF2""")
    copy_block("copy_loops", 268, """F100805F 54000103 D503201F AD407C3E AD007C1E 91008000 91008021 D1008042
               17FFFFF8""")
    copy_block("copy_last", 304, """B10080DF 540002A8 D503201F AB020021 AB020000 AD7F7C3E AD3F7C1E D65F03C0""")
    copy_block("copy_words", 336, """B10080DF 540001A8 D503201F F9400026 F9400423 F9000006 F9000403 AB020021
               AB020000 F85F0026 F85F8023 F81F0006 F81F8003 D65F03C0""")
    copy_block("copy_close", 392, """F100405F 54000123 D503201F F9400026 F9000006 F9400426 F9000406 91004000
               91004021 D1004042 17FFFF94""")
    copy_block("copy_reverse", 436, """AB020021 AB020000 F102005F 540001C3 D503201F AD7F7C3E AD3F7C1E AD7E7C3E
               AD3E7C1E AD7D7C3E AD3D7C1E AD7C7C3E AD3C7C1E D1020000 D1020021 D1020042
               17FFFFF2 F100805F 54000103 D503201F AD7F7C3E AD3F7C1E D1008000 D1008021
               D1008042 17FFFFF8 F100405F 54000123 D503201F F85F8026 F81F8006 F85F0026
               F81F0006 D1004000 D1004021 D1004042 EB020000 EB020021 17FFFF6D""")
    if checked != set(range(0, 592, 4)):
        raise ValueError("missing copy instructions")
    helper, words = body("rattle_copy", 0, 148)
    # Independently decode the same words in AnTT. The grammar of these
    # blocks carries widths, pointer updates, register routing and targets.
    at = 0
    decoded_blocks = {}

    def decoded(name, count, expected):
        nonlocal at
        encoded = ", ".join(map(str, words[at//4:at//4+count]))
        decoded_blocks[name] = f"read_block {at} [ {encoded} ]"
        emit("op_" + name, f"{decoded_blocks[name]} ≡ {expected}")
        ops = decoded_blocks[name]
        emit("lr_" + name, f"(cpu : CopyCPU) → (walk ({ops}) cpu).x 30 ≡ cpu.x 30",
             f"λ cpu. walk_lr ({ops}) cpu refl")
        at += 4 * count

    decoded("entry", 3, "[ compare_imm 2 17, branch_if 2 176, nop_copy ]")
    for width in (8, 4, 2, 1):
        decoded(f"edge_{width}", 10, f"edge_block {at} {width}")
    decoded("zero", 1, "[ ret_copy ]")
    decoded("guard", 5, "GuardOps")
    decoded("test", 3, "TestOps")
    decoded("bulk_false", 15, f"bulk_block false {at}")
    decoded("loop_false", 9, f"loop_block false {at} 32")
    decoded("close_long", 3, "CloseOps")
    decoded("last", 5, "LastOps")
    decoded("close_short", 3, "CloseOps")
    decoded("words", 11, "WordsOps")
    decoded("half_false", 10, f"HalfOps false {at}")
    decoded("again_false", 1, "[ branch_to 0 ]")
    decoded("ends", 2, "EndOps")
    decoded("bulk_true", 15, f"bulk_block true {at}")
    decoded("loop_true", 9, f"loop_block true {at} 32")
    decoded("half_true", 10, f"HalfOps true {at}")
    decoded("again_true", 3, "BackOps")

    emit("machine_entry", f"""(cpu : CopyCPU) (s d n : ℕ) →
        Round (walk ({decoded_blocks["entry"]}) (start_cpu cpu 0 s d n))
            (cond (leb 17 n) 176 12) s d n cpu.ram""", "entry_pc")
    emit("machine_guard", f"""(cpu : CopyCPU) (s d n : ℕ) →
        let out = walk ({decoded_blocks["guard"]}) (start_cpu cpu 176 s d n) in
        (out.pc ≡ cond (forward_guard s d n) 196 436)
        × (out.x 0 ≡ d) × (out.x 1 ≡ s) × (out.x 2 ≡ n) × (out.ram ≡ cpu.ram)
        × (out.x 6 ≡ gap s d)""",
         "guard_trace")
    emit("machine_ends", f"""(cpu : CopyCPU) (s d n : ℕ) →
        s + n < 2 ^ 64 → d + n < 2 ^ 64 →
        Round (walk ({decoded_blocks["ends"]}) (start_cpu cpu 436 s d n))
            444 (s + n) (d + n) n cpu.ram""", "ends_trace")
    for pc, width in zip((12, 52, 92, 132), (8, 4, 2, 1)):
        ops = decoded_blocks[f"edge_{width}"]
        emit(f"skip_{width}", f"""(cpu : CopyCPU) (s d n : ℕ) → n < {width} →
            Round (walk ({ops}) (start_cpu cpu {pc} s d n)) {pc+40} s d n cpu.ram""",
             f"λ cpu s d n. skip_edge cpu {pc} s d {width} n")
        emit(f"finish_{width}", f"""(cpu : CopyCPU) (s d n : ℕ) → {width} ≤ n →
            s + n < 2 ^ 64 → d + n < 2 ^ 64 →
            let out = walk ({ops}) (start_cpu cpu {pc} s d n) in
            (out.pc ≡ cpu.x 30) × (out.ram ≡ edges cpu.ram s d n {width})""",
             f"λ cpu s d n fits. return_edge cpu {pc} s d {width} n fits omega")
    emit("machine_test", f"""(cpu : CopyCPU) (s d n : ℕ) →
        Round (walk ({decoded_blocks["test"]}) (start_cpu cpu 196 s d n))
            (cond (leb 32 n) 208 336) s d n cpu.ram""", "λ cpu. bypass_pc cpu 196")
    for name, pc in (("long", 304), ("short", 336)):
        emit("machine_close_" + name, f"""(cpu : CopyCPU) (s d n : ℕ) →
        Round (walk ({decoded_blocks["close_" + name]}) (start_cpu cpu {pc} s d n))
            (cond (close_guard (cpu.x 6)) 392 {pc+12}) s d n cpu.ram""", f"λ cpu. close_pc cpu {pc}")
    emit("return_zero", f"""(cpu : CopyCPU) →
            ((walk ({decoded_blocks["zero"]}) cpu).pc ≡ cpu.x 30)
            × ((walk ({decoded_blocks["zero"]}) cpu).ram ≡ cpu.ram)""", "λ cpu. (refl, refl)")

    if at != 4 * len(words):
        raise ValueError("incomplete decoder coverage")
    # A single image backs every fetch. Loaded checks the implicit PC
    # after every word, including each block boundary and the two ways back.
    raw_words = ", ".join(map(str, words))
    if len(copy_sites) != 4 or len({pc for pc, _, _ in copy_sites}) != 4:
        raise ValueError("review worker copy sites")
    calls = "(λ pc. 0)"
    tail_pc = copy_sites[1][0] + 4
    _, transfer = body("std::thread::run.thunk", tail_pc - worker, 9, at=worker)
    for i, word in enumerate(transfer):
        calls = f"(setreg {calls} {tail_pc + 4*i} {word})"
    free_pc = copy_sites[2][0] + 4
    _, release = body("std::thread::run.thunk", free_pc - worker, 17, at=worker)
    deallocator, = (a for label, sec, a in defined
                    if label == "alloc::alloc::deallocate_one.thunk" and sec == 1)
    for i, word in enumerate(release):
        calls = f"(setreg {calls} {free_pc + 4*i} {word})"
    prefixes = (7, 9, 9, 5)
    for (pc, bl, successor), length in zip(copy_sites, prefixes):
        start = pc - length * 4
        _, prefix = body("std::thread::run.thunk", start - worker, length, at=worker)
        for i, word in enumerate(prefix):
            calls = f"(setreg {calls} {start + 4*i} {word})"
        calls = f"(setreg (setreg {calls} {pc} {bl}) {pc+4} {successor})"
    output.append(f"\nabbrev pub copy_image_words : Image\ncopy_image_words = code_image {helper} [ {raw_words} ] {calls}\n")

    def product(*fields):
        return "(" + ", ".join(fields) + ")"

    def loaded(count):
        return "(refl, (refl, refl, refl, refl), " * count + "refl" + ")" * count

    def checked(count):
        return product(loaded(count), "refl")

    short = product(*([checked(10)] * 4), loaded(1))
    forward = product(checked(3), checked(15), checked(9), checked(3), loaded(5),
                      checked(3), loaded(11), checked(10), checked(1))
    backward = product(checked(2), checked(15), checked(9), checked(10), checked(3))
    emit("retained_program", "CopyImage copy_image_words",
         product(checked(3), short, checked(5), forward, backward))
    emit("fetched_move", """(cpu : CopyCPU) (s d n : ℕ) →
        s + n < 2 ^ 64 → d + n < 2 ^ 64 →
        (out : CopyCPU) × PathCPU copy_image_words (start_cpu cpu 0 s d n) out
        × (out.pc ≡ cpu.x 30) × Moved cpu.ram out.ram s d n""",
         "λ cpu s d n src dst. full_trace copy_image_words s d n retained_program src dst cpu")
    for (pc, bl, successor), size, role in zip(
            copy_sites, (48, 32, 16, 16), ("job", "task", "work", "final")):
        emit("landing_" + role,
             f"Calls {pc} (copy_image_words.read {pc}) copy_image_words.origin",
             "(refl, omega, refl)")
        emit("bl_" + role, f"""(copy_image_words.read {pc} ≡ {bl})
        × (copy_image_words.read ({pc} + 4) ≡ {successor})
        × CallCopy copy_image_words {pc} {size}""",
             f"""(refl, refl, call_copy copy_image_words {pc} {size} fetched_move
        landing_{role} omega omega omega)""")
    # Independently specify the FP-relative locations and layout paths.
    for (pc, _, _), length, (role, size, src, dst, desc, field) in zip(copy_sites, prefixes, (
            ("job", 48, 24, 80, "- 24", None),
            ("task", 32, 80, 32, "- 16", 24),
            ("work", 16, 32, 56, "+ 32", 16),
            ("final", 16, 56, 120, "+ 32", None))):
        start = pc - 4 * length
        base = f"""let fp = cpu.x 29 in
        let s = load 8 cpu.ram (fp - {src}) in
        let d = load 8 cpu.ram (fp - {dst}) in
        let m = {"store 8 cpu.ram (fp - 88) s" if role == "job" else "cpu.ram"} in
        let root = load 8 m (fp - 8) in"""
        premises = f"""(cpu : CopyCPU) → {base}
        120 ≤ fp → s + {size} < 2 ^ 64 → d + {size} < 2 ^ 64 →
        load 8 m (load 8 m (root {desc}) - 8) ≡ {size} → """
        args = "cpu frame_ok src_ok dst_ok size_ok"
        proof = "refl, refl"
        if role == "job":
            spill = "(job_spill cpu.ram fp s frame_ok src_ok)"
            proof = f"{spill}.0, {spill}.1"
        if field:
            offset = f"load 8 m (load 8 m (root - {field}) - 48)"
            premises += f"{offset} ≡ 0 → "
            args += " offset_ok"
            proof = f"refl, zero_offset s ({offset}) offset_ok (omega (src_ok))"
        entry = f"copy_image_words {length} (advance_to cpu {start})"
        emit("arguments_" + role, premises +
             f"Round (setup_steps {entry}) {pc} s d {size} m",
             f"λ {args}. {base} (refl, {proof}, size_ok, refl)")
        invocation = f"copy_image_words (advance_to cpu {start}) {length} {pc} s d {size} m"
        emit("invoke_" + role, premises + f"WorkerMove {invocation}",
             f"""λ {args}. {base}
        worker_invoke {invocation} refl bl_{role}.2
            (arguments_{role} {args}) src_ok dst_ok""")
    job_pc, task_pc = copy_sites[0][0], copy_sites[1][0]
    state = """let fp = cpu.x 29 in
        let s = load 8 cpu.ram (fp - 24) in
        let d = load 8 cpu.ram (fp - 80) in
        let t = load 8 cpu.ram (fp - 32) in
        let m = store 8 cpu.ram (fp - 88) s in
        let root = load 8 m (fp - 8) in"""
    joint = f"copy_image_words (advance_to cpu {job_pc - 28}) {job_pc} {task_pc} s d t m"
    emit("job_then_task", f"""(cpu : CopyCPU) → {state}
        120 ≤ fp → s + 48 < 2 ^ 64 → d + 48 < 2 ^ 64 → t + 32 < 2 ^ 64 →
        load 8 m (load 8 m (root - 24) - 8) ≡ 48 →
        load 8 m (load 8 m (root - 16) - 8) ≡ 32 →
        load 8 m (load 8 m (root - 24) - 48) ≡ 0 →
        TaskSafe m fp d → JobTask {joint}""",
         f"""λ cpu frame_ok src_ok job_ok task_ok size_job size_task offset_ok safe. {state}
        let layout : TaskLayout m fp d t =
            ((job_spill cpu.ram fp s frame_ok src_ok).0,
             load_after 8 8 cpu.ram (fp - 88) s (fp - 32) omega, size_task, offset_ok) in
        let first = invoke_job cpu frame_ok src_ok job_ok size_job in
        join_tasks {joint} safe layout first λ mid here same ready.
            let second = invoke_task mid (rw same frame_ok) (rw ready.0 (omega (job_ok)))
                (rw ready.1 task_ok) ready.2 ready.3 in
            rw (sym (resume_worker mid {task_pc - 36} here), sym ready.0, sym ready.1) second""")
    work_pc = copy_sites[2][0]
    emit("actual_tail", f"""(cpu : CopyCPU) →
        let entry = setup_steps copy_image_words 9 (advance_to cpu {tail_pc}) in
        (entry.pc ≡ {work_pc - 36}) × (entry.x 29 ≡ cpu.x 29)
        × (entry.ram ≡ tail_effect cpu.ram (cpu.x 29))""", "λ cpu. (refl, refl, refl)")
    after = f"""let fp = cpu.x 29 in
        let entry = setup_steps copy_image_words 9 pair.1 in
        let saved = tail_store pair.1.ram fp (load 8 m (s + 32)) (load 8 m (s + 40)) in"""
    emit("task_to_work", f"""(cpu : CopyCPU) (s d t w : ℕ) (m : Bytes)
        (pair : JobTask copy_image_words cpu {job_pc} {task_pc} s d t m) → {after}
        120 ≤ fp → d + 48 ≤ fp - 120 → t + 32 ≤ fp - 120 → (t + 32 ≤ d) ⊎ (d + 48 ≤ t) →
        d + 48 < 2 ^ 64 → t + 16 < 2 ^ 64 → w + 16 < 2 ^ 64 →
        load 8 m (s + 32) < 2 ^ 64 → load 8 m (s + 40) < 2 ^ 64 →
        load 8 m (fp - 80) ≡ d → load 8 m (fp - 32) ≡ t → load 8 m (fp - 56) ≡ w →
        tail_offset pair.1.ram fp ≡ 32 → WorkLayout saved fp →
        WorkResult copy_image_words pair.1 {work_pc} fp s t w m""",
         f"""λ cpu s d t w m pair valid dl tl apart fits tsafe wsafe l h ds ts ws offset layout.
        {after}
        let step = actual_tail pair.1 in
        let edge = resume_worker pair.1 {tail_pc} pair.7 in
        let same : entry.x 29 ≡ fp = rw (sym edge) (step.1 ∙ pair.9) in
        let here : entry.pc ≡ {work_pc - 36} = rw (sym edge) step.0 in
        let bytes : entry.ram ≡ tail_effect pair.1.ram fp =
            rw (sym edge, sym pair.9) step.2 in
        continue_work copy_image_words cpu {job_pc} {task_pc} {work_pc} s d t w m pair
            valid dl tl apart fits l h ds ts ws offset layout bytes same λ a b info.
            let result = invoke_work entry (rw same valid)
                (rw (same, a) tsafe) (rw (same, b) wsafe)
                (rw same info.0) (rw same info.1) in
            rw (sym (resume_worker entry {work_pc - 36} here), sym a, sym b, sym same) result""")
    free_site, link_pc = free_pc + 56, free_pc + 60
    final_pc = copy_sites[3][0]
    emit("release_bl", f"Calls {free_site} (copy_image_words.read {free_site}) {deallocator}",
         "(refl, omega, refl)")
    emit("release_setup", f"""(cpu : CopyCPU) →
        let start = advance_to cpu {free_pc} in
        (setup_steps copy_image_words 14 start).pc ≡ {free_site}
        × AtFree start (free_input copy_image_words start) {deallocator} {link_pc}""",
         "λ cpu. (refl, (refl, refl, refl, refl, refl, refl))")
    emit("release_pointer", f"""(cpu : CopyCPU) (fp s t w : ℕ) (m : Bytes)
        (work : WorkResult copy_image_words cpu {work_pc} fp s t w m) →
        let call = free_input copy_image_words work.0 in
        120 ≤ fp → w + 16 ≤ fp - 80 → s < 2 ^ 64 → load 8 m (fp - 24) ≡ s →
        (call.pc ≡ {deallocator}) × (call.x 30 ≡ {link_pc}) × (call.x 0 ≡ s)""",
         f"""λ cpu fp s t w m work valid low fit ptr.
        let call = free_input copy_image_words work.0 in
        let reached : AtFree work.0 call {deallocator} {link_pc} =
            rw (sym (resume_worker work.0 {free_pc} work.5)) (release_setup work.0).1 in
        (reached.0, reached.1, free_argument work.0 call {deallocator} {link_pc}
            fp s reached work.7 valid fit ((work.11 low).1 ∙ ptr))""")
    emit("release_resume", f"""(cpu : CopyCPU) →
        let entry = setup_steps copy_image_words 2 (advance_to cpu {link_pc}) in
        (entry.pc ≡ {final_pc - 20}) × (entry.x 29 ≡ cpu.x 29)
        × (entry.ram ≡ resumed_ram cpu.ram (cpu.x 29))""", "λ cpu. (refl, refl, refl)")
    emit("work_to_final", f"""(cpu post : CopyCPU) (fp s t w dst : ℕ) (m : Bytes)
        (work : WorkResult copy_image_words cpu {work_pc} fp s t w m) →
        let call = free_input copy_image_words work.0 in
        let ram = resumed_ram post.ram fp in
        120 ≤ fp → w + 16 ≤ fp - 120 → s < 2 ^ 64 → load 8 m (s + 40) < 2 ^ 64 →
        load 8 m (fp - 24) ≡ s → load 8 work.0.ram (fp - 120) ≡ dst →
        FreeReturns call post w → w + 16 < 2 ^ 64 → dst + 16 < 2 ^ 64 →
        load 8 ram (load 8 ram (load 8 ram (fp - 8) + 32) - 8) ≡ 16 →
        FinalResult copy_image_words call post {final_pc} fp s w dst {deallocator} m""",
         f"""λ cpu post fp s t w dst m work valid low fit high ptr dest returns ws ds size.
        let call = free_input copy_image_words work.0 in
        let reached : AtFree work.0 call {deallocator} {link_pc} =
            rw (sym (resume_worker work.0 {free_pc} work.5)) (release_setup work.0).1 in
        let edge = resume_worker post {link_pc} (returns.0 ∙ reached.1) in
        let post_fp = returns.1 ∙ reached.2 ∙ work.7 in
        let entry = setup_steps copy_image_words 2 post in
        let step = release_resume post in
        let here : entry.pc ≡ {final_pc - 20} = rw (sym edge) step.0 in
        let same : entry.x 29 ≡ fp = rw (sym edge) (step.1 ∙ post_fp) in
        let bytes : entry.ram ≡ resumed_ram post.ram fp = rw (sym edge, sym post_fp) step.2 in
        finish_worker copy_image_words cpu post {work_pc} {final_pc} {deallocator} {link_pc}
            fp s t w dst m work valid low fit high ptr dest reached returns same bytes λ a b.
            let result = invoke_final entry (rw same valid) (rw (same, a) ws)
                (rw (same, b) ds) (rw (same, bytes) size) in
            rw (sym (resume_worker entry {final_pc - 20} here), sym a, sym b, sym same) result""")
    # Exact allocation projections on the successful path. _overflow and
    # generic table setup are separate paths outside this model.
    _, fixed = body("std::thread::run.thunk", 0, 7, at=worker)
    emit("fixed_worker_frame",
         f"""let actual : List ℕ = [ {", ".join(map(str, fixed))} ] in
        actual ≡ [ 0xA9BF7BFD, 0x910003FD, 0xD10443A6, 0xEB1B00DF,
            0x5400004A, word_at actual 5, 0x910000DF ]""")
    projection = f"let start : ℕ × Bytes = (fp - offset {fixed[2]}, ram) in"
    prev = "start"
    for index, (name, desc, slot, length) in enumerate((
            ("task", -16, 32, 32), ("work", 32, 56, 16), ("job", -24, 80, 48),
            ("temp", 24, 112, "size"), ("final", 32, 120, 16))):
        pc, block = body("std::thread::run.thunk", 0x50 + index * 48, 12, at=worker)
        output.append(f"\nabbrev pub alloc_{name} : List ℕ\nalloc_{name} = [ {', '.join(map(str, block))} ]\n")
        emit("shape_" + name, f"ReserveShape alloc_{name} {1024 + desc} {slot}",
             "(refl, refl, refl)")
        projection += f"\n        let {name}_buf = reserve_block alloc_{name} fp {length} {prev} in"
        prev = name + "_buf"
    if pc + 48 != job_pc - 28:
        raise ValueError("allocation does not fall through to Job")
    output.append(f"\nabbrev pub actual_frame : Bytes → ℕ → ℕ → (ℕ × Bytes)\n"
                  f"actual_frame ram fp size = {projection}\n        final_buf\n")
    emit("project_frame", """(ram : Bytes) (fp size : ℕ) →
        actual_frame ram fp size ≡ (final_sp fp size, prepared ram fp size)""",
         "λ ram fp size. refl")
    init = f"""let fp = cpu.x 29 in
        let ram = (actual_frame cpu.ram fp size).1 in
        let start = advance_to (record cpu {{ ram = ram }}) {job_pc - 28} in
        let s = load 8 ram (fp - 24) in
        let m = spilled ram fp in"""
    pair = f"JobTask copy_image_words start {job_pc} {task_pc} s (job_sp fp) (task_sp fp) m"
    emit("framed_job", f"""(cpu : CopyCPU) (size : ℕ) → {init}
        let root = load 8 m (fp - 8) in
        FrameInput fp size → ExternalTables m fp size → s + 48 < 2 ^ 64 →
        load 8 m (load 8 m (root - 24) - 8) ≡ 48 →
        load 8 m (load 8 m (root - 16) - 8) ≡ 32 →
        load 8 m (load 8 m (root - 24) - 48) ≡ 0 → {pair}""",
         f"""λ cpu size input tables src jsize tsize off. {init}
        let slots = frame_slots cpu.ram fp size input in
        let fits = input.1 in
        let enough = input.2 in
        let safe = table_safety m fp size input tables in
        let joined = job_then_task (framed_cpu cpu size) omega src (rw slots.2 omega)
            (rw slots.0 omega) jsize tsize off (rw slots.2 safe) in
        rw (slots.2, slots.0) at joined""")
    work_result = f"WorkResult copy_image_words pair.1 {work_pc} fp s (task_sp fp) (work_sp fp) m"
    emit("framed_work", f"""(cpu : CopyCPU) (size : ℕ) → {init}
        (pair : {pair}) → FrameInput fp size →
        load 8 m (s + 32) < 2 ^ 64 → load 8 m (s + 40) < 2 ^ 64 →
        tail_offset pair.1.ram fp ≡ 32 →
        WorkLayout (tail_store pair.1.ram fp (load 8 m (s + 32)) (load 8 m (s + 40))) fp →
        {work_result}""",
         f"""λ cpu size. {init} λ pair input l h off layout.
        let slots = live_slots cpu.ram fp size input in
        let fits = input.1 in
        let enough = input.2 in
        task_to_work start s (job_sp fp) (task_sp fp) (work_sp fp) m pair
            omega omega omega (inr omega) omega omega omega l h
            slots.0 slots.1 slots.2 off layout""")
    emit("framed_final", f"""(cpu post : CopyCPU) (size : ℕ) → {init}
        (pair : {pair}) (work : {work_result}) →
        let call = free_input copy_image_words work.0 in
        let saved = resumed_ram post.ram fp in
        FrameInput fp size → s < 2 ^ 64 → load 8 m (s + 40) < 2 ^ 64 →
        FreeReturns call post (work_sp fp) →
        load 8 saved (load 8 saved (load 8 saved (fp - 8) + 32) - 8) ≡ 16 →
        FinalResult copy_image_words call post {final_pc} fp s (work_sp fp) (final_sp fp size) {deallocator} m""",
         f"""λ cpu post size. {init} λ pair work input fit high returns desc.
        let fits = input.1 in
        let enough = input.2 in
        let slots = live_slots cpu.ram fp size input in
        let ptr = slots.4 ∙ sym (frame_slots cpu.ram fp size input).5 in
        work_to_final pair.1 post fp s (task_sp fp) (work_sp fp) (final_sp fp size) m work
            omega omega fit high ptr (work.12 omega ∙ slots.3) returns omega omega desc""")
    # The measured T argument is unit. Use its computed width for the
    # fourth allocation instead of quantifying over an unrelated size.
    frozen = f"let size = word_at measured_layout 3 in {init}"
    emit("recipe_chain", f"""(cpu : CopyCPU) → {frozen}
        FrameInput fp size → TableDomain m fp size → table_view m fp ≡ measured_layout →
        s + 48 < 2 ^ 64 → load 8 m (s + 32) < 2 ^ 64 → load 8 m (s + 40) < 2 ^ 64 →
        (pair : {pair}) × (work : {work_result}) ×
        ((post : CopyCPU) → let call = free_input copy_image_words work.0 in
            FreeReturns call post (work_sp fp) → FinalTableStable m post.ram fp →
            FinalResult copy_image_words call post {final_pc} fp s (work_sp fp) (final_sp fp size)
                {deallocator} m)""",
         f"""λ cpu. {frozen} λ input domain installed src low high.
        let view = installed ∙ layout_values in
        let pair = framed_job cpu size input (external_domain m fp size domain) src
            (ap (λ xs. word_at xs 0) view) (ap (λ xs. word_at xs 1) view)
            (ap (λ xs. word_at xs 4) view) in
        let keep = keep_tables m pair.0.ram pair.1.ram fp size s
            (load 8 m (s + 32)) (load 8 m (s + 40)) input domain pair.5 pair.10 view in
        let work = framed_work cpu size pair input low high keep.0 keep.1 in
        (pair, work, λ post returns unchanged.
            framed_final cpu post size pair work input (omega (src)) high returns
                (final_table_size m post.ram fp size input domain unchanged view))""")
    if linked:
        from linked import linked_tables
        unit, unit_size, guard = linked_tables(
            linked.read_bytes(), raw, sections, defined, starter, recipe, run, worker, table,
            [(recipe, 84), (run, 122), (witness, 62), (capture, 40), (job, 70), (child, 40),
             (task, 54), (claim, 96), (arc, 34), (option, 40)], emit, exact)
        emit("linked_snapshot", f"""(m : Bytes) (fp root j t f slide : ℕ) →
            j < 2 ^ 64 → t < 2 ^ 64 → load 8 m ({unit} + slide - 8) ≡ {unit_size} →
            ColdSlots m fp root j t f ({unit} + slide) → table_view m fp ≡ measured_layout""",
             f"""λ m fp root j t f slide jf tf const filled.
            installed_view m fp root j t f ({unit} + slide) jf tf const filled ∙ sym layout_values""")
        outcome = f"""            RootReads done.ram m root → load 8 m (fp - 8) ≡ root →
            load 8 m (root + 24) ≡ {unit} + slide → LayoutReturns m done.requested →
            s + 48 < 2 ^ 64 → load 8 m (s + 32) < 2 ^ 64 → load 8 m (s + 40) < 2 ^ 64 →
            (pair : {pair}) × (work : {work_result}) ×
            ((post : CopyCPU) → let call = free_input copy_image_words work.0 in
                FreeReturns call post (work_sp fp) → FinalTableStable m post.ram fp →
                FinalResult copy_image_words call post {final_pc} fp s (work_sp fp) (final_sp fp size)
                    {deallocator} m)"""
        emit("linked_chain", f"""(cpu : CopyCPU) (root slide : ℕ) (initial : Bytes) (answers locals : Regs) → {frozen}
            let done = execute_runner runner_program root answers locals initial in
            FrameInput fp size → TableDomain m fp size → answers 16 < 2 ^ 64 → answers 8 < 2 ^ 64 →
            load 8 m ({unit} + slide - 8) ≡ {unit_size} → InitialRunner initial root →
            {outcome}""",
             f"""λ cpu root slide initial answers locals. {frozen}
            λ input domain jf tf const fresh seen ptr arg layouts.
            let filled = from_runner runner_program initial m root fp ({unit} + slide)
                answers locals run_ready fresh jf seen ptr arg layouts in
            recipe_chain cpu input domain (linked_snapshot m fp root (answers 16) (answers 8)
                (load 8 m (root + 32)) slide jf tf const filled)""")
        emit("linked_fresh", f"""(cpu : CopyCPU) (root slide : ℕ) (initial : Bytes) (answers locals : Regs)
            (g : Graph) (spawn entry : ℕ) (values : Regs) → {frozen}
            let done = execute_runner runner_program root answers locals initial in
            FrameInput fp size → TableDomain m fp size → answers 16 < 2 ^ 64 → answers 8 < 2 ^ 64 →
            load 8 m ({unit} + slide - 8) ≡ {unit_size} →
            External g → CreateEdge g spawn entry → 56 ≤ root →
            Transferred g spawn entry values (root - 16) 0 (load 8 initial (root - 16)) →
            Transferred g spawn entry values (root - 24) 0 (load 8 initial (root - 24)) →
            (ready_branch ({guard} + slide) 0x540000C1 (load 8 initial (root - 16)) ≡ {guard} + slide + 4)
            × ({outcome})""",
             f"""λ cpu root slide initial answers locals g spawn entry values input domain jf tf const
                ok sync valid task job.
            let cold = cold_branch g spawn entry values initial root ({guard} + slide) ok sync valid task job in
            (cold.0, linked_chain cpu root slide initial answers locals input domain jf tf const cold.1)""")
    check_copy(words)
    return "".join(output)
