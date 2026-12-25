# SPDX-License-Identifier: Apache-2.0
"""Read-only validation of the retained arm64 executable's worker table sites."""
import struct


def linked_tables(exe, raw, sections, defined, start, recipe, run, worker, shortcut,
                  regions, emit, exact):
    def get(fmt, offset):
        return struct.unpack_from("<" + fmt, exe, offset)

    magic, cpu, _, kind, count = get("5I", 0)
    if (magic, cpu, kind) != (0xfeedfacf, 0x100000c, 2):
        raise ValueError("expected a thin ARM64 Mach-O executable")
    loaded = {}
    symtab = indirect = stubs = None
    pos = 32
    for _ in range(count):
        cmd, size = get("II", pos)
        if cmd == 25:
            for i in range(get("I", pos + 64)[0]):
                name, seg, addr, length, off = get("16s16sQQI", pos + 72 + i * 80)
                key = (seg.rstrip(b"\0"), name.rstrip(b"\0"))
                if key in loaded:
                    raise ValueError("ambiguous executable section")
                loaded[key] = addr, length, off
                if key == (b"__TEXT", b"__stubs"):
                    stubs = get("II", pos + 72 + i * 80 + 68)
        elif cmd == 2:
            symtab = get("4I", pos+8)
        elif cmd == 11:
            indirect = get("II", pos+56)
        pos += size
    text, length, offset = loaded[b"__TEXT", b"__text"]
    const, const_size, c_off = loaded[b"__TEXT", b"__const"]
    tables, table_size, _ = loaded[b"__DATA", b"__rattle_tables"]
    obj_off = sections[0][4]

    def symbol(name):
        address, = (a for label, sec, a in defined if label == name and sec == 1)
        return address

    def unchanged(pc, size):
        if pc < 0 or pc + size > min(length, sections[0][3]):
            raise ValueError("invalid linked code range")
        if exe[offset+pc:offset+pc+size] != raw[obj_off+pc:obj_off+pc+size]:
            raise ValueError(f"linked bytes differ from object at {pc:#x}")

    def code(pc, n):
        unchanged(pc, 4*n)
        return get(f"{n}I", offset+pc)

    for pc, n in regions:
        unchanged(pc, n)
    unchanged(worker, 64)
    unchanged(worker+72, 0x230)
    unchanged(symbol("rattle_copy"), 644)
    if min(const_size, sections[1][3]) < 192 or (
            exe[c_off:c_off+192] != raw[sections[1][4]:sections[1][4]+192]):
        raise ValueError("inconsistent builtin tables")
    if ("_table_built_in", 2, sections[1][2]) not in defined:
        raise ValueError("expected builtin tables at start of __const")
    if not (0 <= shortcut - sections[4][2] <= table_size - 8):
        raise ValueError("invalid shortcut address")
    cache = tables + shortcut - sections[4][2]

    def pair(name, pc, reg, target):
        hi, lo = get("II", offset+pc)
        emit(name, f"LinkedPair {text+pc} {hi} {lo} {reg} {target}",
             "(refl, refl, refl, refl, refl, refl, λ slide aligned. omega)")

    entry = symbol("_table_0")
    top = symbol("_table_114")
    assign = symbol("_table_7")
    fill = symbol("_table_22")
    reader = symbol("_table_6")
    pair("loaded_starter", start+0x70, 0, text+recipe)
    pair("loaded_runner", worker+64, 0, text+run)
    for i, delta in enumerate((0x48, 0x128, 0x178)):
        pair(f"loaded_cache_{i}", start+delta, 1 if not i else 3, cache)
    pair("loaded_builtin", reader+0x174, 3, const)
    for name, pc in (("starter", start+0x78), ("runner", worker+72)):
        emit("loaded_bl_" + name, f"Calls {text+pc} {code(pc, 1)[0]} {text+entry}",
             "(refl, omega, refl)")

    def block(name, pc, expected):
        exact(name, code(pc, len(expected.split())),
              ", ".join("0x" + word for word in expected.split()))

    def branch(name, pc, target):
        word, = code(pc, 1)
        emit(name, f"({word} / 67108864 ≡ 5) × (branch_pc {text+pc} 67108864 "
             f"({word} % 67108864) ≡ {text+target})", "(refl, refl)")

    # Bind call destinations to the linked image's indirect symbol names.
    if not (stubs and symtab and indirect):
        raise ValueError("missing Mach-O stub metadata")
    stub_addr, stub_bytes, _ = loaded[b"__TEXT", b"__stubs"]
    symbols, nsym, strings, nstr = symtab
    first_stub, stride = stubs
    if stride != 12 or stub_bytes % stride or first_stub + stub_bytes // stride > indirect[1]:
        raise ValueError("invalid ARM64 stub extent")

    def external(name, pc, callee):
        word, = get("I", offset+pc)
        target = text + pc + (word % (1 << 26)) * 4
        relative = target - stub_addr
        if not 0 <= relative < stub_bytes or relative % stride:
            raise ValueError("BL misses the ARM64 stub section")
        i, = get("I", indirect[0] + 4 * (first_stub + relative // stride))
        if i >= nsym:
            raise ValueError("bad indirect symbol")
        location, kind = get("IB", symbols + 16*i)
        if (kind & 0x0f != 1 or location >= nstr or
                exe[strings+location:strings+nstr].split(b"\0", 1)[0] != callee.encode()):
            raise ValueError(f"expected undefined symbol {callee}")
        emit(name, f"Calls {text+pc} {word} {target}", "(refl, omega, refl)")

    spawn = symbol("_spawn")
    for name, pc in (("direct", start+0x13c), ("retry", start+0x18c)):
        emit("launch_" + name, f"Calls {text+pc} {code(pc, 1)[0]} {text+spawn}",
             "(refl, omega, refl)")
    for name, delta in (("create", 0x100), ("self", 0x1b4), ("detach", 0x1c0),
                        ("setspecific", 0x298)):
        external("pthread_" + name, spawn+delta, "_pthread_" + name)
    keep, req, cb, inv = ("[ " + ", ".join(map(str, code(spawn+off, n))) + " ]" for off, n in
                          ((0x24, 2), (0xe0, 8), (0x18c, 10), (0x2b0, 4)))
    emit("linked_bootstrap", f"Bootstrap {text+spawn+0xf4} {text+spawn+0x18c} "
         f"{keep} {req} {cb} {inv}", "(refl, refl, refl, refl, refl)")
    block("linked_job_stores", start+0xfc, """F94007E8 F9000268 F9400BE8 F9000668
          F9400FE8 F9000A68 F94013E8 F9000E68 F9001274 D2800030 F9001670""")
    block("linked_ready", worker+36, "AA0703E6 D10040D1 C8DFFE21 F100003F 540000C1 D503201F AA0603E1")
    # SUB X17, X6, #16; LDAR X1, [X17]; CMP; B.NE.
    address, read, _, cond = code(worker+40, 4)
    emit("linked_guard", f"""AcquireLoad {address} {read}
        × (bt {text+worker+52} {cond} ≡ {text+worker+76})""",
         "((refl, refl, refl, refl, refl, refl, refl), refl)")

    # Reuse branches directly to the root spill, bypassing _table_0.
    # The third allocation reloads Job via FP-8, not via the ready value.
    save, = code(worker+76, 1)
    reload, job_read = code(worker+0xb0, 2)
    cas, = code(assign+0x114, 1)
    emit("reuse_code", f"ReuseCode {cas} {save} {reload} {job_read}",
         "(" + ", ".join(["refl"] * 11) + ")")
    block("runtime_barrier", reader+0x48, "F9400063 D5033BBF")
    # The reader can't see the new task and then the old Job.
    emit("linked_fresh_job", f"NeverStale {read}", "never_stale _ refl")
    block("loaded_entry", entry, """A9BF7BFD 910003FD D10023BD D14007FF D10043FF F11643BD
          F81F03A0 F81E83A1 F81E03A2 F81D83A3 AA1D03E8 D2800002 D10023BD 10000087 D503201F F90003A7""")
    branch("dispatch_builder", entry+64, top)
    for name, item, continuation in (("starter", recipe, entry+68), ("runner", run, entry+68)):
        actual, ret = text + item, text + continuation
        emit("entry_" + name, f"""(m : Bytes) (fp root x2 x3 slide : ℕ) →
            40 ≤ fp → {actual} + slide < 2 ^ 64 → root < 2 ^ 64 → {ret} + slide < 2 ^ 64 →
            let ram = dispatch_spills m fp ({actual} + slide) root x2 x3 ({ret} + slide) in
            (load 8 ram (fp - 8 - 8) ≡ {actual} + slide)
            × (load 8 ram (fp - 8 - 16) ≡ root) × (load 8 ram (fp - 8) ≡ {ret} + slide)""",
             f"""λ m fp root x2 x3 slide.
            dispatch_inputs m fp ({actual} + slide) root x2 x3 ({ret} + slide)""")
    block("runner_enter", worker+60, "AA0603E1")
    block("runner_spill", worker+76, "F81F83A6")
    block("builder_result", top+0x180, "F85F03A3 AA0303E6 F94003A7 910023BD D61F00E0")
    block("loaded_return", entry+68, "B11643BD 910023BD 910003BF A8C17BFD D65F03C0")
    block("recipe_guard", top, "F85F83A3 79401C63 F100007F 540000E1")
    block("recipe_draft", top+0x6c, """AA0803E3 F85F03A1 F9007061 AA0803E3 F85F83A1 F9007461
          F85F83A3 F85F83A1 79401C21 D2800051 9B117C21 AB010063 F81E83A3""")
    terms = symbol("_table_27")
    force = symbol("_table_29")
    branch("force_terms", top+0xdc, force)
    branch("enter_terms", force+0x3c, terms)
    block("classify_term", terms+0x18, """F85F03A3 79400063 F2400C63 F81D83A3 F85D83A3 F100007F 540000E1""")
    branch("construct_term", terms+0x1c4, symbol("_table_26"))
    branch("assign_term", terms+0x200, assign)
    block("term_advance", terms+0x214, "79400021 D344FC21 B1001021 D2800051 9B117C21 AB010063")
    block("function_advance", top+0x2b0, "79400021 D344FC21 B1001021 D2800051 9B117C21 AB010063")
    block("layout_items", top+0x1d0, "B1001000 D2800051 9B117C00 AB000021 79400021")
    branch("read_item", top+0x200, reader)
    branch("layout_item", top+0x228, symbol("_table_101"))
    branch("read_ready", top+0x130, reader)
    block("ready_operand", top+0x140, "D2800081 D2800031 9B117C21 B1000421")
    branch("publish_ready", top+0x174, assign)
    branch("publish_field", top+0x29c, assign)
    block("nonplain_target", assign+0xec, """F85D83A3 F85E03A1 D2800111 9B117C21 EB010063
          D2800001 F85E83A0 AA0103E6 D1002071 AA0603F0 C8F0FE20 D50339BF""")
    block("size_source", symbol("_table_95"), "F85F83A3 D2800001 AA0803E0 F9400400 D5033BBF")
    block("field_base", symbol("_table_88")+0xf8, "B1001421")
    branch("size_fill", symbol("_table_95")+0x34, fill)
    branch("offset_fill", symbol("_table_88")+0x120, fill)
    words = ", ".join(map(str, code(fill, 11)))
    emit("linked_fill", f"FillShape [ {words} ]")
    emit("linked_slot", f"(table index : ℕ) → fill_address [ {words} ] table index ≡ "
         "slot_address table index", f"λ table index. fill_location [ {words} ] table index linked_fill")
    block("builtin_math", reader+0x17c, "F85E83A1 D28000D1 9B117C21 B1001421 D2800111 9B117C21 AB010063")
    sizes = [get("Q", c_off + 48*i + 32)[0] for i in range(4)]
    exact("builtin_sizes", sizes, "0, 1, 8, 8")
    return const + 40, sizes[0], text + worker + 52
