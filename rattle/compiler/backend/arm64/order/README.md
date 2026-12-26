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

## Stores that depend on loads

`depended` in `Graph` puts a load before a later store of its thread that depends on it. Nothing here uses it yet. The proof
that an ARM64 run gives what some run of upstream's machine gives will need it. Without it, two loads can explain each
other: `circle` in `Example` has two threads, each of which stores 1 if it loads 1, and both load 1. The model allowed
that until `depended` came in, and now forbids it (`never_from_nothing`). If one of the stores doesn't depend on the load, it is
allowed still.

The rules are lines 94 to 97 and 116 to 119 of `aarch64hwreqs.cat`, only for the stores in them, with the definitions in
`aarch64deps.cat`, lines 48 to 87, at the same revision. The proof needs each so that what a thread stores, where, and whether
it does so, never rests on a load that `Ob` leaves out:

| Rule | The store depends on the load by | Litmus test |
|---|---|---|
| `data` | what it stores | `LDR, data, STR` |
| `addr`, to a store | its address | `LDR, address, STR` |
| `ctrl; [Exp & W]` | a branch before it | `LDR, CBNZ, STR` and `LDR, CMP, B.EQ, STR` |
| `addr; [Exp & M]; po; [Exp & W]` | the address of an access before it | `LDR, address of LDR, STR` |
| the four with `pick-` | the same, through a choice such as CSEL | the four with `CSEL` |
| `lmrs` in `dtrm`, part of all these | a value kept on the stack | `LDR, STR and LDR of stack, STR` |

None of these tests saw the forbidden result, in 90 million tries of each on an Apple M3 Pro. They say little: the control without
a dependency never showed it either, though Arm allows it there. So they agree with the rule, and that is all.

**A dependency that isn't there makes the model too strong**, and one that is left out does no harm to it. So what a store
needs comes from what the ARM64 model says of each word, with no table of registers:

- **`lemmas/Feels.antt`:** a word's result feels a register or a flag if there are two states that differ only there and give two
  results. The word can't do that without reading it, so Arm counts it as a dependency too. XZR is never felt. What a word
  overwrites doesn't go on.
- **`lemmas/Needs.antt`:** `Needs` follows this from a load to a store, by the ways in the table. `acts_alike` shows that nothing is
  left out: if a thread runs the same words twice, and each load that a store needs gives the same, then the store does
  the same. There is a test for each way, and one where the store must not need the load (`overwritten_isn't_needed`).

