# From LC_MAIN to the returned byte

Run `ANTT=/path/to/antt python3 -B check.py /path/to/entry --mutations`
with a retained proof-driver build at `entry.build/prove`. The checker
verifies the signature, requires the executable to equal the proof driver's
copy and stages the same complete image used by [M7-validate](../M7-validate).
The AnTT module is also available as `render(binary, top, symbols)`.
The fifteen negative tests alter temporary image pages, a proposed instruction path and the frame size.

[Startup.antt](Startup.antt) locates the unique LC_MAIN in the load
command chain, checks its size and stack size, and translates its offset
in file-backed text. The entry must be the unique defined `_main`.
The proof checks all 68 words of the signed runtime wrapper, their RX
fetches and branch destinations under a common page slide. Distances are
read from the image, and the proof shows which symbols they lead to. It specializes
the interpreter to the exact accepted template. Its partial opcode tests
are used only under this template.

* The first 25 instructions save the twelve C registers X19–X30 and the
  eight vector registers Q8–Q15 in a 224-byte area and issue BL to `_rattle_darwin_start`. The proof checks
  argc, argv, envp, the addresses of the bounds and settings, the requested
  8 MiB stack and 100 KiB reserve, and the link address.
* A null top branches to the checked BRK at `_overflow`. Otherwise the
  wrapper sets the table address and size, switches stacks, installs
  the limit in X27, clears X28 and X29 and retains the C frame base in
  X22. Both pointer-table addresses must agree, so B.EQ skips the loop.
  The final BL must reach the entry thunk and set LR to the AND instruction.
* On normal return the AND writes X6 modulo 256 to W0. For a u8 this is
  the original result. The wrapper switches back to the C stack, restores
  all twenty saved registers and SP, and returns to C's original LR.
  The three retained test executables return 42, 167 and 37 respectively
  for strict subtraction by an immediate, subtraction of two arguments
  and minimum of two arguments.

## Boundaries

The model uses natural-number registers with 31 denoting SP. The same
bank has each vector register as two 64-bit halves from index 32 on, so
whatever may change a register between the save and the return may change
Q8–Q15 too. C only needs their low halves kept. `Exited` has both. It assumes
valid aligned machine inputs, a writable C frame above its stack limit,
and a loaded image that matches the verified file at the checked sites.
`Fits` excludes address wrap and requires a 4096-byte-aligned slide. The
helper data labels are checked by row, spelling, section and value.
They still require the actual mapped storage, write permission and
non-aliasing. The C save area and two settings writes use separate slot
banks. Only the executed path through the empty pointer table is modeled.

The C helper's contract supplies a stack top and limit or a null top,
return to the saved link, preservation of SP, X23 and saved slots, and
the ordinary platform ABI. Its allocator, signal and input processing
remain trusted. The thunk's input and output handoff is explicit in
`delivered` and `returned`. It assumes the call returns to LR with X6,
X22 and the saved slots available. The validator connects the thunk's
actual control flow and X6 to that handoff. Darwin and libSystem are
responsible for entering at LC_MAIN and converting main's W0 to the
process exit status. AnTT checks the return to C.

## X22 and the saved C frame

[Preserve.antt](Preserve.antt) checks the successful path through the
caller and child. It uses their actual instruction words. It validates
the proposed sequence of word indices from entry through BL, both
returns and, where applicable, the selected arm of the min/max branch.
The two stack guards follow their successful edges under the existing
caller's room precondition. Branch decisions use the MOVZ operands
and the CSET condition. The code pools are checked under a common slide.

`writes` is a register effect decoder for these validated instruction
families. Unknown classes fail the check. It deliberately overestimates
writes to register 31 when the architecture would discard a result.
`keeps22` proves preservation for arbitrary values written at each
instruction. `retains` also covers any ordering or repetition of the
words, including both arms. This projection only models register
destinations. The caller proof supplies control-flow and value semantics.

`finish` uses the actual X22 on return and loads twenty-eight words from
post-call bytes. It consumes the caller's byte snapshot, a separated
C frame and the initial saved words. Separation permits the frame to
lie either below or above the caller's write interval. Negative tests
include writes to X22 from either body and skipping an instruction.


`frameBytes` starts from an arbitrary byte store and overlays the twenty-eight
64-bit slot values produced by the actual prologue. `frameSaved` recovers
all aligned words from that image for 64-bit input registers.
`frameValid` proves byte validity and `untouched` protects all bytes outside
the C save area. Together with the caller snapshot and frame separation,
the byte proof removes the assumption that the Rattle code preserves
the slots. It still assumes the foreign helper respects its C caller.
