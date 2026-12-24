# SPDX-License-Identifier: Apache-2.0
"""What is known about an A64 word in compiler/backend/arm64: meaning(word) names the constructor that the model's decoder
gives it, or None, and theorems(word) names the decoding theorems that say so. `Decode.antt` and `Richer.antt` in arm64/model
are written over in Python here; `inventory.py --model` has AnTT compute the original for one word of each form, and
`--model N` for N random words too."""


def at(w, low, count): return w >> low & (1 << count) - 1


def richer(w):
    d, n, m, wide = at(w, 0, 5), at(w, 5, 5), at(w, 16, 5), at(w, 31, 1)
    bit = lambda i: at(w, i, 1)
    fits = lambda v: v < (64 if wide else 32)
    log, all_, u = at(w, 22, 2), bit(30), bit(29)
    lanes = lambda uu, op: not wide and u == uu and at(w, 24, 5) == 0b01110 and bit(21) and at(w, 10, 6) == op
    one = lambda uu, op: not wide and u == uu and at(w, 24, 5) == 0b01110 and at(w, 10, 12) == op
    mixing = lambda op: at(w, 24, 8) == 0b01001110 and not bit(21) and at(w, 10, 6) == op
    amount = at(w, 16, 7); lane = 3 if amount >= 64 else 2 if amount >= 32 else 1 if amount >= 16 else 0
    shifting = lambda uu, op: not wide and u == uu and at(w, 23, 6) == 0b011110 and amount >= 8 and at(w, 10, 6) == op
    # On general registers.
    if at(w, 24, 5) == 0b01010 and fits(at(w, 10, 6)): return "bitwise"
    if at(w, 24, 5) == 0b01011 and not bit(21) and log < 3 and fits(at(w, 10, 6)): return "sum"
    if at(w, 21, 8) == 0b01011001 and at(w, 10, 6) in (16, 48) and n != 31 and (bit(29) or d != 31): return "sum_of_half"
    if at(w, 23, 6) == 0b100010 and n != 31 and (bit(29) or d != 31): return "sum_constant"
    if at(w, 21, 8) == 0b11010000 and at(w, 10, 6) == 0: return "sum_carry"
    if at(w, 23, 6) == 0b100101 and at(w, 29, 2) != 1 and (wide or not bit(22)): return "move_wide"
    if at(w, 23, 6) == 0b100110 and at(w, 29, 2) != 3 and bit(22) == wide and fits(at(w, 16, 6)) and fits(at(w, 10, 6)): return "field"
    if at(w, 23, 8) == 0b00100111 and bit(22) == wide and not bit(21) and fits(at(w, 10, 6)): return "extract"
    if at(w, 21, 10) == 0b0011010110 and at(w, 12, 4) == 2: return "shift_by"
    if at(w, 21, 10) == 0b0011010110 and at(w, 11, 5) == 1: return "quotient"
    if at(w, 21, 10) == 0b0011011000: return "product"
    if at(w, 21, 11) in (0b10011011001, 0b10011011101) and not bit(15): return "long_product"
    if at(w, 21, 11) in (0b10011011010, 0b10011011110) and at(w, 10, 6) == 31: return "high_product"
    if at(w, 12, 19) == 0b1011010110000000000 and at(w, 10, 2) == 0: return "turn"
    if at(w, 10, 21) == (0b101101011000000000011 if wide else 0b101101011000000000010): return "turn"
    if at(w, 10, 21) == 0b101101011000000000100: return "turn"
    if at(w, 21, 8) == 0b11010100 and not bit(29) and not bit(11): return "select"
    if at(w, 21, 10) == 0b1111010010 and at(w, 10, 2) == 2 and not bit(4): return "compare_constant"
    if at(w, 21, 11) == 0b10111010000 and at(w, 10, 5) == 1 and not bit(4): return "set_flags"
    if at(w, 23, 6) == 0b100100 and (at(w, 29, 2) == 3 or d != 31):
        N, imms = bit(22), at(w, 10, 6)
        size = 64 if N else 32 if imms < 32 else 16 if imms < 48 else 8 if imms < 56 else 4 if imms < 60 else 2 if imms < 62 else 0
        if size and imms % size + 1 != size and (wide or not N): return "bitwise_constant"
    # On the program counter.
    if at(w, 24, 5) == 0b10000 and wide: return "page_address"
    if at(w, 26, 6) == 0b100101: return "call"
    if at(w, 10, 22) == 0b1101011000111111000000 and d == 0: return "call_register"
    if at(w, 10, 22) == 0b1101011001011111000000 and d == 0: return "return"
    if at(w, 24, 7) == 0b0110100: return "branch_zero"
    # On memory.
    size, opc = at(w, 30, 2), at(w, 22, 2)
    place = bit(24) or (not bit(21) and at(w, 10, 2) != 2) or (bit(21) and at(w, 10, 2) == 2 and at(w, 13, 3) == 3)
    if at(w, 25, 5) == 0b11100 and not (size == 3 and opc >= 2) and not (size == 2 and opc == 3) and place: return "moves"
    if at(w, 25, 5) == 0b11110 and (opc < 2 or size == 0) and place: return "moves_vector"
    if at(w, 10, 20) == 0b00100011011111111111: return "load_acquire"
    if at(w, 10, 20) == 0b00100010011111111111: return "store_release"
    if w == 0xF9800000 + 32 * n: return "prefetch"
    # On floats.
    if at(w, 23, 9) == 0b000111100 and bit(21) and at(w, 10, 2) == 1 and not bit(4): return "compare_floats_if"
    if at(w, 23, 8) == 0b00111100 and at(w, 10, 12) == 0b100010000000: return "float_of_int"
    if at(w, 23, 8) == 0b00111100 and at(w, 10, 12) == 0b111000000000: return "int_of_float"
    if at(w, 10, 22) == 0b0001111000100111000000: return "float_of_word"
    # On lanes.
    every = {(0, 0b100001), (1, 0b100001), (1, 0b100011), (0, 0b001101), (1, 0b001101), (0, 0b000011), (1, 0b000011), (0, 0b001011), (1, 0b001011),
             (0, 0b010001), (1, 0b010001)}
    short = {(0, 0b100111), (0, 0b011011), (0, 0b011001), (1, 0b011011), (1, 0b011001), (1, 0b011101)}
    op = (u, at(w, 10, 6))
    if lanes(*op) and (op in every and (all_ or log < 3) or op in short and log < 3): return "lanewise"
    if at(w, 21, 11) == 0b01001110101 and at(w, 10, 6) == 0b101111: return "add_pairs"
    if lanes(0, 7) and log < 3 or lanes(1, 7) and log < 2: return "whole"
    if any(mixing(o) for o in (14, 30, 6, 22, 10, 26)): return "shuffle"
    if mixing(0) and log == 0: return "shuffle_table"
    if at(w, 21, 11) == 0b01101110000 and not bit(15) and not bit(10): return "join_at"
    if at(w, 10, 22) == 0b0110111000100000010110: return "whole_not"
    if (one(0, 0b100000101110) or one(1, 0b100000101110)) and all_: return "alone"
    if at(w, 10, 22) == 0b0100111010100000000010: return "reverse_words"
    if one(1, 0b100000001010) and all_ and log < 3: return "add_long_pairs"
    if (at(w, 10, 12) in (0b100001001010, 0b100001010010)) and not wide and at(w, 24, 5) == 0b01110 and log < 3: return "cut"
    if (lanes(0, 48) or lanes(1, 48)) and log < 3: return "long"
    if at(w, 10, 22) == 0b0100111001110001101110: return "sum_halves"
    # On parts of a register.
    if shifting(0, 0b010101) and all_: return "shift_left"
    if shifting(1, 1) and all_: return "shift_right"
    if shifting(0, 1) and all_: return "shift_right_signed"
    if (shifting(0, 0b101001) or shifting(1, 0b101001)) and lane < 3 and amount == 8 << lane: return "grow"
    if at(w, 21, 11) == 0b01001110000 and at(w, 10, 6) == 1 and m % 16: return "repeat"
    if at(w, 10, 22) == 0b0100111000001000000011: return "repeat_word"
    if at(w, 21, 11) == 0b01101110000 and not bit(15) and bit(10) and m % 16: return "put_lane"
    if at(w, 10, 22) == 0b0000111000000010001111: return "take_half"
    if at(w, 19, 11) == 0b00111100000 and not wide and at(w, 10, 6) in (0b111001, 1, 0b011001): return "fill"
    # Floats on lanes.
    high = bit(23)
    if all_ and any(lanes(a, b) and high == c for a, b, c in ((0, 53, 0), (0, 53, 1), (1, 55, 0), (1, 63, 0), (0, 57, 0), (1, 57, 0), (1, 57, 1))): return "floats"
    if lanes(0, 51) and all_ and not high: return "fused_floats"
    if all_ and any(one(a, b) and high == c for a, b, c in ((1, 0b100001111110, 1), (0, 0b100001100010, 0), (0, 0b100001100110, 0), (0, 0b100001100010, 1),
                                                             (0, 0b100001100110, 1), (0, 0b100001110110, 0), (0, 0b100001101110, 1))): return "float_alone"
    if at(w, 10, 22) == 0b0000111001100001011110: return "widen_floats"
    if at(w, 10, 22) == 0b0000111001100001011010: return "narrow_floats"
    # What came last.
    if wide and at(w, 23, 6) == 0b100010 and (n == 31 or not bit(29) and d == 31) and (bit(30) or bit(29) or bit(22)): return "sum_constant_at"
    if wide and at(w, 21, 8) == 0b01011001 and at(w, 10, 3) < 5: return "sum_extended"
    if at(w, 25, 7) == 0b1010100 and at(w, 23, 2): return "pair"
    if at(w, 25, 7) == 0b1010110 and at(w, 23, 2): return "pair_vector"
    if w in (0xD5033BBF, 0xD5033FDF, 0xD50339BF): return "barrier"
    if w == 0xD500405F: return "flags_of_floats"
    if w >> 5 == 0x6F00E400 >> 5 or at(w, 19, 13) == 0b0110111100000 and at(w, 10, 6) == 1: return "fill"
    if at(w, 25, 6) == 0b011011: return "branch_bit"
    if at(w, 23, 9) == 0b010111100 and bit(21) and at(w, 10, 6) == 0b111001: return "equal_floats"
    return None