`depends` in `Graph` is given with a run, and `ByWords` takes it from `Needs`: see [below](#from-a-run-of-the-model).

`lemmas/Turns.antt` is a first step to that: a thread's atomic accesses are in the common order as they are in the program, and a store
that comes after an acquire or a swap can't come before it there.

## Threads that take turns

`lemmas/Whole.antt` has the result for any words of memory, plain ones too: **a program that has no race when its threads take turns
does on ARM64 what it can do in turns.** There is one run in turns (`InTurns`), and

- each access in it is one that ARM64 made, and gives the same,
- each access that ARM64 made gets its turn, so no thread is starved,
- atomic accesses, and so system calls, come in ARM64's order,
- and if the run ends, memory ends the same (`ends_the_same`).

What has to hold is about turns only (`NoRaces`). The original asks the same of x86, but of the source: `ThreadsAreCorrect` in
`refinement/threads/src/Theorem.antt` takes `IsSafe source`, and a race stops MIR's machine with an outcome that isn't safe (`record_access` in
`logic/semantics/machine/src/History.antt`). The prover shows that of each program, and `threads_never_race` there says that
no two threads' next accesses then race, all along a run of its process. `never_race_in_turns` in
[`Safe.antt`](../theorems/lemmas/Safe.antt) joins the two: it takes a safe source, linked and started as the original asks, and gives `NoRaces` of
the words that run. `runs_in_turns` there has the whole way from a safe source to turns, with all that it takes in its statement. A stricter
wording was needed for it: a byte that one thread is about to read plainly may only be written by another's update, not by its STLR.

**Two gaps are left in that theorem, and they are premises there, not assumptions that we keep:**
- **`never_mixes`: atomics of different sizes on common bytes.** They count as a race in `order`, whoever writes. MIR's `conflict` in
  `logic/semantics/machine/src/History.antt` agrees but for two cases (`MayMix` in `refinement/threads/src/Mixing.antt`): two `SeqCst` updates, and a
  compare-exchange as the only one that may write. The theorem says nothing of a source that does either. All other pairs are
  proved to be on the same bytes, the runtime's own words among them: tables, slots and spare pages (`atomics_match`).
- **`to_system`: the way from the program's call to libSystem itself.** The theorem takes a program that maps pages, gives them back, waits, wakes or yields.
  It asks that the import's words reach the function with the same request, and that is still to be proved. One half is done:
  [`Moving.antt`](../theorems/lemmas/Moving.antt) takes what the processor does alone (`Runs`) to steps of the process. For `munmap`, the call also has to lie between two `DMB ISH`, which only
  `unmap_pages` does so far: a thread's end and a start that fails have the first alone.

It also takes that the threads have started (`IsSame`): all that will ever make an access are there at one point, and none is started
later. So that theorem, from a safe source, doesn't cover a program that starts a thread in the middle of its run. The next one does,
with `NoRaces` as a premise.

## Threads that a program starts

**The theorem** is `threads_in_turns` in [`Spawned.antt`](lemmas/Spawned.antt). It takes a run of words that Arm's rules allow, with an
end, in which threads are started as the run goes. It gives one run in turns of the code with gates: each access is made, a load gets
what the graph has for it, memory ends the same, and atomic accesses come in Arm's order.

**The code with gates** is only for the proof, and no program runs it. A started thread first loads a byte of its own, its gate, turn
after turn, until it finds something else than 0 there ([`Starting.antt`](lemmas/Starting.antt)). The parent's turn at the call that
starts it stores 1 there, atomically ([`Granting.antt`](lemmas/Granting.antt)); no byte of the program's is a gate, and no other turn
stores at one. [`Published.antt`](lemmas/Published.antt) shows that where a thread is past its gate, its parent's turns up to the call
were done before.

**The gates can be left out again** ([`Dropped.antt`](lemmas/Dropped.antt)). From turns of the code with the gates, leaving out the
turns that a thread takes at its gate gives turns of the code without gates. There each thread but the first has its turns after a turn
of a call that started it, a thread that has run finds what it found, and every byte of the program's is the same (`without_gates`). So
the code with the gates has no race if the code without them has none, in such turns, between two threads that are started
(`no_races_gated`). It takes that the gates are 0 at first.

**A call of `pthread_create` is two steps** ([`Calls.antt`](lemmas/Calls.antt)). The first is the call, which starts the thread where
the system answers 0; it touches no memory of the program. The second is one plain write of any 8 bytes, the new thread's ID, at the
address that the caller passed in X0, also where the start is refused. The system may write the ID at any time during the call, so the
new thread may not rely on it, and a program that reads it without an order of its own has a race. The call here is the one with no
attributes (X1 null), which the runtime makes; with attributes it would read them, and `no_attributes` rules that out.

**For the author of a program,** `NoRaces` of the code with gates means: there is no race when the threads take turns, where a new
thread does nothing before the call that starts it. What a thread stored plainly before the call, the new one may load plainly. What it
stores after the call needs an order of its own.

[`Handed.antt`](lemmas/Handed.antt) is a run that meets all that the theorem takes: the first thread stores a word with STR and starts
a thread, whose ID is written beside it, and the new thread's LDR gives that word (`child_reads`). With the store after the call the code with gates has a race between
the store and the load (`late_write_races` in [`Late.antt`](lemmas/Late.antt)).

**What the theorem takes, and who has to show it:**

| Premise | What it says | Who shows it |
|---|---|---|
| `IsRun`, `HasEvents`, `IsFormed`, `IsAllowed`, a `size` | the graph is that of a run of the words, the rules allow it, and it ends | this is the run that the theorem is about |
| `is_known`, `is_dependency` | whether an access, or a dependency, is there | as in `ByWords` |
| `barrier_at`, `is_form` in `FromRun` | the call that starts a thread is `DMB ISH` and `BL` | the words that the compiler writes. `darwin/lemmas/ThreadBarriers` shows them of `spawn_itself`, which isn't joined to a run yet |
| `child_begins` in `FromRun` | a started thread begins at `DMB ISH` | the same |
| `to_call`, `to_link` in `FromRun` | no jump leads in between those words | open, as for the calls which map and unmap pages: one premise, `ComesFrom` |
| `no_attributes` in `FromRun` | each call of `pthread_create` passes no attributes: X1 is null | the runtime's words (`start_pthread` in `pushed.rt` passes NULL, and darwin's `PthreadCreate` accepts nothing else), which aren't joined to a run yet |
| `never_first` in `FromRun` | no start gives the number of the first thread | an assumption about macOS |
| `all_started` | each thread but the first was started by a call of the run | an assumption about macOS and the program |
| `NoRaces`, `KeepsBarriers` | no race in turns, and the barrier of each CASAL | from a safe source, by the theorem below |

That no two calls give the same number follows from `HasEvents` (`one_call_per_number` in `GatedRun`), so it is taken there, and is
an assumption about macOS too.

### From a safe source, on macOS

**The theorem** is `source_theorem` in [`Sourced.antt`](../darwin/lemmas/Sourced.antt). It takes a safe source, linked and started as
the original asks, `IsDarwin`, and a run of the words that Arm's rules allow, with an end, in which calls of the program start
threads. It gives turns of the words as they lie, **without gates**, each thread after a call that started it, in which every load
gets what the run has for it and memory ends as the run's newest stores left it. The process of the source comes to where those turns
are, and no turns of that kind have a data race. Of the process it takes that the first thread's task is where the run begins
(`IsBegun`); the other threads have none before the calls that start them. No premise says `NoRaces` or `KeepsBarriers`, and none says what memory holds from
`parts.limit` on: the run is first moved to a graph in which those addresses are out of the way of the gates
([`Cleared.antt`](lemmas/Cleared.antt)). The order of the atomic accesses that `threads_in_turns` states is of the turns with gates
and isn't said of these.

**An assumption that is made openly: `StartsAsAsked`** ([`AskedStarts.antt`](../darwin/lemmas/AskedStarts.antt)). The thread that the run calls
`k` begins as `pthread_create` was asked to begin it: at the routine in X2, with the argument in X3, on a stack with room. It follows
from `HasThreads` and `IsDarwin` where the kernel started the threads with the registers that the run has for them
(`starts_as_the_kernel_gave` in [`Starting.antt`](../darwin/lemmas/Starting.antt)).

**What is met together by one program.** Every premise about the run of the words, and `StartsAsAsked`, by the program of
`Handed` ([`HandedStarts.antt`](../darwin/lemmas/HandedStarts.antt)). **No program is yet shown to meet every premise of
`source_theorem` at once:** what it takes of a source program that starts a thread, and of its process, is met by none.

