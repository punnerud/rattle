#!/bin/bash
# M4.1: the release that .github/workflows/stage2-x86.yml downloads. For the integrator to run; agents
# create no releases. It checks the binary's sha256 first, and uploads it under the asset name the
# workflow asks for.
#   make-release.sh [ELF]   (default: scratch/w9-W9.1/stage2/rattle)
set -euo pipefail
elf=${1:-/Volumes/StorSSD/rattle/scratch/w9-W9.1/stage2/rattle}
sha=94eab04dea98b954ae70ff6ef045d3c500146c768eff7264323b5bdd5325187b
tag=stage2-x86_64-linux-2026-12-19
asset=rattle-stage2-x86_64-linux
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
cp "$elf" "$dir/$asset"
echo "$sha  $dir/$asset" | shasum -a 256 --check

gh release create "$tag" "$dir/$asset" \
  --repo punnerud/rattle-mpe \
  --target 9b80a34b649aa14e64b82b2c9500079e2be75c67 \
  --prerelease \
  --title "Stage 2 rattle (full CLI with the prover), x86-64 Linux, built on arm64 macOS, 2026-12-19" \
  --notes "W9.1's stage 2: the whole \`rattle\` command (209 crates: prover, O3 and quick generators) compiled on an M3 Pro by the native stage 1 (W6.3, arm64 Mach-O emitting x86-64), linked with \`link --unproved --image\` against the musl image that Cargo cross-built on the Mac. Static-pie x86-64 Linux ELF, 134,031,120 bytes, sha256 \`$sha\`. Its sources are those of the target commit (compiler_source hash 21184f3b0d99dd6d). Unproved build: no verdict covers this binary. Run by .github/workflows/stage2-x86.yml; measurements in rattle/tools/arm64-port/M4.1/README.md."
