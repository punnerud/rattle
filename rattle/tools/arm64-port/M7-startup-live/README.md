# One memory from Darwin inputs to a checked exit

**Not checked today:** clang's helper has another layout, and [M7-validate](../M7-validate/) then assumes the full helper
contract.


[StartupLive.antt](StartupLive.antt) and [LiveLaunch.antt](LiveLaunch.antt)
compose the input and stack certificates with the signed entry's Launch
proof. The extension uses one initial byte function. The caller cannot
supply an independent post-helper memory, top, limit or return address.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --negative
```

Use a retained portable entry with its report and absolute mounts,
including StartupData, StartupMemory, Preserve and Launch. The check
uses a temporary project. It requires the recognized helper layout and
checks the actual image hash against the retained report. In the driver,
call `live.stage(src, lib, top)` after StartupSettings.

## Composition

1. `Plan` supplies the slide, entry registers, prior bytes, input lists,
   input and stack mapping addresses, service observations and selected
   size. `World` requires the selected size to match the policy, binds
   the C pointers and strings to those bytes and orders the modeled
   allocations above DATA, below the application stack and below the C
   frame. This ordering is one sufficient configuration.
2. `text` maps the file-backed TEXT prefix using each signed image
   byte modulo 256. `start` then applies the loader's DATA zero-fill
   model. `advance` applies the actual copy traces and the three
   settings stores and recovers the C return from the saved helper
   slots. It checks all input pointer loads against the initial vectors.
3. `launch-env` supplies Launch with the copied bytes and thread
   setting already installed. The existing Launch certificate writes
   the two remaining settings fields and materializes the wrapper save
   area in the same memory. `through-live` proves the exit byte,
   register restoration, zero-fill and preservation of all linked TEXT
   bytes, settings fields, bounds, input vectors and copied strings
   across both stack frames. `LiveResult` component 2 gives those
   post-call memory properties. Component 3 gives the helper result.
4. In the native replay, add `live.TYPED_IMPORTS` to the typed header
   and append `live.typed()` after Joined and the helper imports.
   [TypedLive.antt](TypedLive.antt) invokes `checked-launch` using the
   same bytes and rewrites its status to use the actual helper X0/X1.
   The returned pair exposes both Checked and LiveResult. The concrete
   invocation is `checked-concrete-live`. The standalone portable check
   exercises VLib's counterpart `concrete-live` without compiling native
   MIR contracts.

## Witness and limits

At slide 16384 both input lists point to one string, `X=A`. The
observations describe a successful signal setup, 32 GiB RAM, an 8 MiB
soft stack limit, no override, fresh mappings and successful protection.
The copied pointers and strings start at 64 GiB and 64 GiB + 32. The
last data bound is 64 GiB + 40. The first byte of TEXT is still 0xcf
after the application returns. The negative cases change the thread
setting, bounds, copied pointers, first TEXT byte, status or separation.

This is a satisfiable model witness. It assumes the loader and OS
provide usable separate mappings and that all observed libc calls
fulfill the input and helper contracts. It projects away unrelated
external writes and scratch memory. The component proofs' instruction
models and trusted boundaries still apply. It does not execute Darwin,
derive service observations from OS state or prove that every possible
process layout satisfies this ordering.