**It doesn't yet cover a real program's started thread.** `source_theorem` speaks of a run only up to each thread's first call of
libSystem other than `mmap`, `munmap`, the futex and yield calls and `pthread_create`: at any other call the thread stops in the model.
A compiled program calls `sigaction` before `main`, and every thread that our runtime starts calls `pthread_self` and `pthread_detach`
before its function. So today it says something useful only of hand-written code that keeps to those calls, as in `Handed`, and no
compiled program's threads are covered. We read this off the code; no theorem states it.

**Not covered:**
- A run without an end, such as a server's. `runs_in_turns` in [`Safe.antt`](../theorems/lemmas/Safe.antt) covers those, on the premise
  that the events have an order (`ordered`), but it takes that no thread is started.
- A thread that isn't made by a call of the run, such as one that C code makes and that calls back into Rattle: `all_started` rules it out.
- A thread's end, and so a join.
- That the call that starts a thread has the form that `FromRun` asks in the words of a whole program.

**A pair isn't one atomic step.** The processor's model gives LDP and STP one access of 16 or 32 bytes, since it is of one thread. Here an access falls into
pieces, and only the bytes of one piece are single-copy atomic (`one_load`, `one_store` in `lemmas/OfRun.antt`). The run says which pieces a plain access
has, and other threads may come between them, here and in the original's process. Only LDAR, STLR and the updates have to be in one piece. `lemmas/Meets.antt` has
an LDP of two.

Only runs that threads can really have count (`can` in `Threads`). How each step falls into accesses is given for the one run on ARM64, so
in a run that comes to other steps the pieces may not fit. Then `Stepped` says something of no thread, and no race there is asked about.

`Drawn` goes from Arm's rules to what the proof for threads asks (`IsKept` in `Weak`). `IsDrawn` says which events each access has, and nothing
of their order. These rules are used, at the revision above:

| Rule | Where | Needed so that | Litmus test |
|---|---|---|---|
| `Exp-obs; sca-class?` | aarch64.cat 149 | an access has one place, though it is several bytes | none yet |
| `lmws` | hwreqs 167, deps 54 | a load isn't told of its thread's later store by an update that changes nothing | none yet |
| `[Exp & W & L]` after all before it | hwreqs 138 | a store that others wait for comes last | `STR, STLR, LDAR, then LDR` |
| `[Exp & R & A]` before all after it | hwreqs 137 | a load that finds such a store comes first | `share, LDAR, then LDR` |
| `amo` before all after it | hwreqs 135 | an update does both | `CASAL, then LDR`, and the same with SWPAL and LDADDAL |
| `[Exp & W & L]; po; [Exp & R & A]` | hwreqs 136 | a thread's atomics keep their order | `STLR, then LDAR` |
| `dmb.ld` | hwreqs 133 | loads before a CASAL that fails come before later stores | `LDR, failed CASAL, DMB, STR`, but see below |
| `dmb.full` | hwreqs 129 | a system call that stores a word of the system, such as an unmapping, keeps its place among the thread's accesses | `STR, DMB ISH, then LDR` |
| `dob`, `pob` | hwreqs 94 to 97, 116 to 119 | a store never rests on a load that comes later | the table above |

It isn't about nothing: all its premises, `NoRaces` among them, hold of the small run in `Passing`, where one thread hands a value to another as a system call does,
with a plain store between two barriers, and the other finds it with LDAR and stores it with STLR. They hold of the two threads in `Both` too, whose
words are ARM64's. Both show `NoRaces` of the program itself.

**The premises of `Safe.antt` can be met together**: [`Turns.antt`](../darwin/lemmas/Turns.antt) meets all of them at once for the Table program
with one thread. It asks `may_call` to say yes everywhere, has no stand-ins and a kernel without threads, and says nothing of which steps thread 0
takes. **With two threads it isn't shown.** The original has no concrete program with two threads that meets its own threads theorem.
- `IsLinked` asks that the source's target is x86-64 (`is_x86`). It is about layouts, and our generator's theorem is for that target too.

**Why `is_image` and `asks` can hold on macOS.** [`Chosen.antt`](../darwin/lemmas/Chosen.antt) proves it for the kernel in `System.antt`, whose functions are
outside the image (`AreOutside`). For macOS itself that is where `dyld` puts libSystem.
- `word_at` is for the theorem's user to choose: the image's words, and 0 at every address where the image has none. So `is_image` holds. That
  these are the words that run is in the original's own premises: code is loaded and can't be written (`code_is_fixed`).
- A program on macOS asks the system by a jump to one of libSystem's functions (`serves` in `IsDarwin`), and these are outside the image
  (`AreOutside`). There `word_at` is 0, which `decode` has no instruction for. Inside the image that kernel serves only the two traps, a word of
  zeros and `BRK #1`, and `decode` has neither. So no word of the model asks for a service.

**So a thread is followed only up to its next jump into libSystem, unless it is to map, unmap, wait, wake, yield or start a thread.** A run has only
words of the model and these calls (`is_known` in `OfRun`). At another call it may stop, but nothing here goes on after it, such as `write`.

**A wait, a wake and a yield touch no memory of the program and order nothing here** (`call_of_others` in `Calls`). The original's machine lets a wait
come back at any time, whatever the word holds (`skips_sleep`), and a waiting thread of ours always does that. So we needn't say what the kernel
read, and assume nothing of the order between a wake and the thread that it wakes. The lock's own atomics have to give that order, as they do for a
wait that comes back for no reason. What we do assume is that the call changes no byte that the program uses, and that it comes back as C says, with
anything in X0. Nothing here says that a sleeping thread is ever woken: the theorem is about races, not about getting on.

