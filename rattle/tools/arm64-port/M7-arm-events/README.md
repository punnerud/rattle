# M7.4 · From Quick instructions to memory events

**The rules of order here are replaced by [`compiler/backend/arm64/order`](../../../compiler/backend/arm64/order/README.md)**, and so is the
way from a word to its event: `lemmas/Words.antt` there takes any word
that the ARM64 model decodes, where `decode` below knows six. The
checks of the ready guard and of LDXR are there too. What a thread
stored before it started another is `is_there_at_start` there.

What isn't replaced is everything about one built program: the check of
its words, `rattle_copy`, the worker's frame and the layouts. Most of
this folder is that. Keep running it on a new `quick.o`, since it reads
what the compiler really wrote.

Run `ANTT=/path/to/antt python3 -B check.py` for the model and 93
negative checks. Append an unstripped arm64 `quick.o` from the
[M5 atomic fixture](../M5-quick/atomic.rt) for the object check and 78
more negative checks. Object mode also runs a native pthread check.
It requires Apple Silicon, `nm`, `otool` and `clang`. To check an existing
object without compiling or running the probe, use
`ANTT=/path/to/antt python3 -B check.py --no-probe /path/to/quick.o`.
Add `--linked /path/to/quick` for the matching arm64 executable and
twenty-three additional negative checks (194 total). This mode reads the two
Mach-O files without executing them. `M5-quick/compare-std.py --atomic
--prove-atomics`, and so `regression.sh`, runs it.

The checker runs all mutations in one AnTT invocation. Each mutation
has its own theorem and private copies of changed dependencies. A
separate control run first checks those copies without the edits. The
negative run must reject exactly the named theorems.

## What is checked

* The harness reads the little-endian words of instruction slices from Mach-O
  text. It selects duplicate symbols by call destination, checks symbol
  bounds, and rejects overlapping text relocations in fixed slices.
  The external call is checked separately. AnTT checks direct BL
  destinations using the measured instruction addresses. It equates
  the publisher and poller including their entries, two helpers, and RMW
  prefixes with the model. Layout changes require review.
* `handoff` tracks the two zeroed words at main's SP+16 and SP+24.
  It follows their pointers through the four-word capture at SP+32,
  the copy in `join_task`, the `try_start` frame, the allocated job
  and the two closure thunk loads. The pointer order matches X3 and
  X2 at poller entry. The two 8-byte locations are adjacent. `spawned`
  uses this equality to connect the publisher and the polling proof.
* `preserved` checks the projected save and restore of X19 and X20,
  local writes below the caller's private slot and the stack adjustment
  of 64 plus 16 bytes. Both successful returns from `try_start` have the
  same epilogue. The object checks include both calls to `_spawn`, the
  first attempt and the retry after releasing retained memory.
* The writer loads 42 at offset 20 of the publishing closure. The
  reader enters the loop at offset 108 of `std::thread::join_task`.
  `producer` tracks the MOVZ and MOV operands through both stores.
  `frame_fields` checks the slot offsets and the successful start branch.
  `ready` and `frame` project the register and slot updates, allowing
  arbitrary volatile register values after the call to `try_start`.
* The projected graph uses the encoded base registers, memory opcodes,
  and MOVZ literals. Given arbitrary same-location reads-from choices
  and a nonzero final flag read, `positive_poll` identifies the publishing
  write. Using [external visibility](../M7-arm-ob/), `delivery` then
  excludes the initial payload write and proves the exact result 42.
  Neither read's source index is supplied as an equality premise.
* `retained` proves by induction that X20 survives any finite number of
  zero samples. `loop` checks the next address, saved return link and
  branch outcome on a miss and the payload reload on a hit. In `history`
  the extra reads have IDs 6 and above, ordered before reads 4 and 5.
  `earlier` checks each extra read of the initial flag. `completed`
  uses external visibility on that entire graph to prove that the
  exiting iteration loads the payload through X8 and ends with X20 = 42.
* Separate local fragments classify LDADDAL and successful CASALB as
  acquire/release pairs. Failed CASALB has an acquire read and no active
  write. These fragments use dummy source and version fields. They do
  not constitute complete executions.

## Darwin thread boundary

