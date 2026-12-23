# Upstream test counts on Apple Silicon

Written by `table.py` from `targets.tsv`. One row is one target in one variant:
`-` is a test without variants, `baseline`, `dev`, `o3` and `o3_crates` are native code generators,
`interpret` runs the MIR with std's Linux calls and `interpret-darwin` with macOS's,
`without-o3` is a script without its -O3 steps, and `darwin` and `darwin-dev` repeat a Linux-only test with macOS's value or C.

`Unrun` rows have no verdict yet. No `o3` row ran, since native -O3 is experimental and falls back to baseline code.

| Suite | Variant | Pass | Fail | Skip | Unrun |
| --- | --- | ---: | ---: | ---: | ---: |
| tests/alignment | - | 0 | 0 | 12 | 0 |
| tests/arrays | baseline | 14 | 1 | 0 | 0 |
| tests/arrays | dev | 14 | 1 | 0 | 0 |
| tests/arrays | interpret | 12 | 0 | 0 | 0 |
| tests/arrays | interpret-darwin | 4 | 8 | 0 | 0 |
| tests/arrays | o3 | 0 | 0 | 0 | 3 |
| tests/arrays | o3_crates | 0 | 0 | 0 | 3 |
| tests/buffer_lists | baseline | 3 | 0 | 0 | 0 |
| tests/buffer_lists | dev | 3 | 0 | 0 | 0 |
| tests/config | - | 2 | 2 | 0 | 4 |
| tests/config | baseline | 30 | 1 | 19 | 3 |
| tests/config | dev | 30 | 1 | 19 | 1 |
| tests/deep | - | 0 | 0 | 1 | 0 |
| tests/dialect | - | 10 | 0 | 0 | 2 |
| tests/dialect | baseline | 161 | 0 | 0 | 0 |
| tests/dialect | dev | 161 | 0 | 0 | 0 |
| tests/dialect | interpret | 0 | 0 | 0 | 159 |
| tests/dialect | interpret-darwin | 0 | 0 | 0 | 159 |
| tests/dialect | o3 | 0 | 0 | 0 | 5 |
| tests/dialect | o3_crates | 0 | 0 | 0 | 5 |
| tests/errors | - | 286 | 0 | 0 | 0 |
| tests/expansion | baseline | 4 | 0 | 0 | 0 |
| tests/expansion | dev | 4 | 0 | 0 | 0 |
| tests/expansion | interpret | 0 | 0 | 0 | 4 |
| tests/expansion | interpret-darwin | 0 | 0 | 0 | 4 |
| tests/ffi | - | 1 | 0 | 7 | 1 |
| tests/ffi | baseline | 17 | 9 | 1 | 0 |
| tests/ffi | darwin | 8 | 0 | 0 | 0 |
| tests/ffi | darwin-dev | 8 | 0 | 0 | 0 |
| tests/ffi | dev | 17 | 9 | 1 | 0 |
| tests/ffi | o3 | 0 | 0 | 0 | 8 |
| tests/ffi | o3_crates | 0 | 0 | 0 | 8 |
| tests/files | - | 0 | 0 | 0 | 2 |
| tests/files | baseline | 4 | 0 | 0 | 0 |
| tests/files | dev | 4 | 0 | 0 | 0 |
| tests/files | interpret | 0 | 0 | 0 | 1 |
| tests/files | interpret-darwin | 0 | 0 | 0 | 1 |
| tests/first_programs | baseline | 26 | 0 | 0 | 0 |
| tests/first_programs | dev | 26 | 0 | 0 | 0 |
| tests/first_programs | interpret | 0 | 0 | 0 | 26 |
| tests/first_programs | interpret-darwin | 0 | 0 | 0 | 26 |
| tests/language | - | 57 | 1 | 0 | 0 |
| tests/language | baseline | 157 | 0 | 0 | 0 |
| tests/language | darwin | 1 | 0 | 0 | 0 |
| tests/language | dev | 157 | 0 | 0 | 0 |
| tests/language | interpret | 0 | 0 | 0 | 152 |
| tests/language | interpret-darwin | 0 | 0 | 0 | 152 |
| tests/language | o3 | 0 | 0 | 0 | 27 |
| tests/language | o3_crates | 0 | 0 | 0 | 27 |
| tests/library | - | 5 | 0 | 0 | 0 |
| tests/library | baseline | 345 | 4 | 4 | 0 |
| tests/library | darwin | 3 | 0 | 0 | 0 |
| tests/library | darwin-dev | 3 | 0 | 0 | 0 |
| tests/library | dev | 345 | 4 | 4 | 0 |
| tests/library | interpret | 0 | 0 | 0 | 249 |
| tests/library | interpret-darwin | 0 | 0 | 0 | 249 |
| tests/library | o3 | 0 | 0 | 0 | 22 |
| tests/library | o3_crates | 0 | 0 | 0 | 22 |
| tests/main | baseline | 5 | 0 | 0 | 0 |
| tests/main | dev | 5 | 0 | 0 | 0 |
| tests/main | interpret | 0 | 0 | 0 | 5 |
| tests/main | interpret-darwin | 0 | 0 | 0 | 5 |
| tests/panic | baseline | 1 | 0 | 0 | 0 |
| tests/panic | dev | 1 | 0 | 0 | 0 |
| tests/panic | interpret | 0 | 0 | 0 | 1 |
| tests/panic | interpret-darwin | 0 | 0 | 0 | 1 |
| tests/programs | - | 18 | 0 | 0 | 3 |
| tests/programs | baseline | 112 | 3 | 4 | 1 |
| tests/programs | dev | 112 | 3 | 4 | 0 |
| tests/programs | interpret | 0 | 0 | 4 | 94 |
| tests/programs | interpret-darwin | 0 | 0 | 4 | 94 |
| tests/programs | o3 | 0 | 0 | 2 | 12 |
| tests/programs | o3_crates | 0 | 0 | 2 | 12 |
| tests/prover | - | 1 | 0 | 0 | 37 |
| tests/prover | baseline | 21 | 0 | 0 | 0 |
| tests/prover | dev | 21 | 0 | 0 | 0 |
| tests/prover | interpret | 0 | 0 | 0 | 21 |
| tests/prover | interpret-darwin | 0 | 0 | 0 | 21 |
| tests/prover | o3 | 0 | 0 | 0 | 1 |
| tests/prover | o3_crates | 0 | 0 | 0 | 1 |
| tests/random | baseline | 1 | 0 | 0 | 0 |
| tests/random | dev | 1 | 0 | 0 | 0 |
| tests/random | interpret | 0 | 0 | 0 | 1 |
| tests/random | interpret-darwin | 0 | 0 | 0 | 1 |
| tests/rules | - | 2 | 0 | 11 | 1 |
| tests/runner | - | 6 | 0 | 0 | 1 |
| tests/unproved | - | 13 | 5 | 0 | 0 |
| tests/unproved | baseline | 1 | 0 | 0 | 1 |
| tests/unproved | darwin | 3 | 0 | 0 | 0 |
| tests/unproved | dev | 1 | 0 | 0 | 0 |
| tests/unproved | interpret | 0 | 0 | 0 | 1 |
| tests/unproved | interpret-darwin | 0 | 0 | 0 | 1 |
| **All** | - | 401 | 8 | 31 | 51 |
| **All** | baseline | 902 | 18 | 28 | 5 |
| **All** | darwin | 15 | 0 | 0 | 0 |
| **All** | darwin-dev | 11 | 0 | 0 | 0 |
| **All** | dev | 902 | 18 | 28 | 1 |
| **All** | interpret | 12 | 0 | 4 | 714 |
| **All** | interpret-darwin | 4 | 8 | 4 | 714 |
| **All** | o3 | 0 | 0 | 2 | 78 |
| **All** | o3_crates | 0 | 0 | 2 | 78 |
| **All** | **all** | 2247 | 52 | 99 | 1641 |