**A system call needs a full barrier between it and each other access of its thread** (`Walled` in `Drawn`), as it's neither LDAR, STLR nor a swap. With one before it only, a
word that it stores could still land after a later load of the same thread. The one before is a `DMB ISH` of ours. The one after is a
`DMB ISH` too, or else an assumption about macOS. That the call's own work lies between the two, for every other thread too, is an
assumption about macOS in both cases. A call that maps or unmaps a page is two steps, and those are ordered by `in_the_call`.

**A CASAL that fails isn't a release.** Without a barrier, `LDR; CASAL; STR` leaves the load and the last store unordered if the CASAL stores
nothing. `Failing` has a run with a wrong end that the rules allow, and forbid with `DMB ISHLD` after the CASAL. This is a gap by Arm's
rules, and we haven't seen it happen: `control: LDR, failed CASAL, STR` in `tests/litmus.c` never had the bad end, in 98 million tries on an
Apple M1 and 49 million on an M3 Pro. That proves nothing, as plain `LDR; STR` never had it either, and Arm allows both.

**So `DMB ISHLD` is the word right after every CASAL, whether or not it stores.** We first had it only where the CASAL fails, after a comparison and
a B.EQ. That is right for each of the generators' forms by itself, but we found no condition on one word that gives it. The best we had was that X17,
which has the expected value, and X0 agree when a B.EQ skips the barrier. This program keeps to that in every run in turns, and still goes wrong on
ARM64. All words start as 0, and the first thread's comparison is with an X17 that isn't what the CASAL gave:

```
thread 1                                  thread 2
X0  := load A                             compare-exchange of B, 0 to 6
X17 := 0                                  if it stored: r := load C
CASAL of B, expects X0, stores 9              if r is 1: store 1 in A
if X17 is 0: store 1 in C, no barrier
else: DMB ISHLD, store 1 in C
```

- In turns, A is always 0 when thread 1 loads it. If the CASAL fails there, thread 2 has stored already, and the two registers agree.
- On ARM64 nothing orders the load of A before the store in C if the CASAL fails. So thread 2 may see the 1 in C and store 1 in A, and thread 1 then
  loads that 1. This is the graph that `allowed_as_it_is` in `Failing` shows to be allowed.
- We listed the runs in turns by a program (7 runs, no race, the condition kept in all). That list isn't a proof. The graph's part is.

With the barrier right after the CASAL there is nothing to compare, and the condition is about one word. It costs nothing that we could measure where the
CASAL stores, which is the usual case: 9.25 against 9.36 ns on an Apple M1, and 2.41 against 2.49 on a busy M3 Pro. Where it fails, it was 23.9 against 22.3 ns
on the M1. The assembler's code is one word shorter.

**That the barrier is there is a condition on each word that runs, and the generators' code is shown to keep it.** `MayRun` in
`../processor/specs/Chip.antt` lets a thread run a CASAL only if the image has `DMB ISHLD` as the next word (`IsFollowed`). So:
- the baseline (`../theory/lemmas/Atomic.antt`), and Quick and O3 (`../performs/lemmas/Exchanging.antt`) have to show it of their code, wherever that stands,
- the original's theorem says that each thread's word may run, in every state that a run in turns reaches. So the barrier is there in each of them
  (`keeps_barriers` in `../theorems/lemmas/InProcess.antt`), as there is no race in any (`no_races`),
- `Whole` and `ByWords` take both as premises about runs in turns (`NoRaces`, `KeepsBarriers`), and `Safe` proves both.