def stops(w):
    """UDF and BRK have no meaning in the model, so its processor takes no step there, which is what they are for."""
    return w < 65536 or w & 0xFFE0001F == 0xD4200000


def meaning(w):
    """The constructor of `Instr`, with `richer ` before those of `Richer`."""
    d, n, top, low, all_ = at(w, 0, 5), at(w, 5, 5), at(w, 21, 11), at(w, 10, 6), at(w, 10, 22)
    if low == 0 and top in (0b10001010000, 0b10101010000, 0b11001010000, 0b11101010000): return "logic"
    if low == 0 and top in (0b10001011000, 0b10101011000, 0b11001011000, 0b11101011000): return "sum"
    if top == 0b10011010110 and low in (8, 9, 10): return "shift_by"
    if top == 0b10011011000 and not at(w, 15, 1): return "madd"
    if top == 0b10011010100 and at(w, 10, 2) == 0: return "csel"
    if at(w, 23, 9) == 0b110100101: return "movz"
    if at(w, 23, 9) == 0b111100101: return "movk"
    if at(w, 16, 16) == 0b1101001101000000: return "ubfm"
    if at(w, 16, 16) == 0b1001001101000000: return "sbfm"
    if at(w, 24, 8) == 0b10011000: return "ldrsw_literal"
    if at(w, 24, 5) == 0b10000 and not at(w, 31, 1): return "adr"
    if at(w, 26, 6) == 0b000101: return "branch"
    if at(w, 24, 8) == 0b01010100 and not at(w, 4, 1): return "branch_if"
    if all_ == 0b1101011000011111000000 and d == 0: return "br"
    if w == 0xD500401F: return "cfinv"
    if at(w, 21, 9) in (0b111000010, 0b111000000) :
        return None if at(w, 10, 2) == 2 else "ldr" if at(w, 22, 1) else "str"
    float_ = lambda code: at(w, 24, 8) == code and at(w, 22, 2) <= 1
    if float_(0b00011110) and at(w, 21, 1):
        if low in (0b001010, 0b001110, 0b000010, 0b000110): return "arithmetic"
        if at(w, 10, 11) in (0b00001110000, 0b00100010000, 0b00100110000, 0b00101010000, 0b00101110000): return "single"
    if float_(0b00011111) and not at(w, 21, 1) and not at(w, 15, 1): return "fmadd"
    if float_(0b00011110) and at(w, 21, 1) and low == 0b001000 and d == 0: return "fcmp"
    if float_(0b10011110) and at(w, 21, 1) and at(w, 10, 11) == 0b00010000000: return "scvtf"
    if float_(0b10011110) and at(w, 21, 1) and at(w, 10, 11) == 0b11000000000: return "fcvtzs"
    if all_ in (0b0001111001100010010000, 0b0001111000100010110000): return "fcvt"
    if at(w, 5, 27) == 0b110101010011101101000010000: return "mrs_nzcv"
    if at(w, 5, 27) == 0b110101010001101101000010000: return "msr_nzcv"
    if at(w, 24, 8) == 0b10110101: return "branch_nonzero"
    if at(w, 22, 10) == 0b1101000100 and d != 31 and n != 31: return "sub_immediate"
    if top == 0b11111010010 and at(w, 10, 2) == 0 and not at(w, 4, 1): return "ccmp"
    if all_ == 0b0000111000100000010110: return "cnt_8b"
    if all_ == 0b0000111000110001101110: return "addv_8b"
    if at(w, 21, 9) == 0b111000111 and low == 0b100000: return "swpal"
    if at(w, 21, 9) == 0b111000111 and low == 0: return "ldaddal"
    if at(w, 21, 9) == 0b001000111 and low == 63: return "casal"
    if top in (0b10111010000, 0b11111010000) and low == 0: return "sum"
    if top == 0b10011010110 and low == 11: return "shift_by"
    if top == 0b10011010110 and low == 2: return "udiv"
    if top == 0b10011010110 and low == 3: return "sdiv"
    if top == 0b10011011000: return "msub"
    if top == 0b10011011110 and low == 31: return "umulh"
    if top == 0b10011010100 and at(w, 10, 2) == 1: return "csinc"
    if top == 0b10010011110: return "extr"
    if all_ == 0b1101101011000000000100: return "clz"
    if all_ == 0b1101101011000000000000: return "rbit"
    if at(w, 16, 16) == 0b1011001101000000: return "bfm"
    if w in (0xD503201F, 0xD503203F): return "hint"
    if top == 0b00111100110 and at(w, 10, 2) == 0: return "ldur_q"
    if top == 0b00111100100 and at(w, 10, 2) == 0: return "stur_q"
    if top == 0b01101110111 and low == 0b100011: return "cmeq_2d"
    if all_ == 0b0100111000001000000001: return "dup_2d"
    if all_ in (0b0100111000001000001111, 0b0100111000011000001111): return "umov_d"
    if all_ == 0b1001111001100111000000: return "fmov_to_d"
    if all_ == 0b1001111001100110000000: return "fmov_from_d"
    if all_ == 0b0001111000100110000000: return "fmov_from_s"
    it = richer(w)
    if it: return "richer " + it
    if at(w, 22, 10) == 0b1001000100 and 31 in (d, n): return "add_stack"
    return None


