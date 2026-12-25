# M7.4 · 32-bit atomic fetch-add

Run on Apple Silicon from this directory with the native checker.

```sh
export ANTT=/absolute/path/to/antt
python3 -B check.py
python3 -B check.py /path/to/quick.o
```

The second form also checks the unstripped object produced by
`python3 -B ../M5-quick/compare-std.py "$RATTLE_BIN" --atomic`.
The object must contain the seven-word `atomic::add` leaf from
[atomic.rt](../M5-quick/atomic.rt). The checker extracts its bytes and
requires AnTT to accept all seven words before running them. It does not
link the supplied object. The leaf is position independent and uses X0
for the counter address and return value. The native test copies only that
leaf into a new executable built by Clang.

## Proof

The [model](src/Lib.antt) uses the existing little-endian
[byte memory](../M7-memory/). In this leaf, MOVZ supplies 1 in X6,
LDADDAL W6,W16,[X0] adds it modulo 2³² and returns the previous word in
W16. MOV W6,W16 zero-extends it. The remaining moves and extraction deliver
that value in X0. This is the width-32 path in
[locked and put_back](../../../compiler/backend/arm64/assembler/src/machine.rt).
`bridge` relates the instruction's size field and immediate to one abstract
update. `issued` gives both the returned word and new memory value after
any number of preceding increments.

For any valid initial byte memory and finite sequence of increments on the
same address, `serial` proves the final value modulo 2³² and preservation
of every byte outside those four bytes. `distinct` proves that two calls
less than 2³² positions apart return different values. `repeats` proves
that an entire cycle repeats a value. Starting at 0xffffffff, one call and
two workers with 10,000 calls each leave 20,000, as stated in `fixture`.

The model assumes aligned, writable normal memory without address wrap,
a single modification order of indivisible updates to this counter, and
no other writers. The result applies to completed calls. It makes no
progress claim. The AArch64 instruction semantics, mapping of the fixed
register moves, ABI, object extraction and the host linker are trusted.
The acquire and release bits are checked. General ARM weak memory ordering,
the compiler lowering for arbitrary programs and the thread scheduler
remain outside this proof.

## Checks

Nine mutations change ordering, the returned value, store width, addend,
operand extraction, uniqueness bound or fixture count. The object path
also flips one bit in each instruction independently. A native pthread
probe checks 40,001 increments. It verifies the initial wrap, the final
counts and untouched neighboring words. Two workers must return every
value in a 20,000-value range exactly once, both from zero and across
the wrap boundary.
