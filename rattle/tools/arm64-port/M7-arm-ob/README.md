# M7.4 · Ordered-before for the Quick atomic instructions

**Replaced by [`compiler/backend/arm64/order`](../../../compiler/backend/arm64/order/README.md).** Its rules are Arm's own, each quoted, and it
also covers `dmb ish`, thread start and what a run must be at all. It
has the message from STLR to LDAR for data that any instruction may
write, and shows runs that go wrong without either. New proofs should
use that one. What stays only here is `adjacent`, that an RMW's version
is exactly one more than the version it read, and `view_bound`, which
joins the graph to the views of M7-rmw-sync. No proof outside these folders needs
them, but M7-arm-events still imports this folder, so don't delete it.

Run `ANTT=/absolute/path/to/antt python3 -B check.py`. The checker uses one
worker. It checks the [model](src/Lib.antt) and twelve independent mutations.
No compiler build, hardware probe or herd7 installation is required.

## What changes

[M7-rmw-sync](../M7-rmw-sync/) models the information transferred when
a release hands off to an acquire. Here the lower bound on a later payload
read follows from a cycle argument on events. The caller supplies an
execution candidate, including which writes the reads actually observed.
There is no premise that an acquire took the maximum of two views, or
that all reads after it are fresh.

`visible` derives this lower bound for any finite number of intervening
external RMW handoffs. If the payload read took an earlier modification,
from-read would lead back to the publisher. The resulting cycle contradicts
external visibility. `unique` identifies the exact write when it is the last
one and has a unique coherence index. `transferred` applies this derivation
to each contributor and uses the algebraic upper bound of the prior model's
pointwise maximum. It proves a lower bound for the actual observed version.
It permits later modifications and gives no cross-location snapshot.

`forward` handles the two synchronization objects in the previous native
probe. The first worker increments the counter. The second worker reads
that modification with LDADDAL, then writes a distinct flag. The receiving
thread reads that flag through LDAR or an acquiring read of CASALB.
A failed CAS has a read event without an outgoing write. Successful RMW
intermediates must have both phases of the same dynamic instruction.
The fixed instruction words come from [M7-atomic](../M7-atomic/) and
[M7-fetch-add](../M7-fetch-add/). Their correspondence to a particular
object is checked separately in the [native probe](../M7-rmw-sync/check.py).

## Relation to the Arm model

The reference is the Arm application-level model distributed with
herdtools7 at revision `8676ae7090f2faa6bf01e6900ad71d2fc31c65a4`.
The AnTT definitions implement selected clauses for explicit memory events.

| AnTT | Reference |
| --- | --- |
| `Rf`, `Co`, `Fr` | A read selects one write. Versions order writes per location. From-read uses the selected write and a later write. [Coherence-after](https://github.com/herd/herdtools7/blob/8676ae7090f2faa6bf01e6900ad71d2fc31c65a4/herd/libdir/cos.cat#L10) |
| `rfe`, `fre`, `coherence` | [External observation](https://github.com/herd/herdtools7/blob/8676ae7090f2faa6bf01e6900ad71d2fc31c65a4/herd/libdir/aarch64.cat#L101-L103) |
| `aob`, `prior`, `later` | [RMW phases and two acquire/release ordering clauses](https://github.com/herd/herdtools7/blob/8676ae7090f2faa6bf01e6900ad71d2fc31c65a4/herd/libdir/aarch64hwreqs.cat#L122-L138) |
| `path`, `External` | [Transitive ordered-before and irreflexivity](https://github.com/herd/herdtools7/blob/8676ae7090f2faa6bf01e6900ad71d2fc31c65a4/herd/libdir/aarch64.cat#L148-L161) |
| `Atomicity` | [Restriction on intermediate writes](https://github.com/herd/herdtools7/blob/8676ae7090f2faa6bf01e6900ad71d2fc31c65a4/herd/libdir/aarch64.cat#L176-L177) |

`not_later` rules out a future external RMW source by a cycle through
reads-from, atomic order and coherence. `total_source` adds unique versions
per location to obtain strict order. `adjacent` derives the immediate
predecessor property with dense versions when all potentially intervening
writes are external to the RMW. The atomicity axiom is applied only after
ruling out **any** internal witness to the exception. The proof makes no
adjacency claim for the general internal-intervener case.

## Positive and negative checks

The five-event message-passing graph includes initialization, the payload
store, STLR, LDAR and a relaxed payload read. `admitted_mp` proves that the
fresh graph is acyclic. `forbidden_mp` derives a cycle for the stale graph.
Replacing STLR with STR or LDAR with LDR separately admits the stale graph
in this projection. Each witness uses an explicit topological numbering
proved increasing by induction on every derived ordered-before path.
The mutations check source identity, coherence direction, ordering edges,
adjacency, the weakened instructions and an invalid claim of exact equality.

## Remaining assumptions

The graph is supplied with accurate per-thread dynamic instruction slots,
read/write phases, exact reads-from identities and per-location coherence
versions. Locations encode one width and do not overlap. Accesses are
aligned, single-copy atomic, explicit operations on coherent normal memory.
An RMW pair has exactly one read and one write of the same instruction.
The opcode classification is for the four selected words, including
LDADDAL with a real destination register. The concrete litmus uses a
separate initialization thread. The transfer results require external
reads-from and an external payload from-read if the observation is stale.

The Arm axioms and mapping from the reference clauses to the projection
remain trusted. There is no checked translation of CAT or of hardware
executions. The fragment omits most other edges and consistency checks.
An acyclic witness here alone cannot establish that a full Arm execution
is possible. The proofs also leave open instruction generation from MIR,
internal forwarding, mixed-size accesses, address translation, exceptions,
compiler reordering and progress.
