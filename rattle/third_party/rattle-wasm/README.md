# WebAssembly (experimental)

A generator from Rattle's MIR to WebAssembly, and the files that run a module under Node. It is
experimental and unproved: no proof covers the generator, the host files or the code that comes out.

It is the generator of rattle-wasm as RattleForge has it; NOTICE and RATTLEFORGE-CHANGES.md are theirs.
Their web page, tests and documents aren't here. `compiler/backend/wasm` is a link to this folder.

## Use

From the tree's root, with a built `rattle` for arm64 macOS:

    RATTLE_BIN=... tools/rattle-mac/build.sh third_party/rattle-wasm/wasm.crates -o OUT/rattle-wasm
    rattle mir --target x86_64-linux ...          # for core, os, access, global, alloc, heap, std and NAME
    OUT/rattle-wasm --crate-name NAME --output NAME.wasm *.mir
    node third_party/rattle-wasm/host/node.mjs NAME.wasm

The library's MIR is made for x86_64-linux: std's Linux calls become imports of the module, which the
host files answer. Files are kept in the host's memory, not on disk.

## What differs from their copy

- A 64-bit address or length whose high half isn't zero stops the program. Before, the high half was
  dropped. The check is `rt.narrow` (`narrow` in src/compiler.rs, `define_narrow` in src/runtime.rs),
  and `at` in host/host.mjs for the addresses of system calls. Addresses are added in 64 bits first.
- A program with anything that has no code is refused when the module is built, with each such function
  and the reason. Before, it got a trap that stopped the program if it was reached.
- Refused in the same way: threads, `extern "C"` and `extern "Rust"` functions, and system calls that the
  host doesn't have (src/host_calls.rs, which has to list what host/host.mjs gives).
- The host refuses to start a module with a system call that it doesn't have, instead of answering ENOSYS.

## Not done

- Memory is 32-bit (4 GiB at most). `usize` stays 64 bits.
- The browser.
- The generator is in the Rust dialect.