# Decoding theorems in arm64/decoding/lemmas/Decoding.antt: the name, the word with zeros where it may vary, the bits that
# may vary, and what is asked of them.
D, N, M, COND, IMM9, IMM16 = 31, 31 << 5, 31 << 16, 15 << 12, 511 << 12, 65535 << 5
SIZE, DOUBLE = 3 << 30, 1 << 22
same = lambda w: at(w, 0, 5) == at(w, 5, 5)
last = lambda w: at(w, 10, 6) in (7, 15, 31, 63)
ours = lambda w: at(w, 5, 5) < 16
THEOREMS = [
    ("is_orr", 0xAA000000, D | N | M, None), ("is_eor", 0xCA000000, D | N | M, None), ("is_ands", 0xEA000000, D | N | M, None),
    ("is_add", 0x8B000000, D | N | M, None), ("is_adds", 0xAB000000, D | N | M, None), ("is_subs", 0xEB000000, D | N | M, None),
    ("is_mul", 0x9B007C00, D | N | M, None), ("is_csel", 0x9A800000, D | N | M | COND, None), ("is_movz", 0xD2800000, D | IMM16, None),
    ("is_movn", 0x92800000, D | IMM16, lambda w: at(w, 0, 5) != 31),
    *[(name, op, D | N | 4095 << 10, lambda w: 31 not in (at(w, 0, 5), at(w, 5, 5))) for name, op in (("is_short_add", 0x91000000), ("is_short_sub", 0xD1000000))],
    ("is_movk", 0xF2800000, D | IMM16 | 3 << 21, None), ("is_load", 0x38400000, SIZE | D | N | IMM9, ours), ("is_store", 0x38000000, SIZE | D | N | IMM9, ours),
    ("is_ubfm", 0xD3400000, D | N | 63 << 10, lambda w: same(w) and last(w)), ("is_sbfm", 0x93400000, D | N | 63 << 10, lambda w: same(w) and last(w)),
    ("is_shift", 0x9AC02000, D | N | M | 3 << 10, lambda w: at(w, 10, 2) < 3), ("is_next_word", 0x10000070, 0, None), ("is_next_word", 0x100000B0, 0, None),
    ("is_next_word", 0x100000D0, 0, None), ("is_distance_load", 0x98000071, 0, None), ("is_call_load", 0x98000091, 0, None), ("is_push", 0xF81F8C90, 0, None),
    ("is_pop", 0xF8408490, 0, None), ("is_br", 0xD61F0000, N, None), ("is_skip", 0x14000002, 0, None), ("is_branch", 0x14000000, 2 ** 26 - 1, None), ("is_cfinv", 0xD500401F, 0, None),
    ("is_branch_if", 0x540000C0, 15, lambda w: at(w, 0, 4) not in (4, 5, 14, 15)), ("is_branch_over", 0x54000040, 15, lambda w: at(w, 0, 4) not in (4, 5, 14, 15)), ("is_adcs", 0xBA000000, D | N | M, None), ("is_sbcs", 0xFA000000, D | N | M, None),
    ("is_rorv", 0x9AC02C00, D | N | M, None), ("is_umulh", 0x9BC07C00, D | N | M, None), ("is_sdiv", 0x9AC00C00, D | N | M, None), ("is_msub", 0x9B008000, D | N | M, None),
    ("is_extr", 0x93C0FC00, D | N | M, None), ("is_csinc", 0x9A800400, D | N | M | COND, None), ("is_cmeq", 0x6EE08C00, D | N | M, None), ("is_bfm", 0xB3401C00, D | N, None),
    ("is_clz", 0xDAC01000, D | N, None), ("is_rbit", 0xDAC00000, D | N, None), ("is_dup", 0x4E080400, D | N, None), ("is_umov", 0x4E083C00, D | N | 1 << 20, None),
    ("is_to_xmm", 0x9E670000, D | N, None), ("is_from_double", 0x9E660000, D | N, None), ("is_from_single", 0x1E260000, D | N, None),
    ("is_wide_load", 0x3CC00000, D | N | IMM9, ours), ("is_wide_store", 0x3C800000, D | N | IMM9, ours), ("is_nop", 0xD503201F, 0, None), ("is_nop", 0xD503203F, 0, None),
    ("is_swap", 0x38E08200, SIZE | D | M, None), ("is_add_update", 0x38E00200, SIZE | D | M, None), ("is_compare_swap", 0x08E0FE00, SIZE | D, None),
    ("is_expected", 0xD3400011, 63 << 10, last), ("is_fused", 0x1F000000, DOUBLE | D | N | M | 31 << 10, lambda w: at(w, 0, 5) == at(w, 10, 5)),
    ("is_compare", 0x1E202000, DOUBLE | N | M, None), ("is_of_int", 0x9E220000, DOUBLE | D | N, None), ("is_to_int", 0x9E380000, DOUBLE | D | N, None),
    ("is_convert", 0x1E624000, D | N, None), ("is_convert", 0x1E22C000, D | N, None), ("is_flag_read", 0xD53B4210, 1, None), ("is_flag_write", 0xD51B4210, 1, None),
    ("is_unordered_flags", 0xD2BA0011, 0, None), ("is_limit_word", 0xD2F00010, 0, None), ("is_limit", 0xD2ABE010, 0, None), ("is_limit", 0xD2E87C10, 0, None),
    ("is_udiv", 0x9AC00810, M, None), ("is_load_there", 0x38400200, SIZE | D, None), ("is_store_there", 0x38000200, SIZE | D, None),
    ("is_wide_load_there", 0x3CC00200, D | 16 << 12, None), ("is_wide_store_there", 0x3C800200, D | 16 << 12, None),
    ("is_load_acquire", 0x08DFFE00, SIZE | 15, None), ("is_store_release", 0x089FFE00, SIZE | 15, None),
    *[("is_float", 0x1E200000 | op << 10, DOUBLE | D | N | M, same) for op in (0b001010, 0b001110, 0b000010, 0b000110)],
    *[("is_float", 0x1E200000 | op << 10, DOUBLE | D | N, None) for op in (0b00001110000, 0b00100010000, 0b00100110000, 0b00101010000, 0b00101110000)],
    *[("is_division", w, 0, None) for w in (0xB50000A2, 0x1400000B, 0xD2800810, 0xFA513042, 0x54000043, 0xCB110042, 0xD1000610, 0xB5FFFF50)],
    ("is_count_by_byte", 0x0E205A52, 0, None), ("is_count_by_byte", 0x0E31BA52, 0, None)]


