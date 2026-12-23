# Full CLI fixed point on Apple Silicon

Use the same trusted, unchanged build tree and runtime cache throughout.
The bootstrap compiler produces the first full CLI in `WORK`. Run
`check-rebuild.py WORK CACHE REPLAY` to compile the same tree with that CLI.
The cross-version comparison may fail even when the cold build completed.
Investigate any differences independently. This test makes no assertion
about equality with the bootstrap compiler.

After reviewing the replay's linked object and recording its SHA-256, run

    python3 check-fixpoint.py WORK CACHE REPLAY NEW_OUTPUT --object-sha256 SHA256

The script checks the replay report and digest, then links stage 2 with
the native release's arm64 flags, shim objects and pinned runtime archive.
It verifies the signature and runs `--help` before starting the two-job
stage 3 build in a fresh store. Both executables use the basename `rattle`.
The script rejects differences in any crate interface, codegen interface,
object, linked compiler object or signed CLI, including format headers.

Keep the original absolute source paths and Xcode toolchain. The test
assumes trusted build tools and inputs. The two stages share native
runtime objects. Byte equality checks compiler self-reproduction only.

## Local result

On 21 December 2026 the Quick-enabled build from [80de3b358](https://github.com/punnerud/rattle-mpe/commit/80de3b358b93017c72f983d30b2c3b1437f93202)
produced a full CLI that rebuilt the same source tree on Apple Silicon.
We rechecked the retained stage 2 and 3 files directly and verified both
signatures with `codesign --verify`.

| Compared across stages 2 and 3 | Result |
| --- | --- |
| Interfaces, codegen interfaces and objects | 210 of each, 630 of 630 identical |
| Linked compiler object | Identical, SHA-256 `1c411430adcb26d1f59a2e6e2405c5bbaba439a577aa42426ba2438127beb070` |
| Signed CLI | Identical, 117,322,872 bytes, SHA-256 `b2b75b4916fe860222a1622f29c1edbcf8e4edbdabb227df6856143cdc83f16c` |

The earlier CLI that built stage 2 had SHA-256
`4017de8aedfd82627b5d2c9a09979bc064b93b16371e693cc50dec334b3ffbcb`.
Stage 3 resumed in its own store after an interruption. Each store's log
records a successful completion for all 630 outputs under the keys in its
final report. Both builds shared native runtime inputs and toolchain on one Mac.
[Independent CI reproduction](../../../.github/workflows/mac-reproduce.yml)
remains open. The [58-crate bootstrap result](../../docs/ARM64-MACOS.md)
covers a different compiler.
