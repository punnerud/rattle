# Upstream test counts on Apple Silicon

Written by `table.py` from `targets.tsv`. One row is one target in one variant:
`-` is a test without variants, `baseline`, `dev`, `o3` and `o3_crates` are native code generators,
`interpret` runs the MIR with std's Linux calls and `interpret-darwin` with macOS's,
`without-o3` is a script without its -O3 steps, `linux-calls` is one that proves std with its Linux calls, and `darwin` and `darwin-dev` repeat a Linux-only test with macOS's value or C.

`Unrun` rows have no verdict yet. No `o3` row ran, since native -O3 is experimental and falls back to baseline code.

Every row is from one compiler, native arm64 (sha256 `0b512b27...`), and from the library, both of the sources of `33a097cb9`, and from the upstream tests of `3237c1496`. The runner compiles the small C runtime again each time it starts, so rows that ran later have a later one. Other fixes since then aren't in these numbers.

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
| tests/config | - | 4 | 2 | 1 | 1 |
| tests/config | baseline | 30 | 2 | 19 | 2 |
| tests/config | dev | 30 | 2 | 19 | 0 |
| tests/config | without-o3 | 2 | 0 | 0 | 0 |
| tests/deep | - | 0 | 0 | 1 | 0 |
| tests/dialect | - | 11 | 0 | 0 | 1 |
| tests/dialect | baseline | 161 | 0 | 0 | 0 |
| tests/dialect | dev | 161 | 0 | 0 | 0 |
| tests/dialect | interpret | 159 | 0 | 0 | 0 |
| tests/dialect | interpret-darwin | 104 | 55 | 0 | 0 |
| tests/dialect | o3 | 0 | 0 | 0 | 5 |
| tests/dialect | o3_crates | 0 | 0 | 0 | 5 |
| tests/dialect | without-o3 | 1 | 0 | 0 | 0 |
| tests/errors | - | 286 | 0 | 0 | 0 |
| tests/expansion | baseline | 4 | 0 | 0 | 0 |
| tests/expansion | dev | 4 | 0 | 0 | 0 |
| tests/expansion | interpret | 4 | 0 | 0 | 0 |
| tests/expansion | interpret-darwin | 0 | 4 | 0 | 0 |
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
| tests/files | interpret-darwin | 0 | 1 | 0 | 0 |
| tests/first_programs | baseline | 26 | 0 | 0 | 0 |
| tests/first_programs | dev | 26 | 0 | 0 | 0 |
| tests/first_programs | interpret | 26 | 0 | 0 | 0 |
| tests/first_programs | interpret-darwin | 0 | 26 | 0 | 0 |
| tests/language | - | 57 | 1 | 0 | 0 |
| tests/language | baseline | 157 | 0 | 0 | 0 |
| tests/language | darwin | 1 | 0 | 0 | 0 |
| tests/language | dev | 157 | 0 | 0 | 0 |
| tests/language | interpret | 152 | 0 | 0 | 0 |
| tests/language | interpret-darwin | 102 | 50 | 0 | 0 |
| tests/language | o3 | 0 | 0 | 0 | 27 |
| tests/language | o3_crates | 0 | 0 | 0 | 27 |
| tests/library | - | 5 | 0 | 0 | 0 |
| tests/library | baseline | 345 | 4 | 4 | 0 |
| tests/library | darwin | 3 | 0 | 0 | 0 |
| tests/library | darwin-dev | 3 | 0 | 0 | 0 |
| tests/library | dev | 345 | 4 | 4 | 0 |
| tests/library | interpret | 248 | 1 | 0 | 0 |
| tests/library | interpret-darwin | 38 | 211 | 0 | 0 |
| tests/library | o3 | 0 | 0 | 0 | 22 |
| tests/library | o3_crates | 0 | 0 | 0 | 22 |
| tests/main | baseline | 5 | 0 | 0 | 0 |
| tests/main | dev | 5 | 0 | 0 | 0 |
| tests/main | interpret | 5 | 0 | 0 | 0 |
| tests/main | interpret-darwin | 4 | 1 | 0 | 0 |
| tests/panic | baseline | 1 | 0 | 0 | 0 |
| tests/panic | dev | 1 | 0 | 0 | 0 |
| tests/panic | interpret | 1 | 0 | 0 | 0 |
| tests/panic | interpret-darwin | 1 | 0 | 0 | 0 |
| tests/programs | - | 19 | 1 | 0 | 1 |
| tests/programs | baseline | 112 | 3 | 4 | 1 |
| tests/programs | dev | 112 | 3 | 4 | 0 |
| tests/programs | interpret | 94 | 0 | 4 | 0 |
| tests/programs | interpret-darwin | 85 | 9 | 4 | 0 |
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
| tests/random | interpret-darwin | 0 | 1 | 0 | 0 |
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
| **All** | interpret-darwin | 360 | 366 | 4 | 0 |
| **All** | linux-calls | 0 | 1 | 0 | 0 |
| **All** | o3 | 0 | 0 | 2 | 78 |
| **All** | o3_crates | 0 | 0 | 2 | 78 |
| **All** | without-o3 | 6 | 0 | 0 | 0 |
| **All** | **all** | 3361 | 418 | 102 | 165 |

