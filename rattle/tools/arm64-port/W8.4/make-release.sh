#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# make-release.sh C2 TREE_TGZ OUTDIR [--create]: puts the release assets for .github/workflows/w8-ddc.yml in
# OUTDIR: c2-arm64-emitting-x86_64-linux (C2), w8.4-tree.tar.gz (the W8.4 tree, see TREE.md) and SHA256SUMS.
# It checks C2's and the tree's sha256 against the pinned values (C2_SHA256, TREE_SHA256 below or in the
# environment) and that C2 is an x86-64 ELF. With --create it then makes the GitHub release (the integrator's
# step; W8.4 itself never runs it):
#
#   gh release create "$TAG" --repo punnerud/rattle-mpe --target arm64-macos --prerelease \
#     --title "W8.4: C2 and the DDC tree" --notes-file OUTDIR/NOTES OUTDIR/c2-arm64-emitting-x86_64-linux \
#     OUTDIR/w8.4-tree.tar.gz OUTDIR/SHA256SUMS
set -euo pipefail
[ $# -ge 3 ] || { echo "usage: make-release.sh C2 TREE_TGZ OUTDIR [--create]" >&2; exit 2; }
c2=$1 tree=$2 out=$3 create=${4:-}
TAG=${TAG:-w8.4-c2-2026-12-19}
REPO=${REPO:-punnerud/rattle-mpe}
C2_SHA256=${C2_SHA256:-2cb13735a80bdacaafec96daece928e2bc38e4881c73c9984b32b16042bbc235}
TREE_SHA256=${TREE_SHA256:-a406880d8837ea2368b78c4c84642883f711ee8a972eeb8f51fadf7ce6dd15f4}
sum() { shasum -a 256 "$1" | cut -d' ' -f1; }

[ "$(sum "$c2")" = "$C2_SHA256" ] || { echo "error: $c2 is not C2 ($C2_SHA256)" >&2; exit 1; }
[ "$(sum "$tree")" = "$TREE_SHA256" ] || { echo "error: $tree is not the W8.4 tree ($TREE_SHA256)" >&2; exit 1; }
# ELF, 64-bit, little-endian, e_machine 0x3e (x86-64).
[ "$(od -An -t x1 -N 5 "$c2" | tr -d ' \n')" = 7f454c4602 ] || { echo "error: $c2 is not a 64-bit ELF" >&2; exit 1; }
[ "$(od -An -t x1 -j 18 -N 2 "$c2" | tr -d ' \n')" = 3e00 ] || { echo "error: $c2 is not x86-64" >&2; exit 1; }

mkdir -p "$out"
cp "$c2" "$out/c2-arm64-emitting-x86_64-linux"
cp "$tree" "$out/w8.4-tree.tar.gz"
(cd "$out" && shasum -a 256 c2-arm64-emitting-x86_64-linux w8.4-tree.tar.gz > SHA256SUMS && cat SHA256SUMS)
cat > "$out/NOTES" <<EOT
W8.4 (diverse double-compiling): C2, an x86-64 Linux ELF of the arm64-emitting compiler
(2a2075b + W6.1's patch + W6.3's source fixes + W6.1's relocations fix + W8.4's SUBTRACTOR fix, compiler_source as generate.sh writes it, 27328e0ba6a8bbad), built on
the Mac by the native stage 1 (sha256 6678f0ef...3829); and the W8.4 tree (HEAD 3bff858 + W6.1's patch + the relocations fix + W8.4's SUBTRACTOR fix +
aarch64-macos in 47 crates' #![targets], generated crates included; rattle/tools/arm64-port/W8.4/TREE.md).
Unproved, unaudited. For .github/workflows/w8-ddc.yml.
EOT
if [ "$create" = --create ]; then
  gh release create "$TAG" --repo "$REPO" --target arm64-macos --prerelease --title "W8.4: C2 and the DDC tree" \
    --notes-file "$out/NOTES" "$out/c2-arm64-emitting-x86_64-linux" "$out/w8.4-tree.tar.gz" "$out/SHA256SUMS"
fi
