# macOS for the arm64 proofs

A model of macOS as far as a linked program needs it: the executable file, what `dyld` leaves in memory, and
libSystem. It stands where upstream has the model of Linux.

| File | Contents | Trusted |
|---|---|---|
| `specs/MachO.antt` | `parse`: segments, entry point and pointers, read from the file's bytes | yes |
| `specs/Dyld.antt` | `IsLoaded file process`: the process at the entry point | yes |
| `specs/System.antt` | `IsDarwin`: when a service is due, and what a call changes | yes |
| `specs/Freed.antt` | `freed_on_darwin`: which pages of a range macOS is asked to unmap | yes |
| `specs/Threads.antt` | `HasThreads`: waiting, waking, giving up time, unmapping, and starting a thread. No kernel is shown to have it | yes |
| `lemmas/Library.antt`, `Stub.antt` | A routine's way from compiled code to libSystem, through the linker's code for the import, and back | proved |
| `lemmas/Sleeping.antt` | `runs_wait`, `runs_yield`, `runs_wake`: the routines `wait` and `wake`, word by word | proved |
| `lemmas/Answering.antt` | `does_wait`, `does_wake` and `does_unmap`: they keep what the thread model asks of them | proved |
| `lemmas/Unmapping.antt` | `runs_unmap` and `runs_unmap_nothing`: `unmap_pages`, and which pages it leaves | proved |
| `lemmas/Lifting.antt` | `lifted`: what is proved of threads that keep a promise holds of the plain process | proved |
| `lemmas/Promise.antt` | `does_kept_wait`, `does_kept_wake` and `does_kept_unmap`, where room below SP is no premise, and `follows_if_kept` | proved |
| `lemmas/Scanned.antt` | `never_writes`: a check, yes or no, that no word of a linked program's code writes SP | proved |
| `lemmas/Distance.antt`, `lemmas/Loose.antt` | the same, shown of each item before it's linked, for an image of at most 32 MiB | proved |
| `lemmas/Routines.antt` | the runtime's routines leave SP alone | proved |
| `lemmas/System.antt` | `is_darwin`: a kernel that is as `IsDarwin` says | proved |
| `lemmas/Example.antt` | Small code beside a libSystem, where every premise of `IsDarwin` holds | proved |
| `specs/Writing.antt` | What `parse` finds in a file for which `IsWritten plan body file` holds. That record is [`macho_image`'s](../../macho/image/README.md), which writes such files | no |
| `lemmas/Parsing.antt` | `parses`: `parse` finds the plan in those bytes | proved |
| `lemmas/Linked.antt` | `linked_image`: a program is an `Image` once macOS has loaded a file with `IsLinked objects names file`, which `macho_image`'s `write` ensures | proved |
| `lemmas/Complete.antt` | Any plain program has such a file and a process that loads it | proved |
| `lemmas/Binding.antt` | `is_bound`: the table holds the addresses of the imports, in their order | proved |
| `lemmas/Words.antt` | The words of the start code | no |
| `lemmas/Start.antt` | `start_runs`: start code in arm64 words that writes the settings, run on the processor's model | proved |
| `lemmas/Entering.antt` | `enters` and `leaves`: the rest of that code, up to `main` and from there to `_exit` | proved |
| `lemmas/Filling.antt`, `Listed.antt` | The loop that fills in the pointers of constants, and that the linker's list is what it needs | proved |
| `lemmas/Calling.antt` | `is_entry` and `has_ended`: how the two meet the contract of `main` | proved |
| `lemmas/Starts.antt` | `begins` and `ends_at_exit`: the same where the linker puts it, with memory that is `Started` | proved |
| `lemmas/Program.antt`, `Slots.antt` | A program with a compiled `main`, the function that it may call, and the runtime's items | proved |
| `lemmas/Witness.antt` | `is_whole_program`: such a program, from any file that `write` makes of it to the end of its process | proved |
| `lemmas/Main.antt` | `fn main() -> u8 { 42 }`, and that its code is what the generator's specification asks for | proved |
| `lemmas/Labelled.antt` | A function's code with labels, from the original's own way to join pieces | proved |
| `lemmas/Sum.antt`, `SumCode.antt` | The same for a `main` with a loop and a call, and that it keeps a contract | proved |
| `lemmas/Returning.antt` | A `main` whose steps can be computed keeps a contract that gives its status | proved |
| `lemmas/Arriving.antt` | The code of such a `main` gets to its return after finitely many moves | proved |
| `lemmas/Opening.antt`, `Opened.antt` | The start code of any program, and what it does | proved |
| `lemmas/Placed.antt`, `Hosted.antt`, `Begun.antt` | Memory as that code leaves it, the program as the original's theorems take it, and how its `main` begins | proved |
| `lemmas/Library.antt`, `Stub.antt` | What any routine that calls libSystem does before and after the call, and how a call reaches it through the linker's stub | proved |
| `lemmas/Transferring.antt`, `Leaving.antt` | The words of `read` and `write` in 19 instructions, and of `exit_group` in two, run on the processor's model | proved |
| `lemmas/Served.antt` | `does_read`, `does_write` and `does_leave`: these words do what the original asks of a routine for the system call | proved |
| `lemmas/Near.antt` | The stub that a routine has at its end, which finds the import table by a distance of 32 bits | proved |
| `lemmas/Routed.antt` | `has_transfer` and `has_exit`: a linked program with the code of these routines has what `Transferring` and `Leaving` ask for | proved |
| `lemmas/Lifting.antt` | A processor whose registers keep a promise, and what a run of it says of the plain one | proved |
| `lemmas/Kept.antt` | `follows_with_promise`: the original's theorem about threads, where every routine may count on such a promise | proved |
| `lemmas/Serving.antt` | `has_stubs`: a linked program with these routines has all the stubs that the original's theorem asks for | proved |
| `lemmas/Quiet.antt` | `keeps_to`: a check that a program's MIR asks the system for no more than this | proved |
| `lemmas/Correct.antt` | `program_follows`: the process of any program that calls no more than `read`, `write` and `exit_group` follows its source | proved |
| `lemmas/Whole.antt` | `a_whole_program` and `sum_ends_with_55`: the two programs. `add_checked_implements`: the second meets every premise of `arm64_implements`. `there_is_one` and `there_is_a_sum`: each has a file and a process | proved |
| `lemmas/Reading.antt` | Safety, step by step, of a `main` that loops, calls and loads from a static | proved |
| `lemmas/Table.antt`, `TableCode.antt` | A `main` with a loop over a static table and a call, that it's safe, and its code | proved |
| `lemmas/Tabled.antt` | What is common to the linked programs of the next two rows, for any such `main` | proved |
| `lemmas/TableWhole.antt` | `table_program_follows`: that program, linked, meets every premise of `program_follows`. `table_program_runs`: it has a file and a process | proved |
| `lemmas/Speaking.antt` | Safety, step by step, of a `main` that makes system calls, whatever they answer | proved |
| `lemmas/Saying.antt`, `SayingCode.antt` | A `main` that writes a static and exits, that it's safe, and its code | proved |
| `lemmas/SayingWhole.antt` | `saying_program_follows` and `saying_program_runs`: the same of that program | proved |
| `lemmas/Checked.antt` | `panics_is_outside`: a panic with a message is outside the theorem because the check refuses it | proved |

"No" means that nothing false can follow from a mistake there: `parses` is what ties it to `MachO.antt`.

## The start code of the first two programs

68 words of arm64. It fills in the pointers of constants, writes the settings, puts SP in X12 and the address of
`_exit` in X13, gives `main` a stack, and calls it. Then it puts SP back and goes to `_exit`, with what `main`
returned in X0.

- The linker lists the pointers between `PointersStart` and `PointersEnd`, and leaves the constants that hold them
  among the variables. The first 25 words are upstream's loop over that list. `begins` says that memory is then as
  `Started` asks, with every pointer in its place. Both programs have a constant that points to `add`, and
  `has_pointer` says that it holds `add`'s address when `main` begins.
- **Those constants stay writable.** The model shows it (`rights_of`), and nothing protects a program against a stray
  write to one. An `mprotect` after the loop would, and it isn't there yet.
- Compiled code has its stack pointer in X4 and never touches SP. So `main`'s stack is 60 KiB of the program's own
  zeroed memory, with a page for thread locals after it, and libSystem has all of `dyld`'s stack below SP.
- `main` has to keep X12 and X13, so nothing is read from memory after it.
- The linker needs nothing new for libSystem: its table is at `LocalsEnd`, and import number k is 8 * k bytes on.
  `import_is_bound` says so for any program that `write` makes a file of.

`a_whole_program` says of every file that `write` makes of the program, and every process that loads it:

- From the entry point the code runs to `main`, under the rights that macOS gave (`runs`).
- From there it does what MIR does, until MIR's `main` returns (`main_runs`, field `follows`).
- If that returns the `u8` n, the code runs on to `_exit`, and the service that is due there ends the process with
  status n (field `ends`).
- Memory then has all that MIR takes from the image: constants, with their pointers, and settings (`has_image`).
- Such a return and such a kernel exist, so the last point isn't about nothing (`has_an_end`). That takes one thing
  more: that `dyld` gives each function of libSystem an address of its own (`AreDistinct`).

`Sum.antt` has a second program. Its `main` adds the numbers from 10 down to 1 in a loop that calls `add`.

- `sum_is_correct`: it keeps the contract that it returns 55 and calls nothing outside the program.
- `sum_ends_with_55`: from `main`'s first instruction, the simulation takes finitely many moves to a point from which
  the code runs on to the service that ends the process with status 55.
- `sum_is_promised`: whatever contract without inputs is proved of it, 55 is a status that the contract allows.

`sum_ends_with_55` has one way out: a call may find that the stack is full, and then the process stops with a trap. MIR
allows that for any call, so no proof about MIR excludes it. The theorem is also about MIR and the code side by side,
which is what `Reaches` means: it isn't yet one run of the processor from the entry point to the end.

## Any program that calls no more than `read`, `write` and `exit_group`

`program_follows` (`lemmas/Correct.antt`) isn't about one program. It takes any source and objects with `Suits`, any file
that `write` makes of them, any process that loads it and any kernel with `IsDarwin`. If MIR allows no fault (`IsSafe`),
the process does only what the source allows: every state that its threads reach follows a state of the source
(`FollowsSource`), from the entry point on.

**On macOS a spawn may also be refused because the system wouldn't close the guard**, the pages below the new thread's
stack. A refused spawn is one that was refused a thread or memory, and here "a thread" includes this. No program with
threads is covered yet.

- **`Suits`** says that the baseline compiled the program (`HoldsCode`, `HoldsStatics`), that this start code, two traps
  and the routines for its system calls are linked with it, and that a yes-or-no check of the MIR passes.
- **The check** is `keeps_to` (`Quiet.antt`), with the calls that the program has routines for (`Uses`). It refuses a
  function with any other system call, a mapping, a thread, a wait or a wake in it. A panic with a message calls `write`,
  so it passes only with that routine. A bare `abort` always passes, since the backend has a trap for it.
- **`HasNames`** says which import is which: `_exit`, `sigaction`, then `read` and `write` if they are used, and
  `__error` and `OSAtomicAdd32` if either is.
- **A failure is told with Linux's number for the error**, since that is what `std` compares it with. libSystem gives -1
  and puts its own number in `errno`. The routine then asks `__error` where that is and `OSAtomicAdd32` what is there, and
  looks it up in a table of its own (`LastError.antt`), which is the one of `std`. A number that isn't in it is told as
  `EIO`, as `std` does. macOS may fail with any number in the model, as it does. What changes is only how the result shows
  in MIR's trace (`as_told` in `specs/Told.antt`), so two of macOS's errors that Linux has as one are told as one.
- **`NeverWrites` is a premise**: no word of the linked code writes SP. Then SP stays where `dyld` put it, and every
  routine finds it so (`Promise.antt`, `Kept.antt`). `code_leaves_sp` (`Scanned.antt`) checks it, given where the linker
  put things. `loose_code_leaves_sp` (`Loose.antt`) gives it from each item's own code, before it's linked. The linker
  fills in distances, and one of less than 32 MiB is no instruction (`Distance.antt`). So this way asks for an image of at
  most 32 MiB, which the program of `TableWhole.antt` meets. **That bound is the method's, not the example's**: past it, a
  distance may be the word of an instruction, which nothing runs but which `NeverWrites` counts too. `program_follows`
  itself has no such bound, and `code_leaves_sp` can still check a larger image once it's linked. Ordinary programs may
  have more than 32 MiB of tables, so they need another way: a `NeverWrites` that leaves such words out.
- **`gives_room` is a premise**: libSystem's functions have the room that they need where SP is a multiple of 16 with
  64 KiB of the process's stack below it. `IsLoaded` says that `dyld` leaves SP so, and `has_room_first` uses it.
- **The start code** is another one (`Opening.antt`, 81 words). It fills in the pointers and the settings, asks to
  ignore SIGPIPE, and looks at the answer: if that failed, it stops with a trap. `main`'s stack ends 64 KiB below the
  SP that `dyld` gives. If that isn't above the program, it stops with a trap as well. So `main` uses the main thread's own stack,
  and libSystem has what is above and below it.
- **`stack_is_given`**: macOS lets the process read and write that stack.
- The source's target is still `x86_64`, and its system calls are Linux's (`linux_calls`), which such a program doesn't
  make. The backend's theorems have no other.
- No tables are built at the start (`no_holes`), there are no arguments (`no_inputs`), and the start code has no guard
  page: the compiled code compares with a limit before it uses its stack.

`Table.antt` has a third program, which shows that the premises can be met. Its `main` adds the entries of a static
table in a loop that calls `add`, and returns 42. It makes no system call.

- `table_program_follows` is about any file that `write` makes of it, any process that loads it and any kernel with
  `IsDarwin`. `suits_there` gives `Suits`, and `is_safe` gives `IsSafe` and
  `leaves_sp_alone` gives `NeverWrites`.
- `table_program_runs` names a file, a process and a kernel, and has no premise.
- The status 42 isn't stated of the process. `tests/programs.py` runs the file and sees it.

`Saying.antt` has a fourth, which does make them: `write(1, &TABLE, 3)`, then `exit_group(42)`. `saying_program_follows` and
`saying_program_runs` (`SayingWhole.antt`) say the same of it as the two above, and the second has no premise either. Its
kernel may give `write` any answer that `IsDarwin` allows, a failure too, and the program is safe with each. It throws
the answer away, so it shows nothing of what a program can read from it.

`Hearing.antt` has a fifth: `read(0, &raw mut TABLE, 3)` into a `static mut`, then `exit_group(42)`.
`hearing_program_follows` and `hearing_program_runs` (`HearingWhole.antt`) say the same of it. Whatever comes is put in the
static, and the program is safe with any bytes and any answer. It doesn't look at them, so it shows nothing of a program
that computes with what it has read.

`Checked.antt` shows what stays outside. A function that checks something, writes a message and aborts is refused
(`panics_is_refused`), and a program with it can't have `Suits` without a routine for `write`, because of the field
`keeps` alone (`panics_is_outside`). With one it passes the check (`panics_is_taken`). The same function without the
message is accepted either way (`stops_is_taken`).

What an ARM64 entry beside `x86_64` in `logic/semantics/language/src/Target.antt` would touch: the numbers of the system
calls and `linux_calls`, the size of a page (4 KiB there, 16 KiB here), the memory order of `RattleMachine`, and
each premise that says `is_for_x86` (`FitsBackend`). None of that matters to a program without system
calls, mappings and threads, so it is left for the steps that need it.

## `read`, `write` and `exit_group`

`Served.antt` proves a routine for each, of any program: it makes the one request that MIR's call asks for, with the same
bytes, and gives back its result. `Routed.antt` finds the words in a linked program, and `Serving.antt` gives them to the
theorem above.

- **What isn't covered**: every other system call, pages, threads, waits, wakes, arguments, environment and C. A program
  with one of those is refused by the check, and still goes through the runtime's C code.
- The runtime that ships still makes these calls through its own C code. These routines give the same error numbers, and
  don't replace it yet.
- The two calls after a failure are steps of the processor here (`darwin_chip` in `specs/Chip.antt`), since they ask the
  kernel for nothing and MIR allows no second request. Such a step is possible only outside the program's image.

## What the theorems leave open

- `macho_image` writes the file, and `cli` doesn't use it yet. Its README lists what ordinary programs still need.
- `linked_image` has a premise: if the program has a thread local, then none is aligned to more than 4 KiB
  (`HasSmallLocals`). The original's proofs count each thread's copy of them in Linux's pages of 4 KiB, and in a file with pages
  of 16 KiB there may be no room for the larger alignment. `write` accepts such a program, and then nothing here is about it.
- The first two programs are without variables, thread locals and arguments, and neither `main` reads the constant.
  `Starts.antt` is about any program with that start code and no thread locals.
- That the first program returns 42 isn't stated by itself. Of the second, the status is stated.
- Nothing ties this to the source language yet, as `FollowsSource` does for x86. That needs the runtime's other
  calls of libSystem: memory, threads and waiting.
- A plan holds one table of 1 to 2048 imports, names below 1 KiB, a file below 4 GiB and no alignment past
  16 KiB. `Complete.antt` also wants no thread locals.
- An alignment above 16 KiB can't be promised, since `dyld` slides by whole pages. So `write` refuses a
  program that asks for one (`IsLinked`'s `is_aligned`). `parse` doesn't read a section's alignment, and `IsLoaded` promises none beyond a page.
- A written file is an executable, with no relocations left. The linker's own have no addend, only a place, a kind and
  a target. A pointer in a constant does have one.
- The signature's bytes are free in `IsWritten`, so nothing is proved about them. A wrong signature makes macOS refuse
  to start the program. It can't make it do something else.
- `arm64_loading`'s `linked_implements` takes `HasProgram`, which is about a process of x86's Linux. On macOS
  `linked_image` stands in its place, and `image_implements` does the rest.

### The routines that call libSystem

`wait`, `wake` and `unmap_pages` of the opt-in compiler are proved for each call by itself. No program's theorem uses
them yet. What that takes for granted:

- **`__ulock_wait2` and `__ulock_wake`** do as `UlockWait.antt` and `UlockWake.antt` in `logic/darwin` say. They
  aren't public: that text is from XNU's published source, and a later macOS may change them. The public calls that do
  the same need macOS 14.4, and macOS 13 is supported.
- **C gives SP back, and a new thread's stack has room** (`keeps_stack` and `new_stack_has_room` in `HasThreads`), and
  each function needs at most a number of bytes below SP, 64 KiB or less (`has_numbers`). That SP has this room at each
  routine is no longer taken for granted: threads keep it (`Promise.antt`), and the theorem about
  threads that do is carried over to the plain process (`Lifting.antt`).
- **No word of the code writes SP** (`NeverWrites`), which a check of the linked program shows (`Scanned.antt`). It is
  for programs without C. Today's start code and `spawn` write SP, so no whole program passes the check yet.
- **Where libSystem's stacks are** (`KeepsStacks`): `pthread_create` gives a new thread a stack where the program has
  nothing mapped, and `mmap` gives none of it away while the thread lives. This is asked of each step of the run that macOS
  makes. Of every step that the model allows it would be false, since the model's `mmap` may give any free pages
  (`may_give_the_stack`). That SP stays there is proved (`Apart.antt`). For the first thread it covers at most 64 KiB below
  SP, where `main`'s stack ends. No theorem about a program takes it: it is what makes "C changes none of the program's memory"
  fair to assume. `tests/rattle-mac/spawns/stacks.c` compares SP with what is mapped while a program runs, which is a
  measurement and no proof.
- **These premises don't contradict each other**: `ThreadExample.antt` has one kernel that is as `IsDarwin` and `HasThreads`
  say, with a thread that starts another, maps a page, waits and wakes. That macOS is like it stays an assumption.
- **The import's address is in the image** (`slot_is_fixed`), as bytes that never change. The original's image doesn't
  have those bytes yet.
- **`munmap` of 0 bytes fails and changes nothing.** `unmap_pages` asks for that when no page of 16 KiB lies whole in
  what the program gave. Apple's manual lists it under `EINVAL`, and `logic/darwin/tests/run.py` tries it.
- **A page that is unmapped by one thread and mapped by another** is passed between them in the kernel's order. That
  is assumed, and so is that the call's own work lies between the two barriers for every other thread. When `munmap`
  fails at once there is no order of the kernel's to rely on, so `unmap_pages` has a `DMB ISH` before the call and
  one after it. The thread model's store buffers are x86's, so what the barrier gives on ARM64 isn't joined to it yet.

`unmap_pages` has no premise about the program's address or size. The thread model has what a system frees of a range as
a parameter (`freed` in `Host`). Linux's is the whole range. macOS's (`freed_on_darwin`) is the kernel's pages that lie
whole in it: nothing outside the range (`freed_is_inside`), and no such page is left out (`leaves_none`). The rest stays
mapped, and nothing is promised of what it holds.

## What is assumed

The processor's model, foreign C code and AnTT are trusted elsewhere. This folder adds one instruction to the
processor's model, `add_stack`: `ADD` of a constant where a register is SP, so `MOV` to and from it. It is decoded
last, so no other word changes its meaning, and `tests/run.py` compares it with a real processor.

The model has plain loads and stores where threads need atomic ones, and gives them the memory order of x86. So
nothing here is about memory that threads share. The three programs have one thread. Of macOS this folder assumes the
following.

**The file** (`MachO.antt`)

1. A file that `parse` takes is read by the kernel and `dyld` as `parse` reads it. `tests/compare.py` compares
   it with Apple's tools on a few programs.
2. The commands that `parse` skips (symbols, exports, function starts, versions, the signature) change neither
   memory nor the entry point.
3. Nothing of the program runs before its entry point. `parse` refuses initializers, thread locals and
   interposing sections.
4. **The signature is trusted.** Nothing here says what its bytes have to be. An unsigned file, or one with a
   wrong signature, doesn't start, and then nothing is claimed.

**The process at the entry point** (`Dyld.antt`)

5. All segments move by one slide, a multiple of 16 KiB. They stay below 2^47 less a page.
6. Each segment has its bytes of the file, then zeros. `dyld` then writes each listed pointer once: the address
   of a libSystem function, or an address in the image. It changes nothing else in the segments.
7. The rights are those the file asks for, and a segment with `SG_READ_ONLY` is read-only once `dyld` is done.
8. libSystem's functions lie outside the image, at multiples of 4. Nobody interposes them.
9. The main thread's stack is apart from the image, may be written, and is as large as the file asks. SP is in
   it, at a multiple of 16, and has at least that size less 2 MiB below it: the arguments and the environment are
   above SP, and `execve` takes at most 1 MiB of them. `write` asks for 16 MiB. `tests/run.py` fills the environment
   and writes to every word of the 8 MiB that `main` may use.
10. The entry point gets `argc`, `argv` and `envp` in X0 to X2. Both lists end in a null pointer, `envp` starts
    where `argv` ends, and the strings end in a zero.

**libSystem** (`System.antt`)

11. Ten functions do what their row in `service_for` says: `_exit`, `mmap`, `munmap`, `read`, `write`,
    `sched_yield`, `os_sync_wait_on_address`, `os_sync_wake_by_address_any` and `_all`, and `sigaction`. What each
    one's arguments ask for, and what it may give, is in [`logic/darwin`](../../../../logic/darwin/README.md), which
    numbers its own assumptions.
12. A call returns to X30, and keeps SP, X19 to X29 and the low halves of V8 to V15.
13. It may write below SP, in `errno`, and in libSystem's own memory. The kernel's interface can't say this, so
    it's a rule for programs: SP must have 64 KiB below it that the program doesn't use, in no stack of MIR's.
    At the entry point it has them (`has_stack`), and 64 KiB is taken to be enough.
14. A failed call gives -1. `sigaction` may fail too, so the code before `main` has to look at what it gives, and end the
    process if SIGPIPE isn't ignored. After a failed `read` or `write` the thread's `errno` is the number of the failure, above
    0 and below 2^31. The model has it beside the registers, as a part of the thread's state.
15. A word of zeros ends the process as a panic does, and `BRK #1` as an overflow does.
16. `os_sync_wait_on_address` needs macOS 14.4.
17. `__error` gives the place of the thread's `errno` and leaves it as it is. `OSAtomicAdd32` adds to a number in memory and
    gives the sum: with 0 it only reads. Both keep what 12 says, change none of the program's memory and are outside its
    image. `OSAtomicAdd32` is declared deprecated since macOS 10.12, but it is exported, and old programs need it. Only
    `add_symbol` and the import of that name would change with another function.
18. **Nothing else of the thread changes `errno` between the failure and the reading.** The routine makes no call in between.
    A signal handler may run there. Which there can be:
    - **At the start there is none**: `execve` resets each handler, and what is ignored stays so.
    - **The start code and the runtime install none.** `sigaction` in the model takes nothing but `SIG_IGN` for SIGPIPE.
      A panic and an overflow end the process by the signal's default action, and a guard page does too.
    - **A program that the theorems cover can't install one.** `keeps_to` refuses the system call `rt_sigaction`, and
      `Suits` refuses foreign code. `std` has nothing for it either: `std::signal` reads signals from a descriptor.
    - **Foreign code can**, also with a function that is written in Rattle, by calling C's `signal` or `sigaction`. Then
      the handler has to put `errno` back, as POSIX asks of handlers. That is an assumption about foreign code.
    - `rattle-build` installs one in a Rust program that calls Rattle, to say what a SIGILL or SIGTRAP means. It puts
      `errno` back, which a test of it alone has shown and nothing proves.

`Threads.antt` describes `pthread_create`, `__ulock_wait2` and `__ulock_wake`, and `IsDarwin` doesn't have them yet.

**A read with no room** from a datagram socket throws a waiting datagram away on macOS, where Linux leaves it. The C shim
answers 0 there without asking macOS, and the routine for `read` here doesn't yet. The model says nothing of datagrams, so no
theorem tells the two apart. It has to be settled before the routine takes the shim's place.

Not described: the other thread functions, signals, what `errno` is after any other call, and calls other than those
twelve.

## Checking

`../check.sh OUT` checks this crate last, after the crates that it rests on, and `prove.py` there names its theorems.

`tests/wrong.py OUT` makes wrong changes here and in `macho_image`, once `check.sh OUT` has passed. Each has to be
refused at its own step.
A change that can't even be read counts as a surprise, and each line ends with the checker's first error.
It also lets `grind` look for a contradiction in the premises, and in one case where there is one.
`tests/threads.py OUT` does the same for a change to `refinement/threads`: a process may now start with a stack, as on
macOS, while Linux's claims one (`IsStartWith`, `threads_are_correct_with`). No process here is shown to start so yet.

The changes to `runtime/theory`, `runtime/specs` and `refinement/threads` are in files that x86 uses too. On x86 they
have only had a trial: 46 of 47 crates checked with `--trial`, with these changes and without them, on a tree that was
a mix of branches and not `main`. 43 were accepted on both sides. The other three failed on both, at the same
functions: `hosted` (`enter-return_stack_a64`), `codegen` (`program-link_hosted_mach_object` and
`program-whole_mach_object`) and `cli` (`disk-warn`). The last crate, `prover`, couldn't be checked on either side.
A run of x86's full theorems on `main` is still to come.

`tests/programs.py OUT` lets `write` make the files of the four programs from the objects that the theorems are about,
which the prover computes in about a quarter of an hour. It runs the files and asks `codesign` about the signature.
With names after OUT and FOLDER, it does so for these programs alone.

`saying` has been run so with the routines that read `errno`, on macOS 26.7.2, by itself and once. `codesign` had nothing to
say, and the program wrote the bytes 7, 14, 21 and ended with 42. Two copies, with one byte changed in the signature or in
the code, were killed. Each ran with a limit of 20 seconds and `ulimit -v 450000000`.
`tests/programs/failing.c` has been run once too, with the same limits. It calls the routine for `write` where the call
fails: a file that isn't open gives -9, and a full pipe -11, where macOS's own number is 35. That time it was built by
itself, from words that were then found in the file of `saying`, all but the three distances that the linker fills in.
No failure of `read` has been tried. `hearing` isn't among the programs of `tests/programs.py`, and `main`, `sum` and `table`
haven't been made again since the routines for `write` and `exit_group` came in.

`tests/compare.py` compares
   it with Apple's tools on a few programs.
2. The commands that `parse` skips (symbols, exports, function starts, versions, the signature) change neither
   memory nor the entry point.
3. Nothing of the program runs before its entry point. `parse` refuses initializers, thread locals and
   interposing sections.
4. **The signature is trusted.** Nothing here says what its bytes have to be. An unsigned file, or one with a
   wrong signature, doesn't start, and then nothing is claimed.

**The process at the entry point** (`Dyld.antt`)

5. All segments move by one slide, a multiple of 16 KiB. They stay below 2^47 less a page.
6. Each segment has its bytes of the file, then zeros. `dyld` then writes each listed pointer once: the address
   of a libSystem function, or an address in the image. It changes nothing else in the segments.
7. The rights are those the file asks for, and a segment with `SG_READ_ONLY` is read-only once `dyld` is done.
8. libSystem's functions lie outside the image, at multiples of 4. Nobody interposes them.
9. The main thread's stack is apart from the image, may be written, and is as large as the file asks. SP is in
   it, at a multiple of 16, and has at least that size less 2 MiB below it: the arguments and the environment are
   above SP, and `execve` takes at most 1 MiB of them. `write` asks for 16 MiB. `tests/run.py` fills the environment
   and writes to every word of the 8 MiB that `main` may use.
10. The entry point gets `argc`, `argv` and `envp` in X0 to X2. Both lists end in a null pointer, `envp` starts
    where `argv` ends, and the strings end in a zero.

**libSystem** (`System.antt`)

11. Ten functions do what their row in `service_for` says: `_exit`, `mmap`, `munmap`, `read`, `write`,
    `sched_yield`, `os_sync_wait_on_address`, `os_sync_wake_by_address_any` and `_all`, and `sigaction`. What each
    one's arguments ask for, and what it may give, is in [`logic/darwin`](../../../../logic/darwin/README.md), which
    numbers its own assumptions.
12. A call returns to X30, and keeps SP, X19 to X29 and the low halves of V8 to V15.
13. It may write below SP, in `errno`, and in libSystem's own memory. The kernel's interface can't say this, so
    it's a rule for programs: SP must have 64 KiB below it that the program doesn't use, in no stack of MIR's.
    At the entry point it has them (`has_stack`), and 64 KiB is taken to be enough.
14. A failed call gives -1. `sigaction` may fail too, so the code before `main` has to look at what it gives, and end the
    process if SIGPIPE isn't ignored. After a failed `read` or `write` the thread's `errno` is the number of the failure, above
    0 and below 2^31. The model has it beside the registers, as a part of the thread's state.
15. A word of zeros ends the process as a panic does, and `BRK #1` as an overflow does.
16. `os_sync_wait_on_address` needs macOS 14.4.
17. `__error` gives the place of the thread's `errno` and leaves it as it is. `OSAtomicAdd32` adds to a number in memory and
    gives the sum: with 0 it only reads. Both keep what 12 says, change none of the program's memory and are outside its
    image. `OSAtomicAdd32` is declared deprecated since macOS 10.12, but it is exported, and old programs need it. Only
    `add_symbol` and the import of that name would change with another function.
18. **Nothing else of the thread changes `errno` between the failure and the reading.** The routine makes no call in between.
    A signal handler may run there. Which there can be:
    - **At the start there is none**: `execve` resets each handler, and what is ignored stays so.
    - **The start code and the runtime install none.** `sigaction` in the model takes nothing but `SIG_IGN` for SIGPIPE.
      A panic and an overflow end the process by the signal's default action, and a guard page does too.
    - **A program that the theorems cover can't install one.** `keeps_to` refuses the system call `rt_sigaction`, and
      `Suits` refuses foreign code. `std` has nothing for it either: `std::signal` reads signals from a descriptor.
    - **Foreign code can**, also with a function that is written in Rattle, by calling C's `signal` or `sigaction`. Then
      the handler has to put `errno` back, as POSIX asks of handlers. That is an assumption about foreign code.
    - `rattle-build` installs one in a Rust program that calls Rattle, to say what a SIGILL or SIGTRAP means. It puts
      `errno` back, which a test of it alone has shown and nothing proves.

`Threads.antt` describes `pthread_create`, `__ulock_wait2` and `__ulock_wake`, and `IsDarwin` doesn't have them yet.

**A read with no room** from a datagram socket throws a waiting datagram away on macOS, where Linux leaves it. The C shim
answers 0 there without asking macOS, and the routine for `read` here doesn't yet. The model says nothing of datagrams, so no
theorem tells the two apart. It has to be settled before the routine takes the shim's place.

Not described: the other thread functions, signals, what `errno` is after any other call, and calls other than those
twelve.

## Checking

`../check.sh OUT` checks this crate last, after the crates that it rests on, and `prove.py` there names its theorems.

`tests/wrong.py OUT` makes wrong changes here and in `macho_image`, once `check.sh OUT` has passed. Each has to be
refused at its own step.
A change that can't even be read counts as a surprise, and each line ends with the checker's first error.
It also lets `grind` look for a contradiction in the premises, and in one case where there is one.
`tests/threads.py OUT` does the same for a change to `refinement/threads`: a process may now start with a stack, as on
macOS, while Linux's claims one (`IsStartWith`, `threads_are_correct_with`). No process here is shown to start so yet.

The changes to `runtime/theory`, `runtime/specs` and `refinement/threads` are in files that x86 uses too. On x86 they
have only had a trial: 46 of 47 crates checked with `--trial`, with these changes and without them, on a tree that was
a mix of branches and not `main`. 43 were accepted on both sides. The other three failed on both, at the same
functions: `hosted` (`enter-return_stack_a64`), `codegen` (`program-link_hosted_mach_object` and
`program-whole_mach_object`) and `cli` (`disk-warn`). The last crate, `prover`, couldn't be checked on either side.
A run of x86's full theorems on `main` is still to come.

`tests/programs.py OUT` lets `write` make the files of the four programs from the objects that the theorems are about,
which the prover computes in about a quarter of an hour. It runs the files and asks `codesign` about the signature.
With names after OUT and FOLDER, it does so for these programs alone.

`saying` has been run so, on macOS 26.7.2, by itself and once. `codesign` had nothing to say, and the program wrote the
bytes 7, 14, 21 and ended with 42. Two copies, with one byte changed in the signature or in the code, were killed. The
driver around `write` and the program ran with a limit of 20 seconds and none on memory, since macOS refuses
`ulimit -v`. `main`, `sum` and `table` haven't been made again since the routines for `write` and `exit_group` came in.
The routines read `errno` only since then, so no program with that has been run yet.

`tests/compare.py` compares `parse` with `otool` and `dyld_info`. `tests/run.py` writes files as `Writing.antt`
says, and runs them. Five of them have the start code of `Words.antt` before a `main` written by hand, which looks at what
it was given, fills the registers that it needn't keep, uses its stack down to the limit, or follows two
pointers that the loop filled in.

## Origins

`MachO.antt`, `Dyld.antt` and `System.antt` are based on `refinement/darwin` of eugenebokhan/rattle at ddc716f99.
The structure of `IsDarwin` and `is_darwin` is that of upstream's `IsLinux`.
`Image.antt`, the layout in `macho_image`'s `Writing.antt` and the signature in `run.py` follow roscopeco/rattle at da0d20e22, and the program of
`Program.antt` is after that of its `arm64_witness`. `Word.antt` is after `runtime/theory/lemmas/Words.antt` of
upstream. `Filling.antt` is after the loop in its `Start.antt`. Each file says so.