def theorems(w): return [name for name, word, free, asks in THEOREMS if w & ~free == word and (asks is None or asks(w))]


# ## The words that the proved encoder can write
#
# The same as `words_of` in arm64/over/compiler/backend/x86/assembler/specs/Encoding.antt, line by line. `arm64_follows` is about
# these and no others. The words for a distance aren't here, as they are data in the code.

def _given():
    R, X, W = range(16), range(8), range(4)
    three = lambda op, d, n, m: op + (m << 16) + (n << 5) + d
    yield from (0, 0xD503201F, 0xD503203F, 0xD63F0380, 0xD61F0200, 0xD61F0220, 0xF81F8C90, 0xF8408490, 0xD500401F, 0x98000071, 0x98000091, 0x14000002, 0x54000040, 0xD50339BF)
    yield from (0x10000010 + n * 32 for n in (3, 5, 6))
    yield from (op + c for op in (0x540000C0, 0x54000040) for c in (0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13))
    yield from (0xB50000A2, 0xAA1003E0, 0x1400000B, 0xD2800810, 0xBA000000, 0xBA020042, 0xFA513042, 0x54000043, 0xCB110042, 0xD1000610, 0xB5FFFF50)
    yield from (0x0E205A52, 0x0E31BA52, 0xD53B4210, 0xD53B4211, 0xD51B4210, 0xD51B4211, 0xD2BA0011, 0xD2F00010, 0xD2ABE010, 0xD2E87C10, 0x9E670214)
    yield from (three(0x9A804000, 16, 31, 16), three(0x9A806000, 16, 17, 16), three(0x9AC02800, 2, 0, 17), 0xAA1103E2, 0xAA1103E0)
    yield from (three(0x8B000000, 16, 16, 17), three(0x8B000000, 17, 16, 17))
    for r in R:
        yield from (three(op, r, r, 17) for op in (0xAB000000, 0xEB000000, 0xEA000000, 0xAA000000, 0xCA000000, 0xBA000000, 0xFA000000, 0x9B007C00, 0x9AC02000, 0x9AC02400, 0x9AC02800, 0x9AC02C00))
        yield from (three(op, r, r, 1) for op in (0x9AC02000, 0x9AC02400, 0x9AC02800))
        yield from (three(0xEB000000, 31, r, 17), three(0xEA000000, 31, r, r), three(0xAA000000, 17, 31, r), three(0x8B000000, 16, r, 16), three(0x8B000000, r, 16, 17), three(0x8B000000, r, r, 16))
        yield from (three(op, r, r, 0) + b * 1024 for op in (0xD3400000, 0x93400000) for b in (7, 15, 31, 63))
        yield from (three(0xB3401C00, r, 17, 0), three(0x9BC07C00, 17, 0, r), three(0x9B007C00, 0, 0, r), three(0x9AC00C00, 17, 0, r), three(0x9B008000, 2, 17, r), three(0x9AC00800, 16, 0, r), three(0x9B008000, 2, 16, r))
        yield from (three(0xDAC00000, 17, r, 0), three(0xDAC01000, r, 17, 0), three(0x9E670000, 18, r, 0), three(0x9E660000, r, 18, 0), three(0x93C0FC00, r, r, 16), 0xD61F0000 + r * 32)
        yield from (op + s * 2 ** 30 + 512 + r for op in (0x38400000, 0x38000000, 0x08DFFC00, 0x089FFC00) for s in W)
        yield from (op + s * 2 ** 30 + (r << 16) + 512 + r for op in (0x38E08000, 0x38E00000) for s in W); yield from (0x08E0FC00 + s * 2 ** 30 + 512 + r for s in W)
        for q in R:
            yield from (three(0xAA000000, r, 31, q), three(0x8B000000, r, q, 16), three(0xDAC01000, r, q, 0)); yield from (three(0x9A800000, r, q, r) + c * 4096 for c in (0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13))
        for x in X:
            yield from (three(0x9E670000, x, r, 0), three(0x1E260000, r, x, 0), three(0x9E660000, r, x, 0)); yield from (three(op + k, x, r, 0) for op in (0x9E220000,) for k in (0, 1 << 22)); yield from (three(0x9E380000 + k, r, x, 0) for k in (0, 1 << 22))
        yield from (three(0x9A802000, r, 16, r),)
    yield 0xF8400211
    yield from (three(0x9A800400, 17, 31, 31) + c * 4096 for c in (0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13)); yield from (0xD3400011 + b * 1024 for b in (7, 15, 31, 63)); yield from (three(0xEB000000, 31, 0, 17),)
    yield from (0x3CC00200 + a * 4096 + t for a, t in ((0, 16), (16, 17), (0, 18), (16, 19))); yield from (0x3C800210, 0x3C810211); yield from (three(0x6EE08C00, 16, 16, 18), three(0x6EE08C00, 17, 17, 19))
    yield from (three(op, 16, n, 0) for op in (0x4E183C00, 0x4E083C00) for n in (16, 17)); yield from (three(0x4E080400, t, x, 0) for t in (16, 17) for x in X)
    for x in X:
        for k in (0, 1 << 22):
            yield three(0x1E202000 + k, 0, x, 20)
            for y in X:
                yield from (three(op + k, x, x, y) for op in (0x1E202800, 0x1E203800, 0x1E200800, 0x1E201800)); yield from (three(op + k, x, y, 0) for op in (0x1E21C000, 0x1E244000, 0x1E254000, 0x1E24C000, 0x1E25C000))
                yield three(0x1E202000 + k, 0, x, y)
                for z in X: yield three(0x1F000000 + k, z, x, y) + z * 1024
        for y in X: yield from (three(0x1E624000, x, y, 0), three(0x1E22C000, x, y, 0))


