# RattleForge's copy of rattle-wasm

This folder is a copy of [mikamika06/rattle-wasm](https://github.com/mikamika06/rattle-wasm) at commit
`eddf482896cb6552ec5566c951a60f856d181f8c`, under the Apache License 2.0 (see `LICENSE` and `NOTICE`).
It is not the original: RattleForge changed the files below. Every other file is as it was.

| File | Change |
|---|---|
| `src/wide.rs` | `BinaryOp::Min` and `BinaryOp::Max` for `u128` and `i128`, which were traps |
| `src/wide.rs` | `RoundingCast` from `u128` and `i128` to `f32` and `f64`, which was a trap. `Cast` to a float uses the same code; it went through two `f64` conversions and a sum, which can round more than once |
| `tests/wide.rs` | Tests for both |
| `tests/rattle/wide_extremes`, `tests/rattle/wide_floats` | New programs for `scripts/differential.sh` |
| `src/runtime.rs`, `src/compiler.rs`, `src/driver.rs` | Memory that a program gives back is kept in a list and used again. By [midagedev](https://github.com/midagedev), commit `4c210dd` of upstream's pull request 38, taken as it is but for a first line in each file |
| `tests/memory.rs`, `tests/threads.rs`, `docs/DESIGN.md` | The same author's tests and description of it |
| `src/call.rs`, `src/compiler.rs`, `src/driver.rs`, `src/main.rs`, `src/program.rs`, `src/report.rs` | A call of a function that an `extern "Rust"` block declares becomes a call of an import, module `foreign`, instead of a trap. The report counts these imports |
| `host/host.mjs` | The option `fileSystem` gives a program files of the caller's making; `stopped` is exported |
| `tests/foreign.rs` | Tests for the imports |
| `README.md` | Four rows of the support matrix |
| `NOTICE` | A paragraph that says this copy was changed |

## What the operations do

**Min and Max.** Upstream's interpreter defines them for integers only in `Mode::Strict`, so only that mode
has code here. `Minimum` and `Maximum` are defined only for floats there, so on 128-bit integers they
still trap.

**To a float.** If the high half is 0, wasm's own conversion of the low half rounds once. Otherwise the
number is shifted left until its top bit is set, the lowest bit of the top 64 is set if any bit below them
is, those 64 bits are converted, and the exponent is raised by a multiplication by a power of two, which is
exact or overflows to infinity. So it rounds once, to nearest, ties to even, as upstream's
`compiler/backend/codegen/quick/src/scalars/long/floats/rounding.rt` does. A signed number is converted by
its magnitude and then negated.

**Memory given back.** Before, only the block that was mapped last could be used again, and any other was
lost. So a program that kept taking larger blocks ran out of the 4 GiB, whatever it still used. The pull
request was not merged upstream when we took it on 22 December 2026; if upstream merges another version,
compare the two.

**Foreign functions.** Upstream's compiler calls AnTT, a Rust library, through C functions that `rattle shims`
writes. Whoever starts the module has to supply those imports with the same arguments, pointers being
addresses in the module's own memory. `tools/prover-wasm` does so with a second module. Function pointers to
C, and `extern "C"` blocks, still trap.

What still traps: saturating 128-bit sums, products and casts, checked products of signed values, 128-bit
widening products and funnel shifts, bit casts, and casts from floats to 128 bits.

## Checked on 22 December 2026

With the native compiler built from upstream `3237c1496` (sha256 `f33002fb...`), Node 22.24.0:

- `cargo test`: 75 of 75, 9 of them for memory given back.
- `wide_extremes` (1,392 lines) and `wide_floats` (2,110 lines): the module, upstream's interpreter and
  native x86-64 code print the same bytes.
- `scripts/differential.sh`: upstream's `tests/first_programs` 26 of 26 the same, `tests/rattle` 15 of 15,
  `tests/programs` 103 the same and 9 as declared, with the same 10 others as `docs/TESTING.md` lists.
  Upstream's other test folders: not run.
- `tools/frontend-wasm-trial.sh`: 7 of 7, see `PLAN.md`, section 3.
- `tools/browser-run`: see `PLAN.md`, section 3.

All of it was run again after the change to memory, with the results above.

## Checked again after the change to foreign functions, 22 December 2026

- `cargo test`: 77 of 77.
- `scripts/differential.sh`: the same counts as above for `tests/first_programs`, `tests/rattle` and
  `tests/programs`.
- `tools/frontend-wasm-trial.sh`: 7 of 7.
- `tools/browser-run`: not run again.
