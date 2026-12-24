# Upstream test counts on Apple Silicon

Written by `table.py` from `targets.tsv`. One row is one target in one variant:
`-` is a test without variants, `baseline`, `dev`, `o3` and `o3_crates` are native code generators,
`interpret` runs the MIR with std's Linux calls and `interpret-darwin` with macOS's,
`without-o3` is a script without its -O3 steps, `linux-calls` is one that proves std with its Linux calls, and `darwin` and `darwin-dev` repeat a Linux-only test with macOS's value or C.

`Unrun` rows have no verdict yet. No `o3` row ran, since native -O3 is experimental and falls back to baseline code.

Every row is from one compiler, native arm64 (sha256 `0b512b27...`), and from the library, both of the sources of `33a097cb9`, and from the upstream tests of `3237c1496`. The runner compiles the small C runtime again each time it starts, so rows that ran later have a later one. Other fixes since then aren't in these numbers.

The `interpret-darwin` rows are newer: from a compiler (sha256 `31f294c4...`) and library of the sources of `2141df157`, whose `rattle interpret` has six of libSystem's functions. They ran on 23 and 24 December 2026.

| Suite | Variant | Pass | Fail | Skip | Unrun |
| --- | --- | ---: | ---: | ---: | ---: |
| tests/alignment | - | 0 | 0 | 12 | 0 |
| tests/arrays | baseline | 14 | 1 | 0 | 0 |
| tests/arrays | dev | 14 | 1 | 0 | 0 |
| tests/arrays | interpret | 12 | 0 | 0 | 0 |
| tests/arrays | interpret-darwin | 12 | 0 | 0 | 0 |
| tests/arrays | o3 | 0 | 0 | 0 | 3 |
| tests/arrays | o3_crates | 0 | 0 | 0 | 3 |
| tests/buffer_lists | baseline | 3 | 0 | 0 | 0 |
| tests/buffer_lists | dev | 3 | 0 | 0 | 0 |
| tests/config | - | 4 | 2 | 1 | 1 |
| tests/config | baseline | 30 | 2 | 19 | 2 |
| tests/config | dev | 30 | 2 | 19 | 0 |
| tests/config | without-o3 | 2 | 0 | 0 | 0 |
| tests/deep | - | 0 | 0 | 1 | 0 |
| tests/dialect | - | 11 | 0 | 0 | 1 |
| tests/dialect | baseline | 161 | 0 | 0 | 0 |
| tests/dialect | dev | 161 | 0 | 0 | 0 |
| tests/dialect | interpret | 159 | 0 | 0 | 0 |
| tests/dialect | interpret-darwin | 159 | 0 | 0 | 0 |
| tests/dialect | o3 | 0 | 0 | 0 | 5 |
| tests/dialect | o3_crates | 0 | 0 | 0 | 5 |
| tests/dialect | without-o3 | 1 | 0 | 0 | 0 |
| tests/errors | - | 286 | 0 | 0 | 0 |
| tests/expansion | baseline | 4 | 0 | 0 | 0 |
| tests/expansion | dev | 4 | 0 | 0 | 0 |
| tests/expansion | interpret | 4 | 0 | 0 | 0 |
| tests/expansion | interpret-darwin | 4 | 0 | 0 | 0 |
| tests/ffi | - | 1 | 0 | 8 | 0 |
| tests/ffi | baseline | 17 | 9 | 1 | 0 |
| tests/ffi | darwin | 8 | 0 | 0 | 0 |
| tests/ffi | darwin-dev | 8 | 0 | 0 | 0 |
| tests/ffi | dev | 17 | 9 | 1 | 0 |
| tests/ffi | o3 | 0 | 0 | 0 | 8 |
| tests/ffi | o3_crates | 0 | 0 | 0 | 8 |
| tests/files | - | 2 | 0 | 0 | 0 |
| tests/files | baseline | 4 | 0 | 0 | 0 |
| tests/files | dev | 4 | 0 | 0 | 0 |
| tests/files | interpret | 1 | 0 | 0 | 0 |
| tests/files | interpret-darwin | 1 | 0 | 0 | 0 |
| tests/first_programs | baseline | 26 | 0 | 0 | 0 |
| tests/first_programs | dev | 26 | 0 | 0 | 0 |
| tests/first_programs | interpret | 26 | 0 | 0 | 0 |
| tests/first_programs | interpret-darwin | 26 | 0 | 0 | 0 |
| tests/language | - | 57 | 1 | 0 | 0 |
| tests/language | baseline | 157 | 0 | 0 | 0 |
| tests/language | darwin | 1 | 0 | 0 | 0 |
| tests/language | dev | 157 | 0 | 0 | 0 |
| tests/language | interpret | 152 | 0 | 0 | 0 |
| tests/language | interpret-darwin | 152 | 0 | 0 | 0 |
| tests/language | o3 | 0 | 0 | 0 | 27 |
| tests/language | o3_crates | 0 | 0 | 0 | 27 |
| tests/library | - | 5 | 0 | 0 | 0 |
| tests/library | baseline | 345 | 4 | 4 | 0 |
| tests/library | darwin | 3 | 0 | 0 | 0 |
| tests/library | darwin-dev | 3 | 0 | 0 | 0 |
| tests/library | dev | 345 | 4 | 4 | 0 |
| tests/library | interpret | 248 | 1 | 0 | 0 |
| tests/library | interpret-darwin | 249 | 0 | 0 | 0 |
| tests/library | o3 | 0 | 0 | 0 | 22 |
| tests/library | o3_crates | 0 | 0 | 0 | 22 |
| tests/main | baseline | 5 | 0 | 0 | 0 |
| tests/main | dev | 5 | 0 | 0 | 0 |
| tests/main | interpret | 5 | 0 | 0 | 0 |
| tests/main | interpret-darwin | 5 | 0 | 0 | 0 |
| tests/panic | baseline | 1 | 0 | 0 | 0 |
| tests/panic | dev | 1 | 0 | 0 | 0 |
| tests/panic | interpret | 1 | 0 | 0 | 0 |
| tests/panic | interpret-darwin | 1 | 0 | 0 | 0 |
| tests/programs | - | 19 | 1 | 0 | 1 |
| tests/programs | baseline | 112 | 3 | 4 | 1 |
| tests/programs | dev | 112 | 3 | 4 | 0 |
| tests/programs | interpret | 94 | 0 | 4 | 0 |
| tests/programs | interpret-darwin | 94 | 0 | 4 | 0 |
| tests/programs | linux-calls | 0 | 1 | 0 | 0 |
| tests/programs | o3 | 0 | 0 | 2 | 12 |
| tests/programs | o3_crates | 0 | 0 | 2 | 12 |
| tests/programs | without-o3 | 1 | 0 | 0 | 0 |
| tests/prover | - | 33 | 3 | 1 | 1 |
| tests/prover | baseline | 21 | 0 | 0 | 0 |
| tests/prover | dev | 21 | 0 | 0 | 0 |
| tests/prover | interpret | 21 | 0 | 0 | 0 |
| tests/prover | interpret-darwin | 21 | 0 | 0 | 0 |
| tests/prover | o3 | 0 | 0 | 0 | 1 |
| tests/prover | o3_crates | 0 | 0 | 0 | 1 |
| tests/random | baseline | 1 | 0 | 0 | 0 |
| tests/random | dev | 1 | 0 | 0 | 0 |
| tests/random | interpret | 1 | 0 | 0 | 0 |
| tests/random | interpret-darwin | 1 | 0 | 0 | 0 |
| tests/rules | - | 2 | 0 | 11 | 1 |
| tests/runner | - | 7 | 0 | 0 | 0 |
| tests/unproved | - | 13 | 5 | 0 | 0 |
| tests/unproved | baseline | 1 | 0 | 0 | 1 |
| tests/unproved | darwin | 3 | 0 | 0 | 0 |
| tests/unproved | dev | 1 | 0 | 0 | 0 |
| tests/unproved | interpret | 1 | 0 | 0 | 0 |
| tests/unproved | interpret-darwin | 1 | 0 | 0 | 0 |
| tests/unproved | without-o3 | 2 | 0 | 0 | 0 |
| **All** | - | 440 | 12 | 34 | 5 |
| **All** | baseline | 902 | 19 | 28 | 4 |
| **All** | darwin | 15 | 0 | 0 | 0 |
| **All** | darwin-dev | 11 | 0 | 0 | 0 |
| **All** | dev | 902 | 19 | 28 | 0 |
| **All** | interpret | 725 | 1 | 4 | 0 |
| **All** | interpret-darwin | 726 | 0 | 4 | 0 |
| **All** | linux-calls | 0 | 1 | 0 | 0 |
| **All** | o3 | 0 | 0 | 2 | 78 |
| **All** | o3_crates | 0 | 0 | 2 | 78 |
| **All** | without-o3 | 6 | 0 | 0 | 0 |
| **All** | **all** | 3727 | 52 | 102 | 165 |

