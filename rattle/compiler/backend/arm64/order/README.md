# The order in which threads see a table (M7.4)

A word of a table is filled once, before the table is shared, and never changes again. The runtime and compiled code read
it with a plain load. This crate proves that such a load gives the filled word, on any run that ARM64's rules for memory
allow. It holds for all code at once: no routine has a proof of its own here.

## How

- **`specs/Graph.antt` is the model, and is trusted.** A run is a list of loads and stores, with what each load read.
  `Ob` is what all threads agree comes before what. Each rule is quoted from Arm's own model, `aarch64.cat` and
  `aarch64hwreqs.cat`, at a fixed revision.
- **One order.** If `Ob` has no cycle, all the loads and stores have places in one order that keeps to it (`Places`).
- **One sequence of states.** If only LDADDAL, SWPAL and CASAL write a word once threads run, each load of it reads the latest
  store before its place, and a swap acts at one point (`Order`). So the tables go through one sequence of states, as
  `refinement/function/src/Cache.antt` says of x86 (`Sequence`).
- **The result** is `are_shared` in `Shared`. Its field `fixed` says: if a word was filled when a thread made an access,
  and that access is ordered before a later load, then the load gives the filled word. An access is ordered so if it is
  - LDAR, which the encoder in `over/` uses for a word that others may be filling,
  - LDADDAL, SWPAL or CASAL, or
  - LDR with a `dmb ish` after it, which our own encoder uses.
- **The compiler's tables fit.** `changes_by_exchange` in `Tables` shows that an exchange that keeps to upstream's rule for one,
  `Exchanges` in `abi/tables/runtime/src/Meaning.antt`, makes the change that `are_shared` asks of a swap.
- **It isn't about nothing.** `Example` has a run where one thread fills a word and shares it, and another finds it. The
  model allows it, and forbids the same run with the old value. With LDR for LDAR and no fence, it allows the old value.

## Data outside the tables, and words

`lemmas/Plain.antt` is about data that any instruction may write. If one thread stores it and then a sign with STLR or a
swap, and another finds that sign with LDAR or a swap, the second gets that data or something newer. The same is so of
what a thread stored before it started another. `Example.antt` has a run that goes wrong with STR for the STLR, and one
with LDR for the LDAR.

`lemmas/Words.antt` says which events an instruction word makes, by the ARM64 model's own decoder. The proofs above don't
use it yet: they take a run's events as given. Joining the threads will.

This replaces the rules in three older folders under `tools/arm64-port`: `M7-arm-ob`, `M7-rmw-sync` and, for its rules
only, `M7-arm-events`.

## What is still open

- **It isn't joined to `arm64_implements`.** `are_shared` takes as given that each swap keeps to the protocol. The proofs
  about code show that for one thread, whatever others do to the tables by the same rules. Putting the threads
  together is `refinement/threads` for x86, which has x86's store buffers built in, and nothing does it for ARM64.
- **Open point "loads after an access that orders".** `are_shared` takes as given that compiled code loads a fixed word
  only after an acquire, a swap or a fence that comes after the table was shared. No theorem says that of the words that
  the compiler writes. What speaks for it is how upstream's language is defined: there, what a thread knows of the
  tables changes only at an atomic access. The exception is `by_finding` in
  `refinement/function/src/Simulation.antt`, which lets it change with no instruction, where MIR turns an address into
  a pointer. To close the point, show that such an address came by an access that orders. Whoever joins the threads has
  to do that.
- **How a thread starts.** `starts` in `Graph` orders what a thread did before it started another. It isn't a rule of
  Arm's but a promise by the system, and it asks for nothing unless a run says that a thread was started.
- The model has no LDXR or STXR, no DMB of other kinds, no access of two sizes to one word that is still changing, and no
  LDADDAL or SWPAL whose result goes to XZR, which isn't an acquire. Neither encoder writes those.

## Checking it

`../prove.py` proves the crate. `ANTT=... tests/check.py` checks its files with AnTT alone, sees 29 wrong variants
refused, and runs `tests/litmus.c` on this Mac: two threads against each other, for each rule that `../README.md` didn't
already assume. No forbidden result was seen in 49 million tries of each on an Apple M3 Pro. Without the rule, the result
does show: 103 times with CASL for CASAL, and twice with LDR for LDAR. That agrees with the rules, but can't prove them.
