# M7.4 · Synchronization through atomic read-modify-write operations

**Replaced by [`compiler/backend/arm64/order`](../../../compiler/backend/arm64/order/README.md).** This model takes as given that an acquire
receives what a release had seen. There it follows from Arm's rules.
What stays only here is `correspondence`, that a run of 32-bit
increments gives the values that the byte model has, and the native
test of a relay through two flags. M7-arm-ob still imports this folder.

Run from this directory with AnTT. On Apple Silicon the second command
adds an instruction check and a two-producer test with Apple Clang.

```sh
export ANTT=/absolute/path/to/antt
python3 -B check.py
python3 -B check.py /path/to/quick.o
```

Use the unstripped object from
`python3 -B ../M5-quick/compare-std.py "$RATTLE_BIN" --atomic`.
The checker extracts the atomic instructions at fixed offsets in
`atomic::publish`, `atomic::observe`, `atomic::add` and `atomic::attempt`.
AnTT compares them to the STLR, LDAR, LDADDAL and CASALB words in the
[atomic](../M7-atomic/) and [fetch-add](../M7-fetch-add/) models.
The native test places just those checked instructions in C ABI wrappers.
For CASALB the wrapper exposes the previous byte from W16. The original
Quick function tests that byte for equality and returns a boolean.

## What follows from the model

The [relay proof](../M7-order/) uses ranks for ordering edges. This
[model](src/Lib.antt) tracks which versions of other locations a thread
can still read. A view maps each payload location to a lower bound on
its coherence index. A release attaches the writer's view to the new
modification. An acquire takes the pointwise maximum of its local view and
the stamp on the particular modification it reads.

- `history` and `correspondence` relate arbitrary finite runs of the
  32-bit increment to the byte model. Modification indices keep advancing
  even when returned values wrap. `contributor` and `upper` bound each
  location independently. The accumulated view is exactly the pointwise
  maximum of the initial stamp and every participant's incoming view.
- `latest` proves an exact version only if that writer's payload version is
  still the last one. A later version is permitted. Equal flag values alone
  give no guarantee, as `same_flag` shows with two different release stores.
- `cas_hit` relates the successful byte CAS to the actual byte model and
  creates a release stamp. `cas_miss` imports the observed stamp but leaves
  both the byte memory and the modification unchanged. `relay` and
  `relay_cas` propagate earlier RMW participants' payload bounds through
  a separate 64-bit flag or a successful byte CAS read by a failed CAS.

Ten proof mutations weaken synchronization, introduce an extra modification,
change the counter transition or break the visibility assumptions. Four
additional mutations corrupt the extracted instruction words. The native
probe runs 128 trials. Each producer writes its own relaxed payload, then
increments a shared counter. The second producer publishes to two separate
flags. The consumer checks both payloads before joining either thread.
Each trial uses exactly one acquire path, alternating LDAR and failed CASALB.

## Assumptions

Each synchronization object has its own ordered sequence of modifications,
one width and a distinct, valid, naturally aligned address in coherent normal
memory. Each increment reads the preceding modification in that sequence.
The version selected by a consumer is an input to the proof. For example,
the failed CAS in `via_cas` reads the successful CAS's exact modification.
A repeated byte value cannot establish that relationship.

The model assumes the release and acquire transfer rules above, program
order around those operations, untorn accesses, monotone local payload
views and a relaxed read between its view bound and the latest available
version. It omits mixed-size aliases, relaxed RMW release sequences,
compiler reordering, weak-memory execution graphs, speculative execution,
scheduler fairness and eventual progress. It gives no atomic snapshot
across locations. Hardware behavior and C/assembly interoperability are
tested here. Deriving the transfer rules from an Arm memory model remains
open.
