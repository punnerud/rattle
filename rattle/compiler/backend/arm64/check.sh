#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# check.sh OUT [--slow]: see README.md. RATTLE is the compiler and ANTT the prover. It fails on any surprise.
set -euo pipefail
[ $# -ge 1 ] || { echo "usage: RATTLE=... ANTT=... $0 OUT [--slow]" >&2; exit 2; }
: "${RATTLE:?the compiler}" "${ANTT:?the prover}"
here=$(cd "$(dirname "$0")" && pwd)
# First what takes seconds: a crate that began to depend on the target is named before the long part.
python3 -B "$here/targets.py"
python3 -B "$here/prove.py" "$@"
# prove.py takes the sources as for x86_64-linux. A Mac's own `rattle-prove` takes the library for aarch64-macos.
python3 -B "$here/targets.py" --prove "$1/library"