GIVEN = frozenset(_given())


# What each function of runtime/words gives, by its specs: the bits that its arguments don't choose, and those bits' value.
RUNTIME = ((0xFFC00000, 0x91000000), (0xFFC00000, 0xD1000000), (0xFFE0FC00, 0x8B000000), (0xFFE0FC00, 0xCB000000), (0xFFE0FC1F, 0xEB00001F),
           (0xFFE0FC00, 0x9AC00800), (0xFFE0FC00, 0x9B007C00), (0xFFFFFC00, 0x12001C00), (0xFFFFFC00, 0x927CEC00), (0xFFE0FFE0, 0xAA0003E0),
           (0xFFE0FFE0, 0x2A0003E0), (0xFF800000, 0xD2800000), (0xFF800000, 0xF2800000), (0xFFC00000, 0xF9000000), (0xFFC00000, 0xF9400000),
           (0xFFE00C00, 0xF8400400), (0xFFE00C00, 0xF8000C00), (0xFFE00C00, 0xF8400000), (0xFFE0FC00, 0xF8606800), (0xFC000000, 0x14000000),
           (0xFC000000, 0x94000000), (0xFF000010, 0x54000000), (0xFF000000, 0xB4000000), (0xFF000000, 0xB5000000), (0x9F000000, 0x10000000),
           (0x9F000000, 0x90000000), (0xFFFFFC1F, 0xD63F0000), (0xFFFFFC1F, 0xD61F0000), (0xFFFFFFFF, 0xD65F03C0), (0xFFFFFFFF, 0xD4200000),
           (0xFFFFFFFF, 0), *((0xFFC00000, op) for op in (0xA9000000, 0xA9400000, 0xA9800000, 0xA8C00000, 0xAD000000, 0xAD400000)))


