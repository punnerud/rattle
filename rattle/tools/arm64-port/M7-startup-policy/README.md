# Darwin input copies and stack selection

**Not checked today:** clang's helper has another layout, and [M7-validate](../M7-validate/) then assumes the full helper
contract.


The optional [StartupPolicy certificate](StartupPolicy.antt) covers the
remaining 139 instructions between the [helper prefix](../M7-startup-prefix)
and [mapping and return](../M7-startup-helper). Use a retained portable
entry with absolute mounts, Startup and its original report.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --negative
```

Select and stage StartupHelper, then StartupPrefix. For this layout,
`policy.supports(binary, symbols)` checks four additional ranges and
`lib = policy.stage(src, lib)` adds the module. If the predicate fails,
skip an optional certificate explicitly or reject a required one.
A matching selector still requires successful kernel checking.

## What the certificate establishes

* `linked` checks RX fetches for all 269 words at offsets 0 through
  0x430 inclusive, for every permitted slide. `control` checks the
  destinations of the internal branches in these four ranges. `calls`
  checks the common strlen, memcpy and errno destinations. `names`
  checks the shifted ADRP/ADD addresses and file contents of
  `hw.memsize` and `RATTLE_STACK_BYTES`, including each final zero.
* `sources`, `loop` and `copies` relate the two count-down loops to
  ordered memcpy and pointer-store requests. For every source the
  requested range includes one trailing byte. The two null slots,
  starts of both pointer lists, first data byte and both data ends
  fit the allocation with the extra byte from the prefix calculation.
  `offsets` checks the six bounds destinations and temporary slot
  offsets. This is a request and address proof. Actual writes and
  the equality of bytes copied by libc are external.
* `constants` checks the 8 MiB default from startup, the 102400-byte
  reserve passing the unsigned comparison, SIGPIPE arguments, and
  the thread stack field at settings + 16. `request` takes observed
  Darwin results. A null or empty override uses the computed main
  size. Other overrides check the first byte, trailing byte, errno
  and unsigned value. `accepted` proves the main size satisfies the
  suffix's no-wrap condition and the thread size is at least 16 KiB
  under the stated RAM bound. The mapping code separately floors
  the main size. A soft limit above 1 TiB can win when machine memory
  is large enough, even though overrides are capped at 1 TiB.
* `policy-return` combines the input layout, policy result, guarded
  mapping and exact C return for an accepted request. Its last two
  components give Stack and Returns. `reason` and `policy-error`
  identify failed signal or invalid settings, the diagnostic join
  at +0x174, the zero result and the startup BRK. Input, mapping
  and protection errors retain the other modules' contracts.

## Assumptions

The register transfers, comparisons and call boundaries are specialized
models for these pinned instructions. Whole-function ARM semantics,
dyld bindings, C ABI compliance and external calls remain trusted.
Inputs and their measured lengths must be stable and readable. Assume
fresh writable nonoverlapping allocations, usable settings and bounds
storage, survival of saved registers, stack slots and loop state at
the specified call boundaries, and returning diagnostics. The model
takes register-width service observations, byte-valued initial/end
characters, 32-bit errno and RAM below 2^63. It checks the predicates
after strtoull and assumes libc supplies the observed parse. It does
not infer that arbitrary strings satisfy a decimal grammar. No kernel
or OS resource availability guarantee follows.