* The harness checks a unique external PC-relative BR26 relocation to
  `_pthread_create` on a zero-displacement BL. The object supplies the
  instruction words including the ADR that points 152 bytes ahead to the
  callback. The words are checked before the harness executes them.
* `request` models X0 pointing to writable pthread storage at SP, X1 as
  null attributes, X2 as the start address and X3 as the header pointer.
  Based on the Darwin `pthread_create(3)` manual, `Created` assumes success
  (status zero), execution at X2 and the fourth argument in callback X0.
  It imposes no order between parent return and child entry.
* `Published` requires the initialized header and job words to be visible
  and unchanged until consumed. `callback_args` derives the descriptor in
  X7 and the job pointer in X0 at worker entry. `callback_job` proves
  all six job words match the packed structure, including the ordered
  payload and flag pointers. `bootstrap_fields` checks the descriptor
  load at X7 minus eight and the BLR register.
* The probe uses the selected instructions with a real pthread, then
  joins it and checks the returned pointer. It substitutes its own
  descriptor, worker, stack storage and epilogues. It omits VM setup,
  detach, TLS initialization and the switch to a Rattle stack.

### What publishes the Job and the table?

The linked check follows both try_start paths to the generated `_spawn`.
It reads LC_SYMTAB, LC_DYSYMTAB and the `__stubs` indirect-symbol indices
to check each pthread call. These addresses come from the retained
executable before any process slide.

| Address | Action | Visibility boundary |
| --- | --- | --- |
| 0x10000782c | LDAR from the starter shortcut | The shortcut is distinct from the worker ready slot |
| 0x1000078d0–0x1000078f4 | Six ordinary Job stores | Before either launch attempt |
| 0x1000235d0–0x1000235d8 | Three ordinary header stores | Before thread creation |
| 0x1000235f0 | BL to the `_pthread_create` stub at 0x100030088 | Successful creation supplies the synchronization contract |
| 0x100023674 | Callback entry | Calls pthread_self, pthread_detach and pthread_setspecific before dispatch |
| 0x100023798–0x1000237a4 | Load X7 and X0 from the header, LDUR X6 from X7−8, BLR X6 | Ordinary descriptor and Job reads |
| worker + 40 | SUB X17,X6,#16; LDAR X1,[X17] after MOV X6,X7 | Tests the ready slot with an acquire |

