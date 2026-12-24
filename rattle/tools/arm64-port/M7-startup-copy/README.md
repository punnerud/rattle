# Darwin input contents after the two copy loops

**Not checked today:** these proofs import those of [M7-startup-helper](../M7-startup-helper/), [-prefix](../M7-startup-prefix/) and
[-policy](../M7-startup-policy/), which nothing checks, and M7-validate leaves this out when
clang's helper has another layout, as it has now.


[StartupCopy.antt](StartupCopy.antt) executes the [checked
requests](../M7-startup-policy) over the existing
[DarwinMemory](../M7-memory) byte model. Run against a retained portable
entry with the original report, Startup and absolute mounts.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --negative
```

The driver stages missing helper modules in a temporary directory. For
integration, first select the supported helper, prefix and policy layouts
and stage those modules. Then call `input_copy.stage(src, lib)` and use
its returned library text. No additional compiler build or mount is
needed.

## Result

`verified` applies to arbitrary input lists, valid byte RAM, aligned
image slides allowed by Startup.Fits and representable input regions
separate from the 48-byte bounds table. X3 from the linked entry
supplies the table address. It combines `StartupPolicy.copies` with
`facts` to obtain `Checked`. Its component 3 is a `Layout` with these
properties.

* `argv` and `envp` recover bounds[0] and bounds[1], every pointer via
  an eight-byte little-endian load, each string byte including its
  terminating zero and each list's final null pointer. The copied
  strings have no earlier zero.
* `rest` recovers bounds[2..5] in order as the end of all strings,
  region base, first environment pointer slot and first data byte.
* `preserve` and `bytes` show that every modeled byte outside the
  written input interval and bounds table is unchanged and all final
  bytes remain in range. The extra byte at the end of the requested
  allocation is explicitly preserved in component 4 of `Checked`.

Each `phase` writes its bounds word, performs the ordered memcpy and
pointer-store pairs and writes a null pointer. `finish` writes the two
remaining word pairs in low-address order. The proof reads each source
from the memory **at that call**. Earlier writes preserve the source
because `Sources` requires every source byte through its terminator to
be outside both output ranges. Input strings can alias one another.
`Incoming` binds the pointer lists to the C arguments. Given protected
input vectors, `vectors` proves they still read back after execution,
including the environment terminator when envp is non-null.

## Boundary

This is a sequential refinement of the two accepted loop traces through
the last bounds store. Assume successful, accessible, sufficiently
aligned and fresh output mappings, valid input pointers and strings,
strlen returning the specified lengths and the observed instruction and
ABI behavior from StartupPolicy. The abstract libc transfer copies
exactly the specified bytes and leaves every other modeled byte
unchanged. External stack scratch and call-private writes are excluded
from this RAM view. There is no simultaneous writer. STP is modeled
as two word stores without an atomicity claim. The theorem does not
verify libc itself, the loader or subsequent writes by other code.

[Cases.antt](Cases.antt) instantiates both vectors with a shared source
string and places a nonzero sentinel in the spare byte. The seven
negative controls change the pointer stride, terminator, sentinel, two
bounds values and the two separation conditions.

## RAM at the end of startup

[StartupSettings.antt](StartupSettings.antt) adds an optional theorem
for the successful path up to the wrapper's call into the application.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --settings --negative
```

Stage StartupData and StartupMemory first, then use
`input_settings.stage(src, lib)` after `input_copy.stage`.
The `installed` theorem joins `StartupCopy.verified`,
`StartupPolicy.policy-return` and `StartupMemory.prepared`. Its first
two components describe one memory value, `ram`, after the ordered input
copies, the helper STR at +0x35c and both wrapper stores.

| Settings offset | Value read back in final RAM |
| --- | --- |
| 0 | Base of settings plus 128 bytes |
| 8 | 268435456 bytes |
| 16 | Thread stack size from the accepted policy, at least 16384 bytes |

The first two reads match the startup CPU's abstract settings bank.
Offset 16 comes from the helper and is recovered from concrete bytes.
The first two fields describe a region ending at or before the bounds
table. Both copied vectors, their null slots, payloads, six bounds words
and spare byte remain intact. All other modeled locations outside the
input writes, bounds words and first 24 settings bytes are unchanged.

The theorem requires StartupMemory.PageFit, a successful stack mapping
and protection result, and an input allocation disjoint from the full
settings region as well as the bounds table. It inherits the prefix
frame and ABI assumptions, including the scratch-slot reload of the
settings pointer. It assumes no additional writes to this projected RAM
while Darwin calls execute. It does not prove allocation success or
the absence of later application writes.

[SettingsCases.antt](SettingsCases.antt) distinguishes a main stack
override of 1 MiB from a soft limit of 8 KiB that rounds up to a 16 KiB
thread setting. The seven negative checks cover the pool address, main
and thread size confusion, missing minimum, wrong offset, altered
bounds and payload, and overlap with the settings region.