## Reasons for each fail and skip

### Real bug: 2 rows

- **fail**, macOS refuses to read or write 2 GiB or more at once, and std asked for that; std now does a part, as on Linux, but the compiler of this run was built before that; one built after it writes the 6 GB object, and stops at the link, which can't take 2 GiB or more: `config:large_code` (baseline), `config:large_code` (dev)

### Known gap in the port: 368 rows

- **fail**, 43 of its 45 programs passed, some of them after the limit, since the script went on; `cp` runs a verdict's program, which is x86-64 Linux code, and `assuming` makes one with an ELF image: `programs:variants_test` (linux-calls)
- **fail**, proves std with its libSystem calls, which have no contracts; a proved build on macOS takes std's Linux calls: `programs:variants_test`
- **fail**, runs a verdict's program, and a verdict only writes x86-64 Linux code, since no ARM64 backend is proved yet: `prover/files:inputs_test`
- **fail**, the interpreter does not know the libSystem calls of macOS's std; `interpret` uses std's Linux calls: `arrays/cloned:cloned` (interpret-darwin), `arrays/filled:filled` (interpret-darwin), `arrays/lent:lent` (interpret-darwin), `arrays/passed_back:passed_back` (interpret-darwin), `arrays/placed:results` (interpret-darwin), `arrays/placed:values` (interpret-darwin), `arrays/temporaries:temporaries` (interpret-darwin), `arrays/tiled:tiled` (interpret-darwin), `dialect/async_blocks:async_blocks` (interpret-darwin), `dialect/bounds/of_methods:of_methods` (interpret-darwin), `dialect/boxes/indexed:indexed` (interpret-darwin), `dialect/boxes:boxes` (interpret-darwin), `dialect/chained_arguments:chained_arguments` (interpret-darwin), `dialect/cloned_closures:cloned_closures` (interpret-darwin), `dialect/conditions/assertions:assertions` (interpret-darwin), `dialect/conditions:conditions` (interpret-darwin), `dialect/constants/text:text` (interpret-darwin), `dialect/corners:corners` (interpret-darwin), `dialect/downcasts:downcasts` (interpret-darwin), `dialect/dyn_ids:dyn_ids` (interpret-darwin), `dialect/dyn_impls:dyn_impls` (interpret-darwin), `dialect/early_return:early_return` (interpret-darwin), `dialect/elements:elements` (interpret-darwin), `dialect/empty_slices:empty_slices` (interpret-darwin), `dialect/erased_attributes:erased_attributes` (interpret-darwin), `dialect/executor:executor` (interpret-darwin), `dialect/field_order:field_order` (interpret-darwin), `dialect/function_addresses:function_addresses` (interpret-darwin), `dialect/function_pointers:function_pointers` (interpret-darwin), `dialect/inherent_impls:inherent_impls` (interpret-darwin), `dialect/lasting_cells:lasting_cells` (interpret-darwin), `dialect/late_temporaries:late_temporaries` (interpret-darwin), `dialect/lent_results:lent_results` (interpret-darwin), `dialect/locations:locations` (interpret-darwin), `dialect/long_arrays:long_arrays` (interpret-darwin), `dialect/macro_signs:macro_signs` (interpret-darwin), `dialect/module_paths:module_paths` (interpret-darwin), `dialect/moves:moves` (interpret-darwin), `dialect/nested_readers:nested_readers` (interpret-darwin), `dialect/objects/writers:writers` (interpret-darwin), `dialect/objects:objects` (interpret-darwin), `dialect/once:once` (interpret-darwin), `dialect/opened_boxes:opened_boxes` (interpret-darwin), `dialect/own_bounds:own_bounds` (interpret-darwin), `dialect/own_supertraits:own_supertraits` (interpret-darwin), `dialect/patterns/taken_apart:taken_apart` (interpret-darwin), `dialect/patterns:patterns` (interpret-darwin), `dialect/pinned_captures:pinned_captures` (interpret-darwin), `dialect/polls:polls` (interpret-darwin), `dialect/printing_closures:printing_closures` (interpret-darwin), `dialect/rs_files:rs_files` (interpret-darwin), `dialect/same_room:same_room` (interpret-darwin), `dialect/shown_pins:shown_pins` (interpret-darwin), `dialect/sizes:sizes` (interpret-darwin), `dialect/statement_calls:statement_calls` (interpret-darwin), `dialect/type_names/constants:constants` (interpret-darwin), `dialect/type_names:type_names` (interpret-darwin), `dialect/unsized_paths:unsized_paths` (interpret-darwin), `dialect/upcasts/in_numbers:in_numbers` (interpret-darwin), `dialect/upcasts/lengths:lengths` (interpret-darwin), `dialect/upcasts/narrowed:narrowed` (interpret-darwin), `dialect/upcasts:upcasts` (interpret-darwin), `dialect/written_futures:written_futures` (interpret-darwin), `expansion:crowded_name` (interpret-darwin), `expansion:format_order` (interpret-darwin), `expansion:late_imports` (interpret-darwin), `expansion:macro_writers` (interpret-darwin), `files/transfers:transfers` (interpret-darwin), `first_programs/bank:bank` (interpret-darwin), `first_programs/bowling_night:bowling_night` (interpret-darwin), `first_programs/dungeon_crawl:dungeon_crawl` (interpret-darwin), `first_programs/fraction_arithmetic:fraction_arithmetic` (interpret-darwin), `first_programs/game_of_life:game_of_life` (interpret-darwin), `first_programs/generic_search_tree:generic_search_tree` (interpret-darwin), `first_programs/grades:grades` (interpret-darwin), `first_programs/grocery_receipt:grocery_receipt` (interpret-darwin), `first_programs/library_loans:library_loans` (interpret-darwin), `first_programs/life:life` (interpret-darwin), `first_programs/lunar_lander:lunar_lander` (interpret-darwin), `first_programs/matrix_product:matrix_product` (interpret-darwin), `first_programs/maze:maze` (interpret-darwin), `first_programs/maze_solver:maze_solver` (interpret-darwin), `first_programs/meter_ring_buffer:meter_ring_buffer` (interpret-darwin), `first_programs/prime_explorer:prime_explorer` (interpret-darwin), `first_programs/rpn:rpn` (interpret-darwin), `first_programs/search_tree:search_tree` (interpret-darwin), `first_programs/sequences:sequences` (interpret-darwin), `first_programs/settings_parser:settings_parser` (interpret-darwin), `first_programs/shape_report:shape_report` (interpret-darwin), `first_programs/shapes:shapes` (interpret-darwin), `first_programs/tic_tac_toe:tic_tac_toe` (interpret-darwin), `first_programs/todo:todo` (interpret-darwin), `first_programs/weekly_timesheet:weekly_timesheet` (interpret-darwin), `first_programs/word_frequency:word_frequency` (interpret-darwin), `language/aligned:addresses` (interpret-darwin), `language/constants/array_rests:array_rests` (interpret-darwin), `language/constants/borrowed_fields:borrowed_fields` (interpret-darwin), `language/constants/forwarded_slices:forwarded_slices` (interpret-darwin), `language/constants/generic_statics:generic_statics` (interpret-darwin), `language/constants/kept_pointers:kept_pointers` (interpret-darwin), `language/constants/late_scalars:late_scalars` (interpret-darwin), `language/constants/needed_late:needed_late` (interpret-darwin), `language/constants/pointers:pointers` (interpret-darwin), `language/constants/promoted_numbers:promoted_numbers` (interpret-darwin), `language/derefs/temporary_arrays:temporary_arrays` (interpret-darwin), `language/derives/both_orders:both_orders` (interpret-darwin), `language/derives/conditions:conditions` (interpret-darwin), `language/forms/detours:detours` (interpret-darwin), `language/forms/plain:plain` (interpret-darwin), `language/futures/borrowed:borrowed` (interpret-darwin), `language/futures/closures:closures` (interpret-darwin), `language/futures/lent:lent` (interpret-darwin), `language/futures/many_awaits:many_awaits` (interpret-darwin), `language/futures/pinned_temporaries:pinned_temporaries` (interpret-darwin), `language/futures/suspends:suspends` (interpret-darwin), `language/futures/unmoved:unmoved` (interpret-darwin), `language/hidden/stores:stores` (interpret-darwin), `language/inference/long_body:long_body` (interpret-darwin), `language/inference:inference` (interpret-darwin), `language/lexical/raw_names:raw_names` (interpret-darwin), `language/long_tuples:long_tuples` (interpret-darwin), `language/macros/lines:lines` (interpret-darwin), `language/macros/offsets:offsets` (interpret-darwin), `language/macros/spelling:spelling` (interpret-darwin), `language/macros/statement_fragments:statement_fragments` (interpret-darwin), `language/macros/variables:variables` (interpret-darwin), `language/patterns/guarded_rests:guarded_rests` (interpret-darwin), `language/patterns/keys:keys` (interpret-darwin), `language/patterns/numbered_fields:numbered_fields` (interpret-darwin), `language/patterns/tags:gaps` (interpret-darwin), `language/patterns/tags:tags` (interpret-darwin), `language/patterns/wide_tags:wide_tags` (interpret-darwin), `language/pins/methods:methods` (interpret-darwin), `language/pins/set:set` (interpret-darwin), `language/pins/upcasts:upcasts` (interpret-darwin), `language/plain_drops:cleared` (interpret-darwin), `language/plain_drops:counted` (interpret-darwin), `language/plain_drops:parts` (interpret-darwin), `language/plain_drops:shown` (interpret-darwin), `language/rival_impls/promised:promised` (interpret-darwin), `language/rival_impls/promised_any:promised_any` (interpret-darwin), `language/tags/discriminants:discriminants` (interpret-darwin), `language/tags/many_loose:many_loose` (interpret-darwin), `language/tails:tails` (interpret-darwin), `library/bits:single_ones` (interpret-darwin), `library/collections:borrowed` (interpret-darwin), `library/collections:comparing` (interpret-darwin), `library/collections:editing` (interpret-darwin), `library/collections:ends` (interpret-darwin), `library/collections:extracting` (interpret-darwin), `library/collections:heap_batches` (interpret-darwin), `library/collections:impls` (interpret-darwin), `library/collections:lopsided` (interpret-darwin), `library/collections:methods` (interpret-darwin), `library/collections:reserving` (interpret-darwin), `library/collections:table_drops` (interpret-darwin), `library/collections:tables` (interpret-darwin), `library/collections:tree_hashes` (interpret-darwin), `library/collections:uneven_sets` (interpret-darwin), `library/errors:downcasts` (interpret-darwin), `library/errors:sources` (interpret-darwin), `library/floats:casts` (interpret-darwin), `library/floats:constants` (interpret-darwin), `library/floats:exp` (interpret-darwin), `library/floats:fused` (interpret-darwin), `library/floats:narrow` (interpret-darwin), `library/floats:orders` (interpret-darwin), `library/floats:parts` (interpret-darwin), `library/floats:remainders` (interpret-darwin), `library/floats:trig` (interpret-darwin), `library/floats:whole` (interpret-darwin), `library/formatting/arguments:atomic_pointers` (interpret-darwin), `library/formatting/arguments:constants` (interpret-darwin), `library/formatting/arguments:forwarding` (interpret-darwin), `library/formatting/arguments:functions` (interpret-darwin), `library/formatting/arguments:pointers` (interpret-darwin), `library/formatting/numbers:digits` (interpret-darwin), `library/formatting/numbers:float_pieces` (interpret-darwin), `library/formatting/numbers:integer_exponents` (interpret-darwin), `library/formatting:expect` (interpret-darwin), `library/formatting:exponents` (interpret-darwin), `library/formatting:holes` (interpret-darwin), `library/formatting:impls` (interpret-darwin), `library/formatting:lazy` (interpret-darwin), `library/formatting:opaque` (interpret-darwin), `library/formatting:options` (interpret-darwin), `library/formatting:panics` (interpret-darwin), `library/formatting:streams` (interpret-darwin), `library/formatting:unwrap` (interpret-darwin), `library/formatting:wide_prefix` (interpret-darwin), `library/forms:conversions` (interpret-darwin), `library/forms:mixed_lists` (interpret-darwin), `library/forms:shared_boxes` (interpret-darwin), `library/forms:targets` (interpret-darwin), `library/hashers:hashers` (interpret-darwin), `library/hints:sets` (interpret-darwin), `library/integers/mixed_signs:fitting` (interpret-darwin), `library/integers:byte_orders` (interpret-darwin), `library/integers:constant_divisors` (interpret-darwin), `library/integers:dense_matches` (interpret-darwin), `library/integers:euclid` (interpret-darwin), `library/integers:methods` (interpret-darwin), `library/integers:niches` (interpret-darwin), `library/integers:nonzero_casts` (interpret-darwin), `library/integers:nonzero_methods` (interpret-darwin), `library/integers:shared_arms` (interpret-darwin), `library/integers:short_loops` (interpret-darwin), `library/integers:signed_divisors` (interpret-darwin), `library/integers:unchecked` (interpret-darwin), `library/integers:wrapper_drops` (interpret-darwin), `library/integers:wrapper_methods` (interpret-darwin), `library/integers:wrappers` (interpret-darwin), `library/io:streams` (interpret-darwin), `library/io:unknown_codes` (interpret-darwin), `library/iterators:chunk_jumps` (interpret-darwin), `library/iterators:comparing` (interpret-darwin), `library/iterators:counting` (interpret-darwin), `library/iterators:hints` (interpret-darwin), `library/iterators:impls` (interpret-darwin), `library/iterators:inclusive` (interpret-darwin), `library/iterators:last_char` (interpret-darwin), `library/iterators:last_repeat` (interpret-darwin), `library/iterators:lent_chunk_jumps` (interpret-darwin), `library/iterators:methods` (interpret-darwin), `library/iterators:nth_char_index` (interpret-darwin), `library/iterators:overriding` (interpret-darwin), `library/iterators:passing` (interpret-darwin), `library/iterators:shown` (interpret-darwin), `library/locals:locals` (interpret-darwin), `library/locals:plain` (interpret-darwin), `library/net:addresses` (interpret-darwin), `library/net:patterns` (interpret-darwin), `library/operators:borrowed_bits` (interpret-darwin), `library/operators:impls` (interpret-darwin), `library/operators:methods` (interpret-darwin), `library/operators:mixed_order` (interpret-darwin), `library/operators:orders` (interpret-darwin), `library/operators:overflow_edges` (interpret-darwin), `library/operators:tags` (interpret-darwin), `library/operators:two_types` (interpret-darwin), `library/parsing:integers` (interpret-darwin), `library/parsing:radix` (interpret-darwin), `library/paths/c_text:borrowed_or_owned` (interpret-darwin), `library/paths/c_text:c_literals` (interpret-darwin), `library/paths/c_text:c_pointers` (interpret-darwin), `library/paths/c_text:terminated_vectors` (interpret-darwin), `library/paths:hashes` (interpret-darwin), `library/paths:owners` (interpret-darwin), `library/paths:paths` (interpret-darwin), `library/pointers/copy_on_write:copy_on_write` (interpret-darwin), `library/pointers:borrowed_objects` (interpret-darwin), `library/pointers:boxed_slices` (interpret-darwin), `library/pointers:empty_weak` (interpret-darwin), `library/pointers:forms` (interpret-darwin), `library/pointers:no_size` (interpret-darwin), `library/pointers:objects` (interpret-darwin), `library/pointers:raw_owners` (interpret-darwin), `library/pointers:rc` (interpret-darwin), `library/pointers:split_borrow` (interpret-darwin), `library/pointers:weak_forms` (interpret-darwin), `library/process:hooks` (interpret-darwin), `library/queues:exact_room` (interpret-darwin), `library/queues:first_capacities` (interpret-darwin), `library/queues:wrapped` (interpret-darwin), `library/raw_memory:addresses` (interpret-darwin), `library/raw_memory:boxed_room` (interpret-darwin), `library/raw_memory:constants` (interpret-darwin), `library/raw_memory:in_constants` (interpret-darwin), `library/raw_memory:kept` (interpret-darwin), `library/raw_memory:large_unaligned` (interpret-darwin), `library/raw_memory:more` (interpret-darwin), `library/raw_memory:raw_memory` (interpret-darwin), `library/raw_memory:rooms` (interpret-darwin), `library/raw_memory:unchecked` (interpret-darwin), `library/searching:borrowed_ends` (interpret-darwin), `library/searching:borrowed_keys` (interpret-darwin), `library/sequences:against_arrays` (interpret-darwin), `library/sequences:counts` (interpret-darwin), `library/sequences:disjoint` (interpret-darwin), `library/sequences:ended_matches` (interpret-darwin), `library/sequences:exact_chunks` (interpret-darwin), `library/sequences:impls` (interpret-darwin), `library/sequences:methods` (interpret-darwin), `library/sequences:part_counts` (interpret-darwin), `library/sequences:parts` (interpret-darwin), `library/sequences:remainders` (interpret-darwin), `library/sequences:repeats` (interpret-darwin), `library/sequences:rotations` (interpret-darwin), `library/sequences:shrinking` (interpret-darwin), `library/sequences:swaps` (interpret-darwin), `library/simd:division` (interpret-darwin), `library/slice_blocks:chunks_back` (interpret-darwin), `library/slots:arrays` (interpret-darwin), `library/slots:moves` (interpret-darwin), `library/sorting:moves` (interpret-darwin), `library/sorting:sorts` (interpret-darwin), `library/text:ascii` (interpret-darwin), `library/text:columns` (interpret-darwin), `library/text:cow` (interpret-darwin), `library/text:encodings` (interpret-darwin), `library/text:floats` (interpret-darwin), `library/text:in_place` (interpret-darwin), `library/text:positions` (interpret-darwin), `library/text:searches` (interpret-darwin), `library/text:text` (interpret-darwin), `library/threads:atomics` (interpret-darwin), `library/threads:detaching` (interpret-darwin), `library/threads:handles` (interpret-darwin), `library/threads:lazy` (interpret-darwin), `library/threads:locks` (interpret-darwin), `library/threads:parking` (interpret-darwin), `library/threads:pointers` (interpret-darwin), `library/threads:widths` (interpret-darwin), `library/time:clocks` (interpret-darwin), `library/time:seconds` (interpret-darwin), `library/time:spans` (interpret-darwin), `library/traits:boxed` (interpret-darwin), `library/traits:comparison_bounds` (interpret-darwin), `library/traits:counted_objects` (interpret-darwin), `library/traits:extend_bounds` (interpret-darwin), `library/traits:extend_impls` (interpret-darwin), `library/traits:hashed_once` (interpret-darwin), `library/traits:hashed_type_id` (interpret-darwin), `library/traits:hasher_defaults` (interpret-darwin), `library/traits:lent_objects` (interpret-darwin), `library/traits:usual` (interpret-darwin), `library/traits:written` (interpret-darwin), `library/values:black_box` (interpret-darwin), `library/values:const_calls` (interpret-darwin), `library/values:copies` (interpret-darwin), `library/values:edges` (interpret-darwin), `library/values:filtered_borrows` (interpret-darwin), `library/values:impls` (interpret-darwin), `library/values:methods` (interpret-darwin), `library/values:raw_waker` (interpret-darwin), `library/values:repeats` (interpret-darwin), `library/values:sources` (interpret-darwin), `library/values:swapping` (interpret-darwin), `library/values:temporaries` (interpret-darwin), `library/values:transmutes` (interpret-darwin), `library/values:waker` (interpret-darwin), `library/values:wrappers` (interpret-darwin), `library/vec:in_place` (interpret-darwin), `library/vec:in_static` (interpret-darwin), `library/vec:joined` (interpret-darwin), `library/vec:jumps` (interpret-darwin), `library/vec:no_room` (interpret-darwin), `library/vec:shifting` (interpret-darwin), `library/vec:to_array` (interpret-darwin), `library/vec:zeros` (interpret-darwin), `library/wide:arithmetic` (interpret-darwin), `library/wide:bits` (interpret-darwin), `library/wide:division` (interpret-darwin), `library/wide:overflowing` (interpret-darwin), `main:failure` (interpret-darwin), `programs/allowing/logs:logs` (interpret-darwin), `programs/allowing:allowing` (interpret-darwin), `programs/assembly:assembly` (interpret-darwin), `programs/ended:ended` (interpret-darwin), `programs/hello:hello` (interpret-darwin), `programs/levels/printing:printing` (interpret-darwin), `programs/mutex:mutex` (interpret-darwin), `programs/showing:showing` (interpret-darwin), `programs/writers:writers` (interpret-darwin), `random/sample:app` (interpret-darwin)