The successful generated launch and callback path has no explicit
DMB or lock around the header handoff. No ordering is inferred from
detach, TLS setup, or the separate starter shortcut. The public contract
is [POSIX.1-2024 §4.15.2](https://pubs.opengroup.org/onlinepubs/9799919799/basedefs/V1_chap04.html#tag_04_15_02),
which includes successful pthread_create among memory synchronization
operations. The linked `_spawn` uses null pthread attributes and detaches
in the child. The C implementation in the Darwin runtime uses a
different path and is outside this instruction check.

`CreateEdge` represents successful creation by an abstract release and
acquire pair in the event graph. The ABI argument and status assumptions
remain in `Created`. `at_entry` applies the Arm ordered-before theorem to
each same-location read. If initialization precedes creation, the read
follows entry, and the initialized word is the final write in the prefix
through consumption, an older read would produce a forbidden cycle.
`created_worker` uses that result for all three header and six Job words.
The graph prefix ends before deallocation or subsequent mutation.

For a fresh private root, `linked_fresh` applies the same argument to
two parent-initialized zero slots. It proves fallthrough of the B.NE after
the ready test and supplies the cold interpreter proof. This does not
cover a different thread publishing that root after creation. In that
case the last-writer premise can fail, and the acquire load below is what
orders the two reads.

### Reusing a worker table

[start_unless_ready](../../../compiler/backend/codegen/baseline/src/generic.rt#L102)
reads ready with SUB X17, X6, #16 and LDAR X1, [X17]. The taken B.NE jumps
past the table construction.
The DMB ISH checked in `_table_6` and the starter's LDAR are on other paths.
The worker saves X6 at FP − 8 and reloads that root into X3 before reading
Job at root − 24. The ready value controls the branch
but does not supply the Job address. `hot_address` checks this byte-level
spill and reload with separated stack and table ranges.

If the creator published both nonzero pointers before thread creation,
`published_reuse` derives the taken branch and correct Job pointer under
the creation and final-writer assumptions above. Concurrent installation
after creation needs a separate argument.

The linked check reads both words of the test and the 64-bit CASAL installer.
`linked_guard` shows that they are a load-acquire of root − 16, and
`linked_fresh_job` that the graph below, where a worker sees the task but
the old Job, breaks External.
The [Arm projection](../M7-arm-ob/) knows one LDAR and one CASAL, so
`access_class` maps every LDAR to the first; any other word stands for itself.

In the graph `reuse`, events 0 and 1 initialize Job and ready to zero. One
writer installs Job (3–4) then ready (5–6). The worker reads ready from 6
at event 7 then reads Job from 0 at event 2. The acquire at event 7 gives
7 → 2, closing the cycle 2 → 4 → 6 → 7 → 2, so External fails.

An earlier compiler tested ready with an ordinary LDUR. `stale_reuse` keeps
that case: with the LDUR, External and Atomicity both hold for this graph,
so the rules allow the new task with the old Job. The check must reject the
LDUR in the worker's words, in `linked_guard` and in `linked_fresh_job`, and
also a plain LDXR.

Both graphs concern the projected ordering rules. They omit intervening
private accesses, other table operations and full control flow. Whether
concurrent installation is reachable in the fixture remains open.

## Selecting the generic worker

[dispatch.py](dispatch.py) follows symbol indices through the object.
The fixture contains three functions named `std::thread::run.thunk`.
Two specialized functions have the same name as the generic one.
Choosing by name or picking the first occurrence would check a different
worker. In the retained Quick object the generic entry is at 0xafe0.
Addresses are read from the object on every run.

1. The shortcut PAGE21 and PAGEOFF12 pairs agree on the initial check
   and both loads before spawning. The cold call to `_table_0` names the
   measured `try_start` recipe. The worker's own initialization names the
   same `run` recipe as the starter's relative link.
2. The checker uses the [upstream table format](../../../compiler/backend/abi/tables/model/src/Encoding.antt).
   A 16-bit recipe unit selects the witness in temporary register 2.
   The fourth argument to `run` is that witness. Method step 7 selects
   method zero of argument 3 and writes slot 4. The code reads that
   slot at offset -40. AnTT checks the concrete units, relative links,
   the abstract operand selection and the plain recipe's relocation
   arithmetic. The paired SUBTRACTOR and UNSIGNED relocations lead to
   the data word pointing at the same closure thunk used by `handoff`.
3. The checked worker slices include the job spill, four calls to
   `rattle_copy`, deallocation, the two size-test branches and the final
   indirect call. `worker_arguments` tracks the two live pointer slots
   through the copies. The 16-byte closure is passed indirectly.

### Worker layouts from the Mach-O recipes

The object contains initialization recipes. The final descriptor tables
are built at runtime. The checker follows the starter's closure link and
the runner's Task and Job links, checks that Job uses the same Task, and
follows the links through Child, Claim, Joiner, SetOnce, Arc and Option.
These links use local signed byte differences. The checker rejects any
unresolved relocation in those type records. Method linkage uses the
separate relocation checks above.

`recipe_sizes` projects the selected single-variant field rows in their
checked order. The [scalar list](../../../compiler/backend/abi/tables/model/src/Steps.antt)
gives the operand identities. The projection uses the ARM64 layout
rules for this fixture, with eight-byte pointer alignment, one byte for
bool, and the null niche of a non-null Arc for Option. It skips the
pointee layout behind the Arc. These rules are assumptions of the
specialization. The checker does not implement a general layout engine.

| Selected recipe | Calculation | Bytes |
| --- | --- | ---: |
| Closure | two non-null captures | 16 |
| Claim | optional Arc and bool, rounded to eight | 16 |
| Child | two raw pointers | 16 |
| Task | Closure then Claim | 32 |
| Job | Task then Child | 48 |
| Result | unit | 0 |

`layout_values` checks the resulting sizes and field offsets. The
`recipe_chain` theorem takes one initial observation of the eight
installed descriptor words, after the Job pointer spill. It selects
the temporary allocation size from the result type. `keep_tables`
proves the Job and Task writes leave the Job tail offset, Work size
and Task field offset available. It checks the two additional stack
stores before Work. At the deallocator return `FinalTableStable`
requires the saved root, closure descriptor pointer and size word to
agree with that initial snapshot. The last spill preserves these
reads, so the Final size follows from the same recipe.

The remaining trust boundary includes table construction and cache
reuse by `_table_0`, descriptor placement outside the worker frame,
and the three observations across deallocation. The proof does not
execute the runtime table builder. The native pthread probe uses a
substitute worker.

### Linked installation path

The optional linked check uses preferred virtual addresses from the
executable. It requires the fixture's text and constant sections to be
placed without internal reordering. It compares the selected recipes,
worker slices, helper and runtime blocks with the object. AnTT checks
the actual ADRP and ADD words for both recipe pointers, three references
to the same shortcut, and the builtin table base, allowing a common
page-aligned slide under the no-wrap assumption. These are static
image checks. They do not observe a running process or prove dyld.

In the retained executable, the cold calls reach `_table_0` at
0x100018d10. The branch at +64 enters `_table_114`. `dispatch_inputs`
proves that the entry spills make the recipe, root and continuation
available at the new frame's offsets −8, −16 and 0. The checker also
follows the assignment branches to `_table_7`, the size and field
publication branches to `_table_22`, and checks the non-plain CASAL
sequences against the object. `fill_location` projects the slot address
from the multiplication and subtraction immediates. The first four
builtin sizes in the linked constant section are 0, 1, 8 and 8.

`linked_chain` replaces the eight-word table equality in `recipe_chain`
with a conditional installation proof. It assumes the correct root and
argument pointers and an intact mapped unit descriptor. For each dynamic
word, `SlotHistory` starts at zero. Each observed CASAL compares against
zero and offers the same computed value, including a possible zero field
offset. `installed_slot` proves the result after one or more attempts,
including a loss to another installer of the same value. The resulting
snapshot supplies the entire copy chain.

### Reaching the ready slot

`run_ready` evaluates the 61 measured 16-bit units of the generic
worker recipe. The bounded interpreter starts at the offset in unit 7.
It implements the selected apply, method, layout and end operations.
At each step it reads the low opcode nibble and advances by four units
plus the high-bit item count. The linked checks cover the corresponding
advance sequences, entry to the term interpreter, operand selection and
branches to construct, fetch, put and layout.

| Unit | Operation | Result |
| ---: | --- | --- |
| 8 | Construct Task | Temporary register 0 |
| 16 | Construct Job | Root slot 2 |
| 25, 32, 36, 43 | Three applications and one method | Root slots 3–6 |
| 51 | Request four layouts | Task, closure, Job and unit |
| 59 | Fetch temporary register 0 and publish | Root slot 1, the ready word |

`runner_histories` derives both root slot histories from two initially
empty words. The byte proof checks that the four intervening CASALs
preserve the Job pointer and the empty ready word, and that the final
publication preserves Job. `layout_requests` proves which pointers the
layout operation receives. `from_runner` uses the seven descriptor
word histories for those requests to supply the cold installation
premises of `linked_chain`.

This is a sequential projection of a cold, uncontended installation.
The values returned by construct and method calls, the layout helper's
writes and the visibility of the four root reads are still premises.
The worker tests the ready word with an acquire load, which this part
doesn't use. It does not establish
cross-thread publication, the hot path, or continuous execution of every
instruction inside the runtime helpers.

## Copying the job and closure

The checker follows each BL to `rattle_copy` and checks all 148 words
through the helper's final branch. The AnTT theorem `full_trace` covers
arbitrary byte counts with source and destination in the same memory.
Both one-past pointers must fit in 64 bits. The destination may be lower,
higher, identical or partially overlapping. `Moved` requires the original
source bytes throughout the destination and unchanged bytes everywhere
else.

* For 0–16 bytes, `edges_ok` models both loads before either store. It
  permits overlap between the first and last spans. Zero length has no
  effect.
* For longer copies, `safe_front` and `safe_back` use the unsigned
  difference of the pointers to justify the chosen order. `step_up` and
  `step_down` add one load/store pair to what is already moved. Each pair
  loads from the memory left by the preceding store. The 128-byte loop
  uses four 32-byte pairs.
* The last bytes of a forward copy are one pair that ends at the last
  byte, or below 32 bytes two pairs of words, one at each end. They load
  source bytes again, so none of these may have been stored to.
  `far_apart` derives that from the second test of the pointers'
  difference, and `unread` applies it to the last 32 bytes.
* If the destination starts fewer than 32 bytes before the source, and in
  every backward copy, up to 31 bytes are left. `half_up` and `half_down`
  move 16 of them if they can and return to the entry, where at most 16
  bytes take the short path. `glue_up` and `glue_down` join the two runs.
* `slot_refinement` relates eight-byte little-endian loads to the slot
  model. `worker_bytes` composes the four concrete worker operations.
  The heap job can be reclaimed after the first three copies. Across
  that call only the 16-byte private work buffer must retain its bytes.

[copy_trace.py](copy_trace.py) executes the retained instructions in a
restricted Python interpreter. It compares every load and store address,
width and order against the schedule, checks access bounds and compares
the entire final memory against a snapshot copy. The 7,925 cases cover
lengths 0 through 272 plus 511, 512, 513 and 1025 with multiple shifts.

### From instruction words to the schedule

Object mode also invokes the AnTT decoder `read_block` on all 148
instruction words, independently of the Python interpreter. The checked
block shapes specify the compare operands, conditions, PC-relative
targets, register routing, signed memory offsets, strides and returns.
The decoder is restricted to the encodings used by this helper.

`bulk_up`, `loop_up`, `bulk_down` and `loop_down` prove by induction over
the iteration count that a loop takes the remaining length to the next
remainder with its bytes moved, given a run for what follows the loop.
`forward_address` and `backward_address` bound the corresponding lane
addresses for either buffer.

### From single instructions to the byte effects

`copy_step` executes one decoded instruction on a projected CPU. `walk`
takes consecutive steps until the first taken branch, return or end of
the supplied block. Each loop iteration and exit has an execution
proof from `walk`. The proof checks the next PC, both pointers, remaining length and the entire memory.
`reenter` shows that the successor can use the actual resulting CPU as
its starting state. In particular, `bulk_forward` and `bulk_reverse`
derive four successive load/store effects using `four_snapshots`.
Every load sees all preceding writes, including overlapping writes.

Object mode also proves the entry and direction decisions, backward
end-pointer setup, loop bypasses, short copies, returns and preservation
of the link register for each block. The short path stores two values
loaded from the original snapshot. `zero_return` covers length zero.

The abstract CPU tracks the carry and zero flags and live registers. Loaded data
is represented by byte lanes until consumed by a store. The scalar X6
used by the direction test and by the test for a close destination
precedes all loads into the X6 data lane. `walk_gap` carries its value
through the loops between the two and refuses a block that writes X6.
Q30 and Q31 have a single 32-byte lane bank. Ordinary pointer updates
use naturals on the bounded paths. Flag-setting arithmetic uses 64-bit
wrapping. The proofs rely on these instruction semantics, accessible
ranges and no concurrent interference.

### One fetched path from entry to return

Object mode generates one immutable `code_image` from the little-endian
words of `rattle_copy`. Addresses in that image are byte offsets relative
to its first instruction during the local proof. `retained_program`
checks every expected block
at its actual offset using the same image, including both directions,
all short-copy exits, the return instructions and the branches back to
the entry.

The generated theorem `fetched_move` starts with an arbitrary projected
CPU, sets PC to zero and supplies destination, source and length in X0,
X1 and X2. If both one-past pointers fit in 64 bits, it constructs a
finite `PathCPU` ending at the original X30 with the `Moved` postcondition.
Every step uses the predecessor's PC to fetch and decode a word.
`fetch_block` proves sequential fallthrough and stops the block on a taken
branch. `follow` and `onward` join paths at the complete intermediate CPU.

This is reachability in the projected instruction model. It assumes the
measured words remain immutable and executable, that code and writable
memory are separate, and that the caller supplies a valid return address.
It does not prove placement by the loader, hardware equivalence of the
decoder, or execution of the caller after return.

### Worker calls at object addresses

The same image contains the four measured worker BL instructions, their
argument setup sequences, successors and the copy routine. It is sparse outside those slices.
`InImage` checks that decoding at the actual text offset translates every
internal target by the helper's origin. It also checks confinement of
internal transfers and preservation of X29 and X30. `placed_path` transports
the fetched path to object addresses one step at a time. A return uses
the caller's unmodified link address.

For the retained object `rattle_copy` starts at text offset 0x1e910.
Each generated theorem checks the target of a forward BL, updates X30,
executes the copy and reaches the measured successor with PC and X30
both equal to the BL address plus four. `Moved` covers all RAM bytes.

| Theorem | Size | BL | Return |
| --- | ---: | ---: | ---: |
| `bl_job` | 48 | 0xb138 | 0xb13c |
| `bl_task` | 32 | 0xb160 | 0xb164 |
| `bl_work` | 16 | 0xb1ac | 0xb1b0 |
| `bl_final` | 16 | 0xb208 | 0xb20c |

The checker extracts offsets anew. It supports the measured layout with
the caller before the helper and return addresses above the relative
instruction range 0–640.

The four `arguments_*` proofs fetch and execute the preceding 7, 9, 9
and 5 instructions respectively. `worker_op` models scalar loads and
stores as little-endian byte transfers to and from integer registers.
The two ADDS reuse the helper's arithmetic semantics. Each `invoke_*`
uses this resulting state as the actual BL input. Initial X0, X1 and
X2 are arbitrary. The table lists the pointer slots relative to X29.

| Call | Source | Destination | Size descriptor relative to root |
| --- | ---: | ---: | ---: |
| Job | −24 via −88 | −80 | −24 |
| Task | −80 | −32 | −16 |
| Work | −32 | −56 | +32 |
| Final | −56 | −120 | +32 |

The Job setup writes 8 bytes at FP−88. The proof recovers the source
pointer from that spill and proves the destination load unaffected.
Its `Moved` compares against RAM after the spill. Other setups preserve
RAM. Each call assumes the layout reached from FP−8 contains the stated
size at descriptor−8. Task and Work assume a zero field offset at the
parent descriptor−48. These premises concern actual loads, including
any effects of the spill. The caller must supply valid frame and table
addresses, non-wrapping address arithmetic, byte-valued RAM, readable
sources and writable destinations. Each individual proof stops
before its successor.

### From Job to Task

`job_then_task` joins the first two calls. The first RET reaches the
first Task load at 0xb13c. All nine Task setup instructions execute from
that exact CPU, including its RAM. The proof checks X29 across every
setup and both copy paths. `TaskSafe` requires the 48-byte Job destination
to miss seven 8-byte words, each on either side of that destination.
These are the FP−80, FP−32 and FP−8 slots, the two descriptor pointers,
the Task size and the Job field offset. `task_survives` derives their
values after copying from the pre-copy layout and byte-level `Moved`.
For every index below 32 the final Task byte equals the corresponding
Job source byte in RAM after the initial FP−88 spill. Relating that
snapshot to the original heap assumes the spill does not alias the Job.

### From Task to Work

`task_to_work` takes the `JobTask` trace returned by `job_then_task`.
It starts with that exact Task return state. `actual_tail` fetches nine
instructions from 0xb164 through 0xb184. They read the Job field offset
from its descriptor, compute the address, and move two 64-bit words to
FP−48 and FP−40. `recover_tail` traces both words to the original Job
snapshot at offsets 32 and 40. The second load sees the first store.
Frame separation proves that this store leaves the high word intact.

The same RAM and registers then enter the nine Work argument instructions
at 0xb188. The Work call returns to 0xb1b0 with X29 preserved. Every byte
of its 16-byte destination matches the original Job snapshot at the same
index. When that destination ends at or below FP−48, both saved words
also survive the Work copy.

The theorem assumes separate Job and Task buffers ending at or below
FP−120, valid pointers in the initial slots, and 64-bit values for both
saved words. It assumes the Job tail offset is 32 in the Task return
state and the Work size and field offset are 16 and 0 after the stores.
Linking those descriptor values to table construction remains open.

### From Work through deallocation to Final

`release_setup` starts at the Work return (0xb1b0), fetches 14 worker
instructions and executes the BL at 0xb1e8. It tracks the Task field
loads, the two stores to FP−72 and FP−64, the Job pointer spill to
FP−96, and the descriptor loaded into X7. The symbol lookup identifies
`alloc::alloc::deallocate_one.thunk` at 0xbe90. `release_pointer` proves
the branch target, X30 = 0xb1ec and X0 = the original Job address before
assuming anything about return. It requires a valid Job pointer at FP−24
in the initial snapshot and the Work buffer ending at or below FP−80.

`FreeReturns` is the external contract. The deallocator must return to
the incoming X30, restore X29, preserve the words at FP−56, FP−120 and
FP−40, and preserve the 16 private Work bytes. It may change all other
modeled memory, including the entire heap Job. Correct deallocation,
ownership, descriptor validity and the deallocator body remain trusted.

Under that contract `work_to_final` executes the two instructions at
0xb1ec and 0xb1f0, the five Final argument instructions, and the copy
through RET to 0xb20c. It proves the FP−104 spill matches the original
Job word at offset 40 before copying. All 16 Final bytes match the
original Job snapshot, and X29 survives. Work must end at or below
FP−120, the Final pointer must be valid in FP−120 at the Work return,
and the final size descriptor must read 16 after resumption. The
remaining indirect callback path and relocation to process addresses
are outside this joined trace.

### Concrete worker stack

The success path at 0xafe0 sets X29 after saving X29 and X30 and
reserves 272 fixed bytes. Five 12-instruction blocks at 0xb02c–0xb118
allocate the variable buffers. Each checks the descriptor selection,
subtracts one byte and the size, rounds down to a 16-byte boundary,
checks the limit and saves the new SP at a fixed offset. The checker
validates the instruction templates, leaving the skipped overflow
targets unconstrained. `project_frame` evaluates the SP and RAM effects
using the extracted SUB immediates and decoded STUR addresses.

| Buffer | Size | Address | Pointer slot |
| --- | ---: | ---: | ---: |
| Task | 32 | FP−320 | FP−32 |
| Work | 16 | FP−352 | FP−56 |
| Job | 48 | FP−416 | FP−80 |
| Temporary | k | U = roundDown16(FP−417−k) | FP−112 |
| Final | 16 | U−32 | FP−120 |

`frame_spacing` and `frame_slots` cover every 16-byte aligned FP below
2⁶⁴ with k + 464 ≤ FP. This numerical bound prevents underflow. It does
not guarantee mapped storage. For nonnegative signed addresses,
`worker_limits` shows that FP below 2⁶³ and X27 at or below Final suffice
for every successful stack comparison. All five pointer stores round
trip, and the root and heap Job pointer slots remain intact.

`framed_job`, `framed_work` and `framed_final` feed these addresses into
the connected copy proofs. They derive buffer disjointness, range bounds
and the pointer at FP−120 after the Work return. The caller supplies a
valid heap Job and private stack, a table root and relevant Job and Task
descriptor pointers at or below Final, the selected sizes and field
offsets, and the deallocation contract above. The projection starts from
the RAM after table initialization. It does not execute initialization,
prove the descriptor contents, or follow the overflow paths.

## Remaining assumptions

The graph projects two threads through a terminating iteration with two
distinct aligned 64-bit locations in normal coherent memory. Both start
at zero and each has one subsequent write. The stack checks and
thread start succeed. Stack and heap regions are disjoint, aligned
and large enough for the accesses, without address wraparound. Stack
saves and transfers model entire 64-bit slots by their byte offsets.
The allocator supplies a fresh 48-byte job in X19. The runtime sets up
a separate header region and preserves X20 and X28 until the header
stores. Callback initialization preserves X19. The Darwin scheduler and the
operations between checked slices remain outside the proof.

The projected paths omit allocator calls, shortcut initialization,
failure cleanup and unrelated registers. These omitted operations and
nested calls must preserve the live private slots and return SP unchanged.
The untaken overflow and out-of-memory targets remain unconstrained.

For the RMW prefixes X0 is the target pointer
and CAS takes the expected value in X1. The projection assumes standard
register, branch, call, read-value and atomic instruction semantics,
including the meaning of the low-byte comparison. It assumes the listed
control flow and intact private stack. It does not prove whole-program
reachability, progress, correctness of the loader or linker, or the full
Arm memory model. Object extraction and AnTT's native natural-number
extension remain trusted.