def runtime(w):
    """Can a function of runtime/words give this word? The runtime writes each of its words by one of them."""
    return any(w & mask == value for mask, value in RUNTIME)


def given(w):
    """Is this one of the proved encoder's words? Those with a constant or an offset are told by their fields."""
    if w in GIVEN: return True
    # A jump within a function.
    if w >> 26 == 0x14000000 >> 26: return True
    d, n = at(w, 0, 5), at(w, 5, 5)
    if w >> 21 in (0xD2800000 >> 21, 0x92800000 >> 21, *(0xF2800000 + (p << 21) >> 21 for p in range(1, 4))): return d < 18
    # `sum_words`. It writes no `SUB` of 0.
    if w >> 22 in (0x91000000 >> 22, 0xD1000000 >> 22): return d < 17 and n < 16 and (w >> 30 & 1 == 0 or at(w, 10, 12) > 0)
    if w & 0x3FE00C00 in (0x38400000, 0x38000000): return n < 16 and (d < 16 or d == 17 and w >> 21 == 0xF8400000 >> 21)
    # The first of two has offsets below 240, and the second has 16 more.
    if w & 0xFFE00C00 in (0x3CC00000, 0x3C800000):
        return n < 16 and 16 <= d < (20 if w >> 22 & 1 else 18) and at(w, 12, 9) not in (range(256, 272) if d % 2 else range(240, 256))
    return False
