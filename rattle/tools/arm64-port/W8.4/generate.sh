#!/usr/bin/env bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# generate.sh [RATTLE]: writes the generated crates under RATTLE/build/ as bootstrap/steps.sh's
# generate_sources does, in its order: table_listings (needs antt, from build/cargo-mac), logic_hashes
# (needs ../x86-model), then compiler_source. Stage 1's graph has table_listings and compiler_source;
# logic_hashes is written too because compiler_source's hash covers it (hash_compiler lists the full
# rattle's crates, and a missing root would make it hash the whole tree instead).
set -euo pipefail
cd "${1:-$(dirname "$0")/../../..}"
source bootstrap/mac-env.sh
export LC_ALL=C PATH=$PWD/build/cargo-mac/release:$PWD/build/cargo/release:$PATH
eval "$(sed -n '/^assembler() {/,/^}/p; /^name() {/,/^}/p; /^root() {/,/^}/p; /^dependencies() {/,/^}/p; /^crates() (/,/^)/p;
  /^hash_compiler() {/,/^}/p; /^model_header() {/,/^}/p; /^model_body() {/,/^}/p; /^write_call_table() {/,/^}/p;
  /^hash_logic() {/,/^}/p; /^hash_macos_logic() {/,/^}/p; /^generate_sources() {/,/^}/p' bootstrap/steps.sh)"
generate_sources
wc -c build/compiler/backend/abi/tables/listings/src/lib.rt build/compiler/proving/logic-hashes/src/lib.rt \
  build/compiler/cli/source-hash/src/lib.rt
