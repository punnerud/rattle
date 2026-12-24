# Reading back the Darwin helper frame

**Not checked today:** clang's helper has another layout, and [M7-validate](../M7-validate/) then assumes the full helper
contract.


This optional extension of [StartupLive](../M7-startup-live) materializes
the helper's six register pairs as twelve little-endian stores in the
byte memory used by the signed launch. Run in a retained portable project
with StartupData, StartupMemory, Preserve and Launch.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --negative
```

The driver checks a temporary copy of the project. Stage with
`saves.stage(src, lib, top)` after `live.stage`. In the native typed
proof, add `saves.TYPED_IMPORTS` in the header and append `saves.typed()`
after the live declarations.

## Proof path

* [StartupSaves.antt](StartupSaves.antt) uses the linked helper words
  from StartupPrefix. `pairs` checks all six STP instructions, their
  corresponding LDPs in reverse order, both register fields, SP as the
  base and each pair's byte offset. The first pair starts at incoming
  SP minus 320, above 64 bytes of temporary storage. The last pair
  ends immediately below the outer wrapper's 224-byte save area.
* `pushed` applies DarwinMemory stores to the incoming byte function.
  This represents the state after the helper prologue by initializing
  only its save range before the loader overlay. `lower` proves the
  addresses below that range are unchanged, and `entered` carries the
  same input pointers, measured strings and policy into the new plan.
  `Clear` requires all input strings and pointer tables below both C
  frames. The previously checked allocation ordering is unchanged.
* `retained` shows the loader overlay, ordered copy loops, bounds and
  thread setting preserve the saved bytes. `decoded` reads them at the
  actual helper SP plus each aligned offset. `restored` identifies the
  return PC and the entire reloaded register bank with the slot model.
  `callee-saved` recovers X19 through X30 and SP from the helper's entry.
* [SaveLaunch.antt](SaveLaunch.antt) composes the reloaded X0/X1 and
  register bank with the actual signed entry and proves that the outer
  frame and application writes also leave the save area intact.
  `concrete-saves` uses the same byte memory for the physical reload
  and the modeled post-helper RAM. [TypedSaves.antt](TypedSaves.antt)
  transfers Checked to this status in the native replay.

## Remaining assumption

For an external return snapshot, `Foreign` requires byte equality with
the modeled RAM only over the 96 saved bytes. The general theorem uses
the snapshot only for the reloads. External scratch writes outside that
region do not enter the projected application memory. The OS, ABI and
specialized instruction-model assumptions of StartupLive still apply.
This certificate does not prove that an arbitrary foreign routine
satisfies the frame condition.

[Cases.antt](Cases.antt) allows a scratch store immediately below the
saved range. Overwriting the saved X30 with zero provably makes the
helper return to zero and contradicts the frame condition. The six
negative controls include a shifted slot, wrong PC, wrong X23, two
out-of-contract writes and a wrong post-call link value.

## Bound images

`clear-pre p m clear` carries the input separation proof to a replacement
prior byte function. The caller separately proves the corresponding
World, for example with the loader's resolved import table. For every
address below the slid settings base, `save-lower-post` proves that
the byte after execution still equals the original loaded byte before
the helper saves. This covers pointer tables placed in that interval
without assuming what any target address contains. A seventh negative
control tries to extend this result to the first settings byte.