### Linux-only: 133 rows

- **fail**, calls tee and splice, which macOS lacks; its later checks did not run: `programs/linux/others:others` (baseline), `programs/linux/others:others` (dev)
- **fail**, checks the ELF imports step; the darwin row leaves that step out: `unproved:damaged_test`
- **fail**, declares variadic snprintf without its marker, which Apple's ABI needs; the darwin row has it: `ffi/values:values` (baseline), `ffi/values:values` (dev)
- **fail**, expects Linux's default probe count, hop limit and least buffer sizes: `programs/linux/options:options` (baseline), `programs/linux/options:options` (dev)
- **fail**, expects Linux's device number of /dev/null; the darwin row has macOS's: `library/io:extensions` (baseline), `library/io:extensions` (dev)
- **fail**, expects SIGSEGV from a guard page; macOS sends SIGBUS, as the darwin row checks: `ffi/overflow:overflow` (baseline), `ffi/overflow:overflow` (dev)
- **fail**, expects the executable to be patched in place, as ELF is; the darwin row leaves out that line: `unproved:incremental.baseline_test`, `unproved:incremental_test`
- **fail**, expects x86_64 and .so; the darwin row expects aarch64 and .dylib: `library/process:variables` (baseline), `library/process:variables` (dev), `library/process:variables` (interpret), `library/process:variables` (interpret-darwin)
- **fail**, its C helper calls glibc's clearenv; the darwin row replaces the call: `ffi/environment:cleared` (baseline), `ffi/environment:cleared` (dev), `ffi/environment:replaced` (baseline), `ffi/environment:replaced` (dev)
- **fail**, its C helper needs glibc's feature macros; the darwin row runs it with Darwin's: `ffi/callbacks:callbacks` (baseline), `ffi/callbacks:callbacks` (dev), `ffi/late_return:late_return` (baseline), `ffi/late_return:late_return` (dev), `ffi/two_words:two_words` (baseline), `ffi/two_words:two_words` (dev)
- **fail**, makes a file name that is not UTF-8, which APFS refuses; the darwin row uses UTF-8: `library/paths:tree` (baseline), `library/paths:tree` (dev)
- **fail**, makes a verdict with an ELF image: `prover/files:stale_test`
- **fail**, over 2 GiB of static data; macOS starts no program of 2 GiB or more of memory, in C either: `arrays/large:large` (baseline), `arrays/large:large` (dev), `config:large_data` (baseline), `config:large_data` (dev), `ffi/large:large` (baseline), `ffi/large:large` (dev)
- **fail**, passes 2.2 GB by value, which this port refuses to compile; over 2 GiB of static data; macOS starts no program of 2 GiB or more of memory, in C either: `ffi/large_values:large_values` (baseline), `ffi/large_values:large_values` (dev)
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
