# Darwin helper input sizing and C return

**Not checked today:** clang's helper has another layout, and [M7-validate](../M7-validate/) then assumes the full helper
contract.


The optional [prefix certificate](StartupPrefix.antt) checks the linked
`_rattle_darwin_start` instructions through the first input-buffer mmap and
the first bounds store. It uses the same observed Clang layout as the
[stack helper certificate](../M7-startup-helper). It does not compile C
or require a new program build.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --negative
```

Pass a retained portable entry project with Startup, a report and absolute
mounts. The command stages missing helper modules in a temporary copy. In
a validator, first select and stage StartupHelper. Then check
`prefix.supports(binary, symbols)` and call `prefix.stage(src, lib)` on a
supported layout. AnTT rechecks all words independently of the selector.
An unrecognized optional layout must be reported as skipped. A mandatory
prefix check must reject it.

## What the model checks

* `image` requires 60 words starting at the helper BL target, 21 words
  covering both input diagnostics, and the existing suffix and epilogue.
  These are RX fetches for all slides allowed by Startup.Fits. `paths`
  checks the TBNZ sign bit, early exits, loop back edges and error targets.
  `external` checks that the length calls agree on their BL destination
  and both mapping calls share a target.
* `request` relates the actual W0 count and X2 to the loop model.
  Input pairs are pointer and strlen result. `env-ok` and `args-ok`
  prove variable-length accumulation including every terminating byte.
  `accesses` checks arithmetic for the indexed environment lookahead
  through its final null slot and the post-indexed argument loads.
  `InputOK` enforces a nonnegative signed count, non-null string
  pointers, representable ranges and non-wrapping size arithmetic.
* For A arguments and E environment strings, the pointer array has
  8 × (A + E + 2) bytes. X20 excludes the final null slot. The ADD of
  9 supplies that slot and one extra byte. `region` proves the successful
  map branch and that X27 designates the first argument byte, with space
  for all strings. `preserved-inputs` checks the MOVs that put the
  bounds pointer into X22 and reserve into X28.
* `frames` relates the 160-byte frame to the wrapper's 224-byte frame.
  `restore` runs the STP/LDP words on abstract stack slots and checks
  X19–X30, SP, the return PC and the X0/X1 result pair. `suffix-return`
  connects that result to the existing successful stack model.
  `error-return` checks negative argc and input MAP_FAILED routes,
  the zero-result epilogue and the wrapper's BRK fetch.

## Assumptions

The lists abstract valid, stable pointer arrays and actual lengths of
accessible NUL-terminated strings. A non-null environment has a trailing
null pointer. List iteration specializes the decoded loop body and
branches. It does not prove the external strlen implementation or model
each byte read by that implementation. BL targets are checked for
consistency, while dyld bindings and external services remain trusted.

The C stack must have at least 384 aligned, writable bytes for the two
modeled frames plus room for external calls. The helper body must return
SP to its saved base and preserve the six slot pairs at offsets 64–159
as well as the caller's save area. The proof assumes returning diagnostics
and successful mappings with the stated dimensions. It does not model
the input-copy loops, signal setup or stack-size selection between this
prefix and the stack suffix. In particular the two blocks are checked
individually, with live-in register contracts at the suffix.