## Reasons for each fail and skip

### Real bug: 0 rows

None in these rows.

### Known gap in the port: 10 rows

- **fail**, an expected refusal: it passes 2.2 GB to and from C by value, and on arm64 a call's frame may have at most 1 GiB, and upstream's x86-64 code takes the value; over 2 GiB of static data; a C program with a 2.2 GB static does not start on macOS either: `ffi/large_values:large_values` (baseline), `ffi/large_values:large_values` (dev)
- **fail**, the interpreter does not know the libSystem calls of macOS's std; `interpret` uses std's Linux calls: `arrays/cloned:cloned` (interpret-darwin), `arrays/filled:filled` (interpret-darwin), `arrays/lent:lent` (interpret-darwin), `arrays/passed_back:passed_back` (interpret-darwin), `arrays/placed:results` (interpret-darwin), `arrays/placed:values` (interpret-darwin), `arrays/temporaries:temporaries` (interpret-darwin), `arrays/tiled:tiled` (interpret-darwin)

### Linux-only: 126 rows

- **fail**, calls tee and splice, which macOS lacks; its later checks did not run: `programs/linux/others:others` (baseline), `programs/linux/others:others` (dev)
- **fail**, checks the ELF imports step; the darwin row leaves that step out: `unproved:damaged_test`
- **fail**, declares variadic snprintf without its marker, which Apple's ABI needs; the darwin row has it: `ffi/values:values` (baseline), `ffi/values:values` (dev)
- **fail**, expects Linux's default probe count, hop limit and least buffer sizes: `programs/linux/options:options` (baseline), `programs/linux/options:options` (dev)
- **fail**, expects Linux's device number of /dev/null; the darwin row has macOS's: `library/io:extensions` (baseline), `library/io:extensions` (dev)
- **fail**, expects SIGSEGV from a guard page; macOS sends SIGBUS, as the darwin row checks: `ffi/overflow:overflow` (baseline), `ffi/overflow:overflow` (dev)
- **fail**, expects the executable to be patched in place, as ELF is; the darwin row leaves out that line: `unproved:incremental.baseline_test`, `unproved:incremental_test`
- **fail**, expects x86_64 and .so; the darwin row expects aarch64 and .dylib: `library/process:variables` (baseline), `library/process:variables` (dev)
- **fail**, its C helper calls glibc's clearenv; the darwin row replaces the call: `ffi/environment:cleared` (baseline), `ffi/environment:cleared` (dev), `ffi/environment:replaced` (baseline), `ffi/environment:replaced` (dev)
- **fail**, its C helper needs glibc's feature macros; the darwin row runs it with Darwin's: `ffi/callbacks:callbacks` (baseline), `ffi/callbacks:callbacks` (dev), `ffi/late_return:late_return` (baseline), `ffi/late_return:late_return` (dev), `ffi/two_words:two_words` (baseline), `ffi/two_words:two_words` (dev)
- **fail**, makes a file name that is not UTF-8, which APFS refuses; the darwin row uses UTF-8: `library/paths:tree` (baseline), `library/paths:tree` (dev)
- **fail**, over 2 GiB of static data; a C program with a 2.2 GB static does not start on macOS either: `arrays/large:large` (baseline), `arrays/large:large` (dev), `config:large_data` (baseline), `config:large_data` (dev), `ffi/large:large` (baseline), `ffi/large:large` (dev)
- **fail**, sends multicast from a loopback socket, which macOS refuses without IP_MULTICAST_IF: `library/net:options` (baseline), `library/net:options` (dev)
- **fail**, the expected message names x86_64-linux; the darwin row names this target: `language/errors:target_test`
- **fail**, uses TCP_INFO, TCP_QUICKACK, TCP_USER_TIMEOUT and TCP_RTO_*, which macOS lacks: `programs/linux/tcp:tcp` (baseline), `programs/linux/tcp:tcp` (dev)
- **skip**, is x86 assembly and needs AVX-512: `programs/assembly/avx512:avx512` (baseline), `programs/assembly/avx512:avx512` (dev), `programs/assembly/avx512:avx512` (interpret), `programs/assembly/avx512:avx512` (interpret-darwin), `programs/assembly/avx512:avx512` (o3), `programs/assembly/avx512:avx512` (o3_crates), `programs/assembly/avx512_copies:avx512_copies` (baseline), `programs/assembly/avx512_copies:avx512_copies` (dev), `programs/assembly/avx512_copies:avx512_copies` (interpret), `programs/assembly/avx512_copies:avx512_copies` (interpret-darwin), `programs/assembly/avx512_copies:avx512_copies` (o3), `programs/assembly/avx512_copies:avx512_copies` (o3_crates), `programs/assembly/avx512_instructions:avx512_instructions` (baseline), `programs/assembly/avx512_instructions:avx512_instructions` (dev), `programs/assembly/avx512_instructions:avx512_instructions` (interpret), `programs/assembly/avx512_instructions:avx512_instructions` (interpret-darwin), `programs/assembly/floats:floats` (baseline), `programs/assembly/floats:floats` (dev), `programs/assembly/floats:floats` (interpret), `programs/assembly/floats:floats` (interpret-darwin)
- **skip**, its tool targets x86_64-linux: `alignment:foreign_16_kib_test`, `alignment:foreign_4_gib_test`, `alignment:foreign_8_mib_test`, `alignment:hosted_16_kib_test`, `alignment:hosted_4_gib_test`, `alignment:hosted_8_mib_test`, `alignment:library_16_kib_test`, `alignment:library_4_gib_test`, `alignment:library_8_mib_test`, `alignment:standalone_16_kib_test`, `alignment:standalone_4_gib_test`, `alignment:standalone_8_mib_test`, `deep:steps_test`
- **skip**, joins an ELF image; tests/rattle-mac/library covers Mach-O libraries: `ffi/images:fixed`, `ffi/images:static`, `ffi/images:static_movable`, `ffi/library:baseline`, `ffi/library:c_main`, `ffi/library:o3`, `ffi/rust/host:host`
- **skip**, sets a stack or address limit that macOS refuses: `config:deeper_finishes` (baseline), `config:deeper_finishes` (dev), `config:deeper_fits_the_default` (baseline), `config:deeper_fits_the_default` (dev), `config:hosted_deeper_finishes` (baseline), `config:hosted_deeper_finishes` (dev), `config:hosted_deeper_fits_the_default` (baseline), `config:hosted_deeper_fits_the_default` (dev), `config:hosted_in_main_has_a_huge_limit` (baseline), `config:hosted_in_main_has_a_huge_limit` (dev), `config:hosted_in_main_has_no_limit` (baseline), `config:hosted_in_main_has_no_limit` (dev), `config:hosted_in_main_overflows_the_default` (baseline), `config:hosted_in_main_overflows_the_default` (dev), `config:hosted_in_main_retries_with_less` (baseline), `config:hosted_in_main_retries_with_less` (dev), `config:hosted_in_main_retries_with_the_default` (baseline), `config:hosted_in_main_retries_with_the_default` (dev), `config:hosted_in_thread_fits_the_default` (baseline), `config:hosted_in_thread_fits_the_default` (dev), `config:hosted_in_thread_overflows_the_default` (baseline), `config:hosted_in_thread_overflows_the_default` (dev), `config:in_main_has_a_huge_limit` (baseline), `config:in_main_has_a_huge_limit` (dev), `config:in_main_has_no_limit` (baseline), `config:in_main_has_no_limit` (dev), `config:in_main_overflows_the_default` (baseline), `config:in_main_overflows_the_default` (dev), `config:in_main_retries_with_less` (baseline), `config:in_main_retries_with_less` (dev), `config:in_main_retries_with_the_default` (baseline), `config:in_main_retries_with_the_default` (dev), `config:in_thread_fits_the_default` (baseline), `config:in_thread_fits_the_default` (dev), `config:in_thread_ignores_a_limit_above_memory` (baseline), `config:in_thread_ignores_a_limit_above_memory` (dev), `config:in_thread_overflows_the_default` (baseline), `config:in_thread_overflows_the_default` (dev), `ffi/threads:threads` (baseline), `ffi/threads:threads` (dev), `library/io:many_readers` (baseline), `library/io:many_readers` (dev), `library/pointers/heap:reclaimed` (baseline), `library/pointers/heap:reclaimed` (dev), `library/pointers/heap:refused` (baseline), `library/pointers/heap:refused` (dev), `library/pointers/heap:unclaimed` (baseline), `library/pointers/heap:unclaimed` (dev)

### Native -O3 missing: 4 rows

- **fail**, stops at an -O3 option; its later checks did not run: `unproved:refusals_test`
- **fail**, stops at its first -O3 build; its later checks did not run: `config:limits_run_test`, `config:limits_test`
- **fail**, stops at its first `build -O3`; its later checks did not run: `unproved:stale_test`

### Build infrastructure: 11 rows

- **skip**, reads Bazel's action graph, and the port does not use Bazel: `rules:proved_binary_test`, `rules:proved_foreign_test`, `rules:proved_library_test`, `rules:proved_o3_test`, `rules:proved_tests_test`, `rules:theorem_test`, `rules:unproved_binary_test`, `rules:unproved_foreign_test`, `rules:unproved_library_test`, `rules:unproved_o3_test`, `rules:unproved_tests_test`

### Timeout: 0 rows

None in these rows.