## Reasons for each fail and skip

### Real bug: 2 rows

- **fail**, macOS refuses to read or write 2 GiB or more at once, and std asked for that; std now does a part, as on Linux, but the compiler of this run was built before that; one built after it writes dev's 6 GB object, and its link refuses it, since a section would reach 2 GiB; baseline's link was never tried with such a compiler: `config:large_code` (baseline), `config:large_code` (dev)

### Known gap in the port: 5 rows

- **fail**, 43 of its 45 programs passed, some of them after the limit, since the script went on; `cp` runs a verdict's program, which is x86-64 Linux code, and `assuming` makes one with an ELF image: `programs:variants_test` (linux-calls)
- **fail**, an expected refusal: it passes 2.2 GB to and from C by value, and on arm64 a call's frame may have at most 1 GiB, and upstream's x86-64 code takes the value; over 2 GiB of static data; macOS starts no program of 2 GiB or more of memory, in C either: `ffi/large_values:large_values` (baseline), `ffi/large_values:large_values` (dev)
- **fail**, proves std with its libSystem calls, which have no contracts; a proved build on macOS takes std's Linux calls: `programs:variants_test`
- **fail**, runs a verdict's program, and a verdict only writes x86-64 Linux code, since no ARM64 backend is proved yet: `prover/files:inputs_test`

