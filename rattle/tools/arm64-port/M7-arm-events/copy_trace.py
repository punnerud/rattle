# SPDX-License-Identifier: Apache-2.0
"""Check the projected load/store schedule against the retained instruction stream."""


def signed(value, width):
    sign = 1 << (width - 1)
    return (value ^ sign) - sign


def execute(words, initial, s, d, n):
    # Restricted ARM64 fragment. All conditions in rattle_copy depend
    # only on unsigned carry and zero, never on the bytes being copied.
    memory = bytearray(initial)
    x = [None] * 32
    x[:3] = d, s, n
    q = [None] * 32
    pc, carry, zero = 0, None, None
    accesses = []
    for _ in range(200 + 4 * n):
        if not 0 <= pc < len(words):
            raise ValueError("branch outside rattle_copy")
        word = words[pc]
        pc += 1
        top = word >> 24
        rd, rn, rm = word & 31, (word >> 5) & 31, (word >> 16) & 31
        imm = (word >> 10) & 4095
        if word == 0xd65f03c0:
            return memory, accesses
        if word == 0xd503201f:
            continue
        if word >> 26 == 5:
            pc += signed(word & 0x3ffffff, 26) - 1
        elif top == 0x54 and rd in (2, 3, 8) and carry is not None:
            if {2: carry, 3: not carry, 8: carry and not zero}[rd]:
                pc += signed((word >> 5) & 0x7ffff, 19) - 1
        elif top == 0xaa:
            x[rd] = x[rm]
        elif top in (0x91, 0xab, 0xb1, 0xd1, 0xeb, 0xf1):
            a, b = x[rn], x[rm] if top in (0xab, 0xeb) else imm
            sub = top in (0xd1, 0xeb, 0xf1)
            value = a - b if sub else a + b
            if top in (0xab, 0xb1, 0xeb, 0xf1):
                carry = value >= 0 if sub else value >= 2**64
                zero = value % (1 << 64) == 0
            if rd != 31:
                x[rd] = value % (1 << 64)
        elif top == 0xad or (top & 63) in (0x38, 0x39):
            pair = top == 0xad
            load = bool(word & (1 << 22))
            registers = q if pair else x
            size = 16 if pair else 1 << (word >> 30)
            if pair:
                offset = signed((word >> 15) & 127, 7) * size
            elif top & 1:
                offset = imm * size
            else:
                offset = signed((word >> 12) & 511, 9)
            address = x[rn] + offset
            count = size * (2 if pair else 1)
            start = s if load else d
            if not start <= address <= start + n - count:
                raise ValueError("access outside declared interval")
            accesses.append((load, address - start, count))
            lanes = (rd, (word >> 10) & 31) if pair else (rd,)
            for reg in lanes:
                if load:
                    registers[reg] = bytes(memory[address:address+size])
                else:
                    memory[address:address+size] = registers[reg]
                address += size
        else:
            raise ValueError(f"unsupported instruction {word:#x}")
    raise ValueError("copy failed to return")


def schedule(n, backward, close):
    if n == 0:
        return []
    if n <= 16:
        w = next(k for k in (8, 4, 2, 1) if n >= k)
        return [(load, pos, w) for load in (True, False) for pos in (0, n-w)]
    if n < 32 and not backward and not close:
        return [(load, pos, 8) for start in (0, n-16) for load in (True, False) for pos in (start, start+8)]
    result = []
    left = n
    while left >= 32:
        pos = left - 32 if backward else n - left
        result.extend(((True, pos, 32), (False, pos, 32)))
        left -= 32
    if not backward and not close:
        return result + [(True, n-32, 32), (False, n-32, 32)]
    if left >= 16:
        for _ in range(2):
            pos = left - 8 if backward else n - left
            result.extend(((True, pos, 8), (False, pos, 8)))
            left -= 8
    base = 0 if backward else n - left
    return result + [(load, base + pos, w) for load, pos, w in schedule(left, backward, close)]


def check_copy(words):
    count = 0
    for n in (*range(273), 511, 512, 513, 1025):
        initial = bytes((i * 37 + i // 11 + 17) % 256 for i in range(3 * n + 200))
        s = n + 93
        for gap in sorted({0, 1, 3, 8, 15, 16, 17, 31, 32, 33, 64, n // 2, n-1, n, n+1}):
            for d in {s-gap, s+gap}:
                out, trace = execute(words, initial, s, d, n)
                expected = initial[:d] + initial[s:s+n] + initial[d+n:]
                if out != expected or trace != schedule(n, s <= d < s+n, 0 < s-d < 32):
                    raise ValueError(f"copy trace mismatch for {s=} {d=} {n=}")
                count += 1
    print(f"Checked {count} instruction traces against snapshot copies", flush=True)
