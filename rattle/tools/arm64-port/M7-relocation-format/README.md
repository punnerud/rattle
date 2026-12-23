# ARM64 relocation field format

Run from this directory with `rustc` on PATH and `ANTT` pointing to
the built checker.

```sh
python3 -B check.py --mutations
python3 -B check.py --driver /path/to/entry.build/prove/work/driver.rto
```

[RelocationField.antt](../../../compiler/backend/object/specs/Formats/RelocationField.antt)
stops at tag 7. The current [object codec](../../../compiler/backend/object/src/relocation.rt)
also emits the following fields.

| Tag | Field | Payload after the tag |
| --- | --- | --- |
| 8 | Branch26 | empty |
| 9 | Cond19 | empty |
| 10 | AdrpAdd | empty |
| 11 | AdrpLdr | empty |
| 12 | MovWide | empty |
| 13 | Abs64 | empty |
| 14 | Branch26OrStub | little-endian u32 gap |
| 15 | Cond19OrStub | little-endian u32 gap |
| 16 | NearWord | empty |

The isolated project stages the compiler's own format table twice: once with
only the eight fields that upstream has, and once whole. [Field.antt](Field.antt) uses the upstream `one_of`
and `little_endian` combinators. It shows that the original decoder rejects
8, both tables read 0 through 7 identically on encoded inputs, and all
17 extended cases return the expected constructor and leave an arbitrary
suffix intact. This covers every representable register byte and gap.
An empty input, tags ≥17 and incomplete payloads are rejected.

[Examples.antt](Examples.antt) uses the upstream symbol and relocation
decoder bodies with local types. It reads two adjacent Branch26 relocations
in order, targeting runtime Overflow and function ID `0x68a62f71cc98fb21`.
The optional driver check locates their unique 21-byte sequence. In the
entry fixture it began at file offset 434. Locating those bytes alone
does not prove their position in the RTO grammar. The mutation tests
swap tags 8 and 9, shorten a stub gap, and change the runtime target.

[codec.py](codec.py) extracts the actual integer, item ID, field, symbol,
marker, runtime and relocation Encode implementations from the checkout.
It strips ghost declarations and compiles the methods as Rust with
[local buffer adapters](Harness.rs) and an item ID represented by its bits.
The probe checks exact output, suffix preservation and every proper prefix
for each tested input. It covers all 256 register values, seven gaps per
stub field, all 239 invalid tag bytes and both complete example relocations.

The formal result concerns the extended wire format. Agreement with the
source implementation is tested. The checks assume faithful extraction,
the local data representations, Rust execution and AnTT's native primitives.
They leave the compiler, its generated types and original proof path
unchanged. The validity of patched instructions and linked addresses is
outside this check.