No place that stands for a call may have `DMB ISHLD` as the image's word (`isn't_barrier` in `HasPageCalls`). Which places stand for one is ours to choose, and
[`Chosen.antt`](../darwin/lemmas/Chosen.antt) never takes such a word for a call. So it holds for every image, and nothing is asked of the finished one. A call of `munmap` is `DMB ISH; BL; DMB ISH`, and `Fenced` has that form.

**From MIR's atomics to these words.** The above is about words that run. That each atomic of MIR *is* one of them is in
[`InCode.antt`](../theorems/lemmas/InCode.antt). The generators prove the original's `Simulation`, where MIR passes an atomic operation or a fence by one rule
alone (`by_atomic`), and that rule asks for the right to an atomic access. `Orders` in `Chip.antt` gives it only to LDAR, STLR, SWPAL, LDADDAL and CASAL.
- [`Generated.antt`](../theorems/lemmas/Generated.antt) says it of the baseline's functions, and of those of O3 and Quick,
- `atomics_on_each_thread` in [`Threads.antt`](../theorems/lemmas/Threads.antt) says it of every function of a program, whichever of them wrote it,
- `silent_adds_none` in [`Silent.antt`](../darwin/lemmas/Silent.antt) says that macOS's own steps make no atomic access, so it holds there too.

It is about the words that a thread comes to, and says nothing of others.

**Why this doesn't go in a circle.** The run on ARM64 is a graph. What a thread does in it is known only once we know that it goes as in turns, and the barrier
is part of why it does. The original's proof for x86-64 has the same question, and we looked at how it answers it:
- *Its answer.* The machine takes one step at a time and has store buffers. One invariant holds in each state that is reached, and what a thread may do comes from
  the state before its step. x86's memory order is this machine, so there is no theorem of its own for it.
- *What we take from it.* Its theorems about runs in turns: that each thread's word may run (`IsSound`), and that no two accesses race (`NeverRaces`).
- *What we can't take.* Its induction. A run on ARM64 has no state after n steps, as a load can come after a later store. So ours goes by the places of
  the graph's events in `ob` (`below_all` in `Agree`), and never by steps.
- *Where the barrier comes in.* The rule for a failed CASAL (`after_compare` in `Weak`) asks for it as a premise. `Agree` uses the rule in one place only, where the
  run in turns has come to that same CASAL (`has_fence`). There `KeepsBarriers` gives the barrier in the run in turns, and `settled` says that the thread is at the
  same word in the graph. The case where the run in turns hasn't come so far never uses the rule.

**From the encoder's words to the events.** This crate takes whatever words there are and classes them by `decode`. By itself it says nothing of
what the encoder writes. `../theorems/lemmas/Ordering.antt` does:
- `is_ordered`: each atomic instruction of the assembler gives just one event, an acquire for LDAR, a release for STLR, and a swap for the
  others, of the right bytes. Its other words touch nothing.
- `atomic_is_ordered`: whatever wrote a word, `MayRun` lets it make an atomic access only if it's an acquire, a release or a swap.

One thread can't tell LDUR from LDAR, or STUR from STLR. `../variants.py` has both errors, each with a proof that follows the changed word, and only
`Orders` refuses them, in `does_ordered`. A CASAL with no barrier, with another word there, or
with the barrier only where it fails is refused in each generator's own proof.

Still asked for, not shown of a compiled program:
- that a thread never reaches a jump's distance, which is data and could look like a CASAL,
- that no jump leads in between the words of a call's form (`ComesFrom`), and that the runtime's call of `munmap` has its form.
  `ComesFrom` is one premise for all such forms: the calls which map and unmap pages (`Fenced`), and the call which starts a
  thread (`GatedRun`),
- that a started thread begins at `DMB ISH` (`FromRun.child_begins` in `GatedRun`). `darwin/lemmas/ThreadBarriers` shows it of
  the words of `spawn_itself`, which isn't joined to where the threads of a run start.

**The graph may have a store that the model hasn't.** Arm lets a CASAL that fails store what it found, and the theorem holds of such a run too. The source is
Arm's A64 instruction set as XML, release 2026-06 (`ISA_A64_xml_A_profile-2026-06.tar.gz`, SHA-256
`63a01a1696483bbe2edfef9e0f0cd053d6c1c619ec0587876cb7a60bb344f354`). `cas.xml` has "If the comparison is not equal, the architecture permits writing the
value read from the location to memory", and `MemAtomic` in `shared_pseudocode.xml` stores if `!cmpfail`, or if a failed one is let to
(`Unpredictable_WRITEFAILEDCAS`). It never asks whether the value changes, so an update that stores has a store event for each of its bytes (`stores_it` in
`OfRun`). LDADDAL and SWPAL always store (`always_stores`), and only a CASAL may leave it out.

**Quick and O3 have another emitter.** With `--proved-quick` both take their atomic words from `../performs/src/syncing.rt`, not from the
assembler. `../performs/lemmas/Ordered.antt` says the same of these words as `Ordering.antt` does of the assembler's (`is_ordered`), whatever the instruction, its width, its address and its register are. It is about the words where they stand. That they stand
so in a finished program isn't joined to it yet. The barrier is another matter: `Exchanging.antt` shows it of the image, as `MayRun` asks.

**Two kinds of our own code aren't covered.**
- *The older encoder*, `../assembler/src/machine.rt`, which `--compact` and O3 without `--proved-quick` use. It writes `DMB ISHLD` as
  the next word after each CASAL too, which its test with a C reference (`../assembler/tests/ref`) checks. Nothing is proved about it.
- *The C code* with atomics, such as `threads.c`. The C compiler chooses its words, and no theorem of ours says anything about them.

**Two things that Arm doesn't promise,** which an earlier version of `IsKept` said:
- a load that finds its own thread's store isn't ordered after what that store needed, if it needed it for a branch or a choice,
- an STLR doesn't order what is before it with what is after it.

**Runs that go on for ever** need one thing more (`Ordered` in `Whole`): only finitely many accesses come before any one, so that a store is seen
after some time. That is our own assumption. We haven't found Arm's words for it, and the cat files are about runs that end. Nothing of the
kind is assumed of a run that ends.

## Data outside the tables, and words

`lemmas/Plain.antt` is about data that any instruction may write. If one thread stores it and then a sign with STLR or a
swap, and another finds that sign with LDAR or a swap, the second gets that data or something newer. The same is so of
what a thread stored before it started another. `Example.antt` has a run that goes wrong with STR for the STLR, and one
with LDR for the LDAR.

`lemmas/Words.antt` says which events an instruction word makes, by the ARM64 model's own decoder. The proofs above don't
use it yet: they take a run's events as given. Joining the threads will.

This replaces the rules in three older folders under `tools/arm64-port`: `M7-arm-ob`, `M7-rmw-sync` and, for its rules
only, `M7-arm-events`.

## From a run of the model

| File | What it does |
|---|---|
| `Stepped` | Makes the threads' `Code` from any machine that takes steps. An access is a piece of a step, as LDP has two |
| `OnArm64` | The ARM64 model as such a machine, by `access_of` and `execute`. Its kinds are shown to be those of `Words` |
| `Calls` | `munmap` and `mmap` in two steps each, which a thread runs where a word would be |
| `Touched` | An instruction goes on by the bytes that it loads and no others, and leaves all but those that it stores. `theorems/lemmas/Acting.antt` builds on it |
| `Settled`, `Needed` | A write depends only on the loads it needs, from `acts_alike` of `Needs`, and in what ways it does |
| `OfRun` | What a run on several processors is: steps of the model, with an event for each byte that they load or store |
| `Machine` | Such a run gives what `Drawn` asks of accesses (`is_drawn`) |
| `Followed` | Each way in which a write needs a load is an order that Arm promises, so the theorem of `Whole` holds for the model's run (`model_in_turns`) |
| `ByWords` | The same where the graph has the words' own dependencies and no others, so nothing is asked of them (`words_in_turns`) |
| `Meets` | A run that meets all of it (`meets_all`, `meets_by_words`): a CASALB that fails, its barrier, an LDP, and a store of one of the LDP's registers |
| `Mapped`, `Reused` | A page that one thread unmaps and another then gets, by the kernel's table of pages |
| `Both` | A run where two threads do something and the theorem holds (`both_in_turns`). One finds its own store by way of the other's LDADDALB, and the other calls `munmap`, in two steps by a small kernel |

**What is asked of a run** (`IsRun` and `HasEvents` in `OfRun`, `IsFormed` in `Graph`). `IsRun`: the steps are the model's,
from what their loads found, and the pieces of a step have its bytes, each once. `HasEvents`: the graph is the graph of this run.
It has an event for each byte that a step loads or stores, with the step's kind, thread and place, and a barrier for each barrier
word. It has no load, no store but the first values, and no barrier that no step makes. It has each start that `spawns` says a
step makes (`started_by`, `started_at`), and no other; for programs on ARM64 that is `spawns_at`, a granted `pthread_create`.
So no two calls of a run that has such a graph give the same number
(`one_call_per_number` in `GatedRun`); the number is one for each start, not the `pthread_t`. The single-copy atomic parts of an access are one, and the calls of the system lie between the program's barriers. `IsFormed`:
thread 0 has the first values alone, each load has a source, the stores to a byte come one after the other, the halves of an
update are paired, and what is one with an access is an access.

A store needs an access and not a whole step. The second half of an LDP gives the second register only, and the second half
of an STP stores the second register only, so Arm promises no dependency by way of the other half. `Needs` first went by the
step, and so asked for dependencies that Arm doesn't promise. `Meets` showed it: `needs_first_half` says that its store needs
the first half of the LDP, and nothing else.

**A thread may find its own store by way of an update that left the value as it was**, of its own or of another thread. No
dependency of Arm's covers that, but `ob` orders it, so nothing is asked of the program. Each later store on the way is a
swap's, so the first store comes before it (`source_is_before`). It comes before the load by `Exp-obs` if another thread
made it, and by `[range([A]; amo; [L])]; po` if the thread did (`root_passed` in `Rooted`, `by_another` in `Drawn`). Where the
load reads the store itself, Arm orders nothing, and `Needs` goes on through memory to what the store needed.

What `Followed` asks of the graph is `HasDependencies`: where the words bring something from a load to a plain store, by
registers or through memory, the events have the dependency. In `ByWords` they have it by definition: the graph's `depends` is `Needs`,
so the theorem asks for no dependency. Arm's own are more, as it counts each register that a word reads, and a run that is allowed with more is
allowed with fewer (`fewer_are_allowed`). What the theorem takes instead is an answer for each pair of events (`Dec`), which says nothing about
the program. AnTT has no rule that each question has an answer, so it has to be given.

A barrier is a step of the model, by its word: `barrier_of` knows `DMB ISH` and `DMB ISHLD`. A graph has a fence for each such step and no
others (`fences_it`, `fenced_by`), so none can be made up.

**`munmap` is two steps, between two `DMB ISH`.** The first is a plain store to each byte that it frees and may leave anything there, and the second marks
the pages as free in the kernel's table, [described below](#a-page-that-goes-from-one-thread-to-another). The original has the store for races: `plain_access` in
`logic/semantics/machine/src/World.antt` says that `unmap_pages` writes the whole range. So a program where one thread touches a page while
another unmaps it has a race, here and on x86. This is our own assumption about macOS (`Calls`), and Apple promises none of it:
- the call is taken from where the thread branches to it until it is back, so the import's own load of the function's address is part of it. No
  thread writes that word once the program has started,
- what it frees is X0 and X1 as they are at the call. `unmap_pages` rounds them to whole pages of 16 KiB before that,
- it answers 0 or -1, and may leave anything in the registers that C lets a call change (`returned`). If it fails, it frees nothing,
- a load from a freed page gives what the kernel left there, where a processor faults. A safe program has no such load,
- where a store needs a load across the call, the two barriers order them (`by_fence`), and no dependency through the system is claimed.

**The answers of `munmap` and `mmap`** (`answers_fit` in [`InProcess.antt`](../theorems/lemmas/InProcess.antt)). A run has its answers fixed beforehand, and the proof
needs that the kernel may give them at each call, in every order of the turns. That is no assumption about macOS. `IsDarwin` says which form an answer
has. [`Loosest.antt`](../darwin/lemmas/Loosest.antt) takes any kernel of which it holds and lets it also give every answer to these calls that has the form.
Then `IsDarwin` holds of the looser kernel (`still_darwin`), each run under the first is a run under it with the same steps and answers (`runs_there`),
and it gives what the proof needs (`fits`). `NoRaces` is about the words alone and names no kernel, so `never_race_on_macos` has it for a process under
its own kernel. It asks `linked`, `starts` and `to_system` of the looser one, and a proof of these from `IsDarwin` gives that.
- *What Apple says.* The manual page `munmap(2)` promises 0 on success and otherwise -1 with `errno`, and that the pages can't be referred to
  afterwards. `mmap(2)` promises the start or `MAP_FAILED`. It says nothing of the registers, which are the C convention's, nor of what a failed call has done.
- *What the source does.* We read xnu-12377.1.9, the newest that Apple had published, and no Mac runs exactly that. `munmap` gives 0 or `EINVAL`. A
  range with a hole gives 0, though the manual page says `EINVAL`. The entries go one by one, and one kind of refusal can come after some are gone: at a
  permanent mapping inside a submap (`vm_map_delete`). Pages that `mmap` gave us aren't that, as far as we can see.
- *What we assume beyond the form.* A call that fails has freed nothing, and one that gives 0 has freed the whole range before the thread goes on.
- *What would break it.* An answer other than 0 and -1, a lost SP, X19 to X29 or low half of V8 to V15, a return to another place than X30, a failure
  after some of the pages are gone, or pages that go after the call is back.

### A page that goes from one thread to another

**A page can go from one thread to another by way of the kernel.** [`Mapped.antt`](lemmas/Mapped.antt) has the first two threads that do it: one
stores to a page and unmaps it, and the other asks for a mapping and loads from what it gets. What it takes of macOS is this, and the order inside a call that is described below:

> All mappings and unmappings in a process happen one at a time, each sees the table the one before left, and a page is given out only if it's free
> there, and as zeros.

In xnu-12377.1.9 `vm_map_enter` and `vm_map_remove_guard` take `vm_map_lock(map)`. We haven't followed every path through them, and **Apple promises
none of it**. From there it is proved, for these two threads:
- *No order of turns has a race* (`no_races`), and nothing is said beforehand of which call comes first. The kernel's answer is where it would like to
  map, and the table that the call finds decides. So the second thread gets the page only in the orders where the first has given it back.
- *The new owner loads 0*, in turns (`new_page_is_zero`) and in every run that Arm's rules allow (`new_page_on_arm64`). The last takes a graph that has
  these words' events, and nobody has drawn a whole one: it would have an event for each byte of the table. The orders in turns are there.
- *The page does go over* in one order (`goes_over`, `is_given_there`, `loads_zero_there`). The byte was 7 before, and then whatever the kernel left.
- *A mapping is given whole or not at all* (`refused_whole`). If one of several pages is taken, none is given and the table is as it was.

How `Calls` says it:
- The table has a byte for each page of 16 KiB below 2^47, and lies past all that an address of 64 bits can reach. **A call loads and stores all of it
  as one access.** No processor has one so large. It is the kernel's lock that makes the update one step, and the table is no memory of the program. So
  it has a kind of its own (`remakes` in `Stepped`), and the rule that LDAR, STLR and the updates are of aligned words is as strict as before.
- A mapping takes the pages in the table and then stores zeros to them, and an unmapping leaves anything in the pages and then gives them back. **The two
  steps of one call come in that order for every thread. That is a second assumption about macOS** (`in_the_call` in `Graph`). It orders no access of
  the program's. See below.
- **The kernel's updates order nothing else** (`by_system` in `Graph`). A CASAL is an acquire and a release, but we don't claim that of the update, so
  the program's own `DMB ISH` before and after the call are asked for.
- A call that fails touches no table, as it may never have taken the lock.

**The program's own barriers aren't enough without the order inside the calls.** `Reused` has the events at one byte of the page, and Arm's rules allow
these:

| Order inside the unmapping | Order inside the mapping | What the new owner may load |
|---|---|---|
| no | no | the old owner's 7 (`old_value_with_outer_barriers`) |
| yes | no | what the unmapping left (`left_value_without_order_in_mapping`) |
| no | yes | what the unmapping left (`left_value_without_order_in_unmapping`) |

**And the order inside the calls isn't enough without the program's own barriers.** With `in_the_call`, the rules still allow a run with a wrong end if one of
the four is missing, and forbid it when it is there (`never_loads_late`, `never_misses_what_was_told`, `never_with_these`):

| Missing `DMB ISH` | What may happen |
|---|---|
| before the unmapping | the old owner's last load gives what the new owner stored (`without_the_one_before_unmapping`) |
| after the mapping | a thread that got the page misses what the old owner stored elsewhere before it gave the page back (`without_the_one_after_mapping`) |
| after the unmapping | the thread's next LDAR misses a store that came before a mapping, though that mapping found the old table (`without_the_one_after_unmapping`) |
| before the mapping | the same (`without_the_one_before_mapping`) |

The last two are about the table alone. No order of turns gives such a run, so the theorem needs those barriers. We have no program that computes something
wrong without them, as a mapping may get any free page. In a program they are caution.

The theorems in turns, `no_races` among them, use neither. `new_page_on_arm64` uses both. What we read in xnu-12377.1.9:
- *The lock.* `vm_map_lock` is `lck_rw_lock_exclusive`, whose compare-exchange has `memory_order_acquire_smp`, and `vm_map_unlock` is `lck_rw_done`, with
  `memory_order_release_smp` (`osfmk/kern/lock_rw.c`).
- *Unmapping.* `vm_map_delete` calls `pmap_remove` while the lock is held, and `vm_map_remove_and_unlock` gives the lock up after that. So the release orders it.
- *Mapping.* What we assume is that **a page given to a process reads as zero, whatever was there before**. The zeros aren't stored in the call. They come at the
  first access to the page, and until then an access faults. `vm_fault_internal` takes the same lock as a reader, with acquire (`vm_map_lock_read`), so it
  comes after the call that made the mapping, and after the unmapping that freed the address. It then takes a page (`vm_page_grab_options`) and stores zeros
  to it (`vm_page_zero_fill`). A comment there says that it holds the lock while it does.
- *Not followed:* the faults that go by `vm_fault_page` and `vm_fault_zero_page`, maps marked `no_zero_fill`, and whether a page from the free list may have been
  zeroed beforehand. The assumption covers them, without a source.
- *Accesses that began before.* If another thread may still be reading the page when it is unmapped, that is a race, and `NoRaces` rules it out. So we claim nothing
  of what the TLBI and DSB in `pmap_remove` do for it.

**It is joined to a process.** The theorem of `Safe.antt` takes a program that maps and unmaps pages by these steps. The original's process does such a call
in its own steps, and has no table. [`Tabled.antt`](../theorems/lemmas/Tabled.antt) says what holds between the two all the time:
- what the table has as free is gone in the process,
- what a thread is giving back is gone in the process from the call's first step on, and stays taken in the table until the second,
- what the table has given a thread that still stores zeros there is gone in the process, taken in the table, and no other thread's.

**The process gets a mapping's pages with the last zero, all at once** (`finish` in `InProcess`). No thread can tell the difference, as a safe program touches no page
that is gone. Two calls never race: only one thread can give a page back, only one is owed it, and two accesses to the table are both atomic and have the
same bytes (`two_systems`). A program's word meets neither, as the pages are gone for it and the table lies past all that it reaches (`word_and_system`).

What that asks (`HasPageCalls`):
- the word for a call's first step stands at the import, and the one for its second step 2^64 further on. **The model alone doesn't keep a thread from going there**, as
  its `BR` takes whatever a register has. In a process none does: nothing of the image is there, the system serves nothing there, and no added step runs there (`never_second`).
  [`Chosen.antt`](../darwin/lemmas/Chosen.antt) proves it for words that it chooses, given that the image has no byte past 2^64 and that the added steps run below that,
- at the point where the turns begin, the table has nothing as free that the process still has (`tabled` in `IsSame`). A table with nothing free will do,
- a call that unmaps gives whole pages of 16 KiB. It is part of `to_system`.

Some limits:
- the process gives pages of 4 KiB, as the original has them, and the kernel ones of 16 KiB. The rest of the last page is no thread's in the process, though macOS lets it be used,
- a call that fails to unmap is taken to have lost its pages in the process, though not in the table. The original's machine lets the system do either, so a safe
  source can't count on them,
- **a whole ARM64 graph is shown for an unmapping only**, by a kernel with a page of one byte and a table of two (`tiny`, in `Both`). For a mapping, the
  premises are shown met in orders of turns (`Mapped`).

What the allocator hands from thread to thread without a call is listed in [`HANDOVERS.md`](HANDOVERS.md), and isn't proved.

Thread starts aren't here, nor are values through other calls.

`OfRun` is trusted in the same way as `Graph`: it says what we take a run to be. Three of its conditions are about the code
and not about the processor. A call lies between two `DMB ISH`, and LDAR, STLR and the updates
are of aligned words.

## What is still open

- **It isn't joined to `arm64_implements`.** `are_shared` takes as given that each swap keeps to the protocol. The proofs
  about code show that for one thread, whatever others do to the tables by the same rules. Putting the threads
  together is `refinement/threads`, and `Safe.antt` joins that to `order` for races, but not yet for this.
- **Open point "loads after an access that orders".** `are_shared` takes as given that compiled code loads a fixed word
  only after an acquire, a swap or a fence that comes after the table was shared. No theorem says that of the words that
  the compiler writes. What speaks for it is how upstream's language is defined: there, what a thread knows of the
  tables changes only at an atomic access. The exception is `by_finding` in
  `refinement/function/src/Simulation.antt`, which lets it change with no instruction, where MIR turns an address into
  a pointer. To close the point, show that such an address came by an access that orders. Whoever joins the threads has
  to do that.
- **How a thread starts.** `pthread_create_starts` in `Graph` orders each `DMB ISH` of a thread before it started
  another before each `DMB ISH` of the new one. It isn't a rule of Arm's: it is what Arm's rules give once a thread
  doesn't run before the call that starts it (assumption 22 in [darwin](../darwin/README.md#what-is-assumed)). What the
  parent did is ordered before what the new thread does only by the two barriers that the program has itself. It asks for
  nothing unless a run says that a thread was started.
- **The threads aren't joined to the compiler's code yet.** The accesses of a program now come from the ARM64 model, see
  [below](#from-a-run-of-the-model). What is left is:
  - that the compiler's own words meet the conditions about the code, each for all programs. The examples show that they can be met,
  - thread starts, and the calls of the system that a thread isn't followed past.
- The model has no LDXR or STXR, no DMB of other kinds, and no LDADDAL or SWPAL whose result goes to XZR, which isn't an acquire. Neither encoder writes those.

## Checking it

`../prove.py` proves the crate. `ANTT=... tests/check.py` checks its files with AnTT alone, sees 208 wrong variants
refused, and runs `tests/litmus.c` on this Mac: two threads against each other, for each rule that `../README.md` didn't
already assume. A forbidden result ends it at once, with 1. A control that has to be seen is run until it is, for five
minutes at most. If it isn't, the row beside it shows nothing on that chip, and the program ends with 3. Where one word
is shared, the threads meet at each cell: on an Apple M1 the control was then seen 15 to 35 thousand times in 8 million
tries, and before that at most 10 times in 164 million, or not at all. No forbidden result was seen in 98 million tries of each on an Apple M1 and 49 million on an M3 Pro, both busy with other
work, nor in 90 million of each dependency on the M3 Pro before. Without the rule, the result does show: on the M3 Pro 786,711 times with
CASL for CASAL, and 25 times with LDR for LDAR. That agrees with the rules, but can't prove them.
