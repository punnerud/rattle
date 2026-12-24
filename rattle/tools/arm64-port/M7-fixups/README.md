# M7.5 — Darwin pointer rebases

Run `ANTT=/absolute/path/to/antt python3 -B check.py /path/to/trace/p`
on the signed M7-execution executable on macOS with Xcode tools installed.
No rebuild is required.

Rattle's [rebase_opcodes](../../../compiler/backend/macho/src/executable.rt)
emits LC_DYLD_INFO_ONLY. The reader handles the pointer type, segment
selection, ULEB address increments, immediate and ULEB run lengths, DONE
and its padding. It checks the signature, initial and maximum protections,
file ranges, ordered disjoint pointer slots, and targets within file-backed
text or within the mapped `__DATA` segment, whose variables needn't have
bytes in the file. It requires the child and caller targets and compares every
(slot, target) pair with Apple's `xcrun dyld_info -fixups`.
The retained signed trace contained 380 constant-data rebases and two
writable-data rebases to the child and caller.

AnTT checks a general theorem and a specialization per decoded slot.
For each nonnegative eight-byte aligned slide that keeps the containing
file-backed segment within 64 bits, the theorem establishes that the slot
maps from its file position, remains aligned, starts after file-backed
text and fits all eight bytes. Adding the slide to the original pointer
modulo 2^64 gives the same address as translating its text-relative offset,
strictly below the slid text end. Targets may be unaligned, as strings are.
A pointer to a variable has the same theorem against the bounds of `__DATA`
(`SafeData`), for slides that also keep the end of that segment within 64 bits.
`pointer-end` below is the mapped end of `__DATA`.
The negative tests cover malformed streams and changes to the slot,
target bound, run count and file position.

The proof takes segment metadata, decoded runs and little-endian pointer
values from Python as inputs. The Apple tool comparison tests this
extraction. The model does not verify the opcode parser or the actual dyld implementation. External symbol bindings, chained fixups,
other segment layouts and targets outside text and `__DATA` are outside this check.

## Reading the two adjusted entries

Generate a standalone module with
`(src / "Entries.antt").write_text(fixup_facts.fixup_source(data))`.
Use the same signed executable bytes as the instruction projection, with
DarwinMemory and DarwinFrame mounted. The helper extracts and checks the
two __DATA entries. Signature and dyld_info checks belong to the driver.

`adjust` reads eight little-endian bytes, adds the slide modulo 2^64 and
writes eight bytes through DarwinMemory. Given an original pointer load,
`write-run` lifts a slot certificate to a readback equality and preserves
every byte in file-backed text and every byte above the slot. The driver
instantiates the slot certificates for all decoded pointers.

For any background byte memory m, `fixed-entries m z` installs the two
original words in their slid slots and applies both adjustments in order.
The pair proof shows the first store preserves the second input and the
second store preserves the first result. Given `pointer-end + z ≤ 2 ^ 64`
and `z % 8 ≡ 0`, the exported lemmas establish these eight-byte loads.

| Lemma | Slot | Loaded PC |
| --- | --- | --- |
| child-pointer | 0x100028000 + z | 0x100004010 + z |
| caller-pointer | 0x100028010 + z | 0x100004070 + z |

The consumer test imports both lemmas. Mutations substitute a different
valid text target, swap a claimed PC and reapply a slide. The pair starts
with arbitrary surrounding memory and models these two final data writes.
It does not replay all earlier constant-data writes or external bindings.

## Whole-stream proof

`fixup_facts.stream_source(data)` extends the same module with the complete
ordered list extracted from this executable. The standalone driver uses
this version. The smaller `fixup_source` remains available for consumers
that only need the two entry words.

`in-order` checks eight-byte alignment, disjoint ascending slots and bounds
by reduction in AnTT. The fixture has 380 constant-data pointers followed
by the two entry slots. The induction works for any such ordered list.

* `initialize` writes original targets at their slid locations in arbitrary
  background memory. It establishes the initial word at every location.
* `later` shows that each write leaves the remaining inputs intact.
  `stable` shows that all later writes preserve each completed readback.
  `replay` composes both facts for read-modify-write operations in order.
* `complete` establishes the final value of every pointer in one memory
  for every slide that keeps the data range representable. `text-intact`
  preserves every byte below slid __DATA_CONST through both passes.
* `final-pointers` extracts both function addresses from the final state.
  `entry-agreement` equates these reads with the existing two-entry model
  for eight-byte aligned slides.

The whole-stream negative tests reject duplicate slots, reversed slots,
a constant-data write after an entry and a replay that uses raw targets.
The extraction boundary above still applies. Initializing projected words
does not prove the mapping of all other file bytes.