### Linux-only: 130 rows

- **fail**, calls tee and splice, which macOS lacks; its later checks did not run: `programs/linux/others:others` (baseline), `programs/linux/others:others` (dev)
- **fail**, checks the ELF imports step; the darwin row leaves that step out: `unproved:damaged_test`
- **fail**, declares variadic snprintf without its marker, which Apple's ABI needs; the darwin row has it: `ffi/values:values` (baseline), `ffi/values:values` (dev)
- **fail**, expects Linux's default probe count, hop limit and least buffer sizes: `programs/linux/options:options` (baseline), `programs/linux/options:options` (dev)
- **fail**, expects Linux's device number of /dev/null; the darwin row has macOS's: `library/io:extensions` (baseline), `library/io:extensions` (dev)
- **fail**, expects SIGSEGV from a guard page; macOS sends SIGBUS, as the darwin row checks: `ffi/overflow:overflow` (baseline), `ffi/overflow:overflow` (dev)
- **fail**, expects the executable to be patched in place, as ELF is; the darwin row leaves out that line: `unproved:incremental.baseline_test`, `unproved:incremental_test`
- **fail**, expects x86_64 and .so; the darwin row expects aarch64 and .dylib: `library/process:variables` (baseline), `library/process:variables` (dev), `library/process:variables` (interpret)
- **fail**, its C helper calls glibc's clearenv; the darwin row replaces the call: `ffi/environment:cleared` (baseline), `ffi/environment:cleared` (dev), `ffi/environment:replaced` (baseline), `ffi/environment:replaced` (dev)
- **fail**, its C helper needs glibc's feature macros; the darwin row runs it with Darwin's: `ffi/callbacks:callbacks` (baseline), `ffi/callbacks:callbacks` (dev), `ffi/late_return:late_return` (baseline), `ffi/late_return:late_return` (dev), `ffi/two_words:two_words` (baseline), `ffi/two_words:two_words` (dev)
- **fail**, makes a file name that is not UTF-8, which APFS refuses; the darwin row uses UTF-8: `library/paths:tree` (baseline), `library/paths:tree` (dev)
- **fail**, makes a verdict with an ELF image: `prover/files:stale_test`
- **fail**, over 2 GiB of static data; macOS starts no program of 2 GiB or more of memory, in C either: `arrays/large:large` (baseline), `arrays/large:large` (dev), `config:large_data` (baseline), `config:large_data` (dev), `ffi/large:large` (baseline), `ffi/large:large` (dev)
- **fail**, sends multicast from a loopback socket, which macOS refuses without IP_MULTICAST_IF: `library/net:options` (baseline), `library/net:options` (dev)
- **fail**, sets an address limit that macOS refuses: `prover:large_test`
- **fail**, the expected message names x86_64-linux; the darwin row names this target: `language/errors:target_test`
- **fail**, uses TCP_INFO, TCP_QUICKACK, TCP_USER_TIMEOUT and TCP_RTO_*, which macOS lacks: `programs/linux/tcp:tcp` (baseline), `programs/linux/tcp:tcp` (dev)
- **skip**, is x86 assembly and needs AVX-512: `programs/assembly/avx512:avx512` (baseline), `programs/assembly/avx512:avx512` (dev), `programs/assembly/avx512:avx512` (interpret), `programs/assembly/avx512:avx512` (interpret-darwin), `programs/assembly/avx512:avx512` (o3), `programs/assembly/avx512:avx512` (o3_crates), `programs/assembly/avx512_copies:avx512_copies` (baseline), `programs/assembly/avx512_copies:avx512_copies` (dev), `programs/assembly/avx512_copies:avx512_copies` (interpret), `programs/assembly/avx512_copies:avx512_copies` (interpret-darwin), `programs/assembly/avx512_copies:avx512_copies` (o3), `programs/assembly/avx512_copies:avx512_copies` (o3_crates), `programs/assembly/avx512_instructions:avx512_instructions` (baseline), `programs/assembly/avx512_instructions:avx512_instructions` (dev), `programs/assembly/avx512_instructions:avx512_instructions` (interpret), `programs/assembly/avx512_instructions:avx512_instructions` (interpret-darwin), `programs/assembly/floats:floats` (baseline), `programs/assembly/floats:floats` (dev), `programs/assembly/floats:floats` (interpret), `programs/assembly/floats:floats` (interpret-darwin)
- **skip**, its tool targets x86_64-linux: `alignment:foreign_16_kib_test`, `alignment:foreign_4_gib_test`, `alignment:foreign_8_mib_test`, `alignment:hosted_16_kib_test`, `alignment:hosted_4_gib_test`, `alignment:hosted_8_mib_test`, `alignment:library_16_kib_test`, `alignment:library_4_gib_test`, `alignment:library_8_mib_test`, `alignment:standalone_16_kib_test`, `alignment:standalone_4_gib_test`, `alignment:standalone_8_mib_test`, `deep:steps_test`
- **skip**, joins an ELF image; tests/rattle-mac/library covers Mach-O libraries: `ffi/images:fixed`, `ffi/images:shared_test`, `ffi/images:static`, `ffi/images:static_movable`, `ffi/library:baseline`, `ffi/library:c_main`, `ffi/library:o3`, `ffi/rust/host:host`
- **skip**, sets a stack or address limit that macOS refuses: `config:deeper_finishes` (baseline), `config:deeper_finishes` (dev), `config:deeper_fits_the_default` (baseline), `config:deeper_fits_the_default` (dev), `config:hosted_deeper_finishes` (baseline), `config:hosted_deeper_finishes` (dev), `config:hosted_deeper_fits_the_default` (baseline), `config:hosted_deeper_fits_the_default` (dev), `config:hosted_in_main_has_a_huge_limit` (baseline), `config:hosted_in_main_has_a_huge_limit` (dev), `config:hosted_in_main_has_no_limit` (baseline), `config:hosted_in_main_has_no_limit` (dev), `config:hosted_in_main_overflows_the_default` (baseline), `config:hosted_in_main_overflows_the_default` (dev), `config:hosted_in_main_retries_with_less` (baseline), `config:hosted_in_main_retries_with_less` (dev), `config:hosted_in_main_retries_with_the_default` (baseline), `config:hosted_in_main_retries_with_the_default` (dev), `config:hosted_in_thread_fits_the_default` (baseline), `config:hosted_in_thread_fits_the_default` (dev), `config:hosted_in_thread_overflows_the_default` (baseline), `config:hosted_in_thread_overflows_the_default` (dev), `config:in_main_has_a_huge_limit` (baseline), `config:in_main_has_a_huge_limit` (dev), `config:in_main_has_no_limit` (baseline), `config:in_main_has_no_limit` (dev), `config:in_main_overflows_the_default` (baseline), `config:in_main_overflows_the_default` (dev), `config:in_main_retries_with_less` (baseline), `config:in_main_retries_with_less` (dev), `config:in_main_retries_with_the_default` (baseline), `config:in_main_retries_with_the_default` (dev), `config:in_thread_fits_the_default` (baseline), `config:in_thread_fits_the_default` (dev), `config:in_thread_ignores_a_limit_above_memory` (baseline), `config:in_thread_ignores_a_limit_above_memory` (dev), `config:in_thread_overflows_the_default` (baseline), `config:in_thread_overflows_the_default` (dev), `ffi/threads:threads` (baseline), `ffi/threads:threads` (dev), `library/io:many_readers` (baseline), `library/io:many_readers` (dev), `library/pointers/heap:reclaimed` (baseline), `library/pointers/heap:reclaimed` (dev), `library/pointers/heap:refused` (baseline), `library/pointers/heap:refused` (dev), `library/pointers/heap:unclaimed` (baseline), `library/pointers/heap:unclaimed` (dev)

### Native -O3 missing: 4 rows

- **fail**, stops at an -O3 option; its later checks did not run: `unproved:refusals_test`
- **fail**, stops at its first -O3 build; its later checks did not run: `config:limits_run_test`, `config:limits_test`
- **fail**, stops at its first `build -O3`; its later checks did not run: `unproved:stale_test`

### Build infrastructure: 13 rows

- **skip**, reads Bazel's action graph, and the port does not use Bazel: `rules:proved_binary_test`, `rules:proved_foreign_test`, `rules:proved_library_test`, `rules:proved_o3_test`, `rules:proved_tests_test`, `rules:theorem_test`, `rules:unproved_binary_test`, `rules:unproved_foreign_test`, `rules:unproved_library_test`, `rules:unproved_o3_test`, `rules:unproved_tests_test`
- **skip**, tests a script of Bazel's rules, and the port does not use Bazel: `config:checked_test`, `prover/dev:dev_test`

### Timeout: 0 rows

None in these rows.
