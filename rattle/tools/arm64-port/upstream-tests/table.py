# SPDX-License-Identifier: Apache-2.0
"""Write COUNTS.md and targets.tsv from the verdicts of suite.py and scripts.py.

    table.py OUT [--check]

Every fail and skip needs a reason below, or this exits 1. --check compares with the committed files.
"""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
STATUSES = ("pass", "fail", "skip", "unrun")
LINUX, O3, BUILD, BUG = "Linux-only", "native -O3 missing", "build infrastructure", "real bug"
GAP, SLOW = "known gap in the port", "timeout"
UCONTEXT = "its C helper needs glibc's feature macros; the darwin row runs it with Darwin's"
IMAGE = "over 2 GiB of static data; macOS starts no program of 2 GiB or more of memory, in C either"
IN_PLACE = "expects the executable to be patched in place, as ELF is; the darwin row leaves out that line"
# (label, detail) patterns. The first match counts.
REASONS = [
    (r"tests/ffi/large_values:.*", r".*is too large.*", GAP,
     "an expected refusal: it passes 2.2 GB to and from C by value, and on arm64 a call's frame may have at most 1 GiB, "
     "and upstream's x86-64 code takes the value; " + IMAGE),
    (r"tests/arrays/large:large|tests/config:large_data|tests/ffi/large:.*", r".*", LINUX, IMAGE),
    (r"tests/ffi/(callbacks|late_return|two_words):.*", r".*", LINUX, UCONTEXT),
    (r"tests/ffi/environment:.*", r".*", LINUX, "its C helper calls glibc's clearenv; the darwin row replaces the call"),
    (r"tests/ffi/overflow:.*", r".*138.*", LINUX, "expects SIGSEGV from a guard page; macOS sends SIGBUS, as the darwin row checks"),
    (r"tests/ffi/values:.*", r".*132.*", LINUX, "declares variadic snprintf without its marker, which Apple's ABI needs; the darwin row has it"),
    (r"tests/language/errors:target_test", r".*", LINUX, "the expected message names x86_64-linux; the darwin row names this target"),
    (r"tests/library/io:extensions", r".*", LINUX, "expects Linux's device number of /dev/null; the darwin row has macOS's"),
    (r"tests/library/paths:tree", r".*", LINUX, "makes a file name that is not UTF-8, which APFS refuses; the darwin row uses UTF-8"),
    (r"tests/library/process:variables", r".*", LINUX, "expects x86_64 and .so; the darwin row expects aarch64 and .dylib"),
    (r"tests/library/net:options", r".*", LINUX, "sends multicast from a loopback socket, which macOS refuses without IP_MULTICAST_IF"),
    (r"tests/programs/linux/options:.*", r".*", LINUX, "expects Linux's default probe count, hop limit and least buffer sizes"),
    (r"tests/programs/linux/others:.*", r".*", LINUX, "calls tee and splice, which macOS lacks; its later checks did not run"),
    (r"tests/programs/linux/tcp:.*", r".*", LINUX, "uses TCP_INFO, TCP_QUICKACK, TCP_USER_TIMEOUT and TCP_RTO_*, which macOS lacks"),
    (r"tests/unproved:incremental(\.baseline)?_test", r".*app .* differ.*", LINUX, IN_PLACE),
    (r"tests/unproved:damaged_test", r".*`imports` makes an ELF.*", LINUX, "checks the ELF imports step; the darwin row leaves that step out"),
    (r"tests/config:large_code", r".*can't (read|write) .*os error 22.*", BUG,
     "macOS refuses to read or write 2 GiB or more at once, and std asked for that; std now does a part, as on Linux, but the "
     "compiler of this run was built before that; one built after it writes dev's 6 GB object, and its link refuses it, since "
     "a section would reach 2 GiB; baseline's link was never tried with such a compiler"),
    (r"tests/prover:large_test", r".*ulimit: .*", LINUX, "sets an address limit that macOS refuses"),
    (r"tests/prover/files:stale_test", r".*`--image` is for x86_64-linux.*", LINUX, "makes a verdict with an ELF image"),
    (r"tests/prover/files:inputs_test", r".*cannot execute binar.*", GAP,
     "runs a verdict's program, and a verdict only writes x86-64 Linux code, since no ARM64 backend is proved yet"),
    (r"tests/programs:variants_test", r".*found 86 errors.*", GAP,
     "proves std with its libSystem calls, which have no contracts; a proved build on macOS takes std's Linux calls"),
    (r"tests/programs:variants_test", r"exit timeout after 14400 s: ", GAP,
     "43 of its 45 programs passed, some of them after the limit, since the script went on; `cp` runs a verdict's program, which "
     "is x86-64 Linux code, and `assuming` makes one with an ELF image"),
    (r"tests/unproved:stale_test", r".*-O3 is unavailable.*", O3, "stops at its first `build -O3`; its later checks did not run"),
    (r".*", r"(exit )?timeout after.*", SLOW, "took longer than the limit in the detail column"),
    (r"tests/config:limits(_run)?_test", r".*O3 declined.*", O3, "stops at its first -O3 build; its later checks did not run"),
    (r"tests/unproved:refusals_test", r".*-O3 is unavailable.*", O3, "stops at an -O3 option; its later checks did not run"),
    (r".*", r"needs an x86 processor.*", LINUX, "is x86 assembly and needs AVX-512"),
    (r".*", r"rewrites x86_64-linux.*|its generator targets.*", LINUX, "its tool targets x86_64-linux"),
    (r".*", r"joins an ELF image.*", LINUX, "joins an ELF image; tests/rattle-mac/library covers Mach-O libraries"),
    (r".*", r"macOS refuses `ulimit.*", LINUX, "sets a stack or address limit that macOS refuses"),
    (r".*", r"tests a script of Bazel's rules", BUILD, "tests a script of Bazel's rules, and the port does not use Bazel"),
    (r".*", r"reads Bazel's action graph", BUILD, "reads Bazel's action graph, and the port does not use Bazel"),
]


def rows(out):
    with (out / "verdicts.tsv").open(newline="") as stream:
        found = {tuple(r[:4]): r[4:] for r in list(csv.reader(stream, delimiter="\t"))[1:]}
    with (out / "scripts.tsv").open(newline="") as stream:
        for r in csv.reader(stream, delimiter="\t"):  # the last run counts
            found[tuple(r[:4])] = r[4:]
    for (suite, label, rule, variant), (status, detail) in sorted(found.items()):
        kind = why = "-"
        if status in ("fail", "skip"):
            kind, why = next(((k, w) for a, b, k, w in REASONS if re.fullmatch(a, label) and re.fullmatch(b, detail)), ("", ""))
        # Logs hold local paths.
        yield [suite, label, rule, variant, status, kind, why, re.sub(r"/[\w./-]*upstream-work/[\w./-]*/", "", detail)[:200]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = list(rows(args.output))
    bad = [r for r in data if r[4] in ("fail", "skip") and not r[5]]
    for r in bad:
        print("no reason:", *r, file=sys.stderr)
    text = ["# Upstream test counts on Apple Silicon", "", "Written by `table.py` from `targets.tsv`. One row is one target in one variant:",
            "`-` is a test without variants, `baseline`, `dev`, `o3` and `o3_crates` are native code generators,",
            "`interpret` runs the MIR with std's Linux calls and `interpret-darwin` with macOS's,",
            "`without-o3` is a script without its -O3 steps, `linux-calls` is one that proves std with its Linux calls, and `darwin` and `darwin-dev` repeat a Linux-only test with macOS's value or C.", "",
            "`Unrun` rows have no verdict yet. No `o3` row ran, since native -O3 is experimental and falls back to baseline code.", "",
            "Every row is from one compiler, native arm64 (sha256 `0b512b27...`), and from the library, both of the sources of `33a097cb9`, "
            "and from the upstream tests of `3237c1496`. The runner compiles the small C runtime again each time it starts, so rows that "
            "ran later have a later one. Other fixes since then aren't in these numbers.", "",
            "The `interpret-darwin` rows are newer: from a compiler (sha256 `31f294c4...`) and library of the sources of `2141df157`, "
            "whose `rattle interpret` has six of libSystem's functions. They ran on 23 and 24 December 2026.", "",
            "| Suite | Variant | Pass | Fail | Skip | Unrun |", "| --- | --- | ---: | ---: | ---: | ---: |"]
    counts = defaultdict(Counter)
    for r in data:
        for key in ((r[0], r[3]), ("~", r[3]), ("~", "~")):
            counts[key][r[4]] += 1
    for (suite, variant), c in sorted(counts.items()):
        name = "**All**" if suite == "~" else f"tests/{suite}"
        text.append(f"| {name} | {'**all**' if variant == '~' else variant} | " + " | ".join(str(c[s]) for s in STATUSES) + " |")
    text += ["", "## Reasons for each fail and skip"]
    for kind in (BUG, GAP, LINUX, O3, BUILD, SLOW):
        mine = [r for r in data if r[5] == kind]
        text += ["", f"### {kind[0].upper() + kind[1:]}: {len(mine)} {'row' if len(mine) == 1 else 'rows'}", ""]
        groups = defaultdict(list)
        for r in mine:
            groups[r[4], r[6]].append(f"`{r[1].removeprefix('tests/')}`" + ("" if r[3] == "-" else f" ({r[3]})"))
        text += [f"- **{status}**, {why}: {', '.join(names)}" for (status, why), names in sorted(groups.items())] or ["None in these rows."]
    table = "\n".join(text) + "\n"
    listing = "\n".join("\t".join(r) for r in [["suite", "label", "rule", "variant", "status", "category", "reason", "detail"], *data]) + "\n"
    for name, content in (("COUNTS.md", table), ("targets.tsv", listing)):
        if args.check:
            if (HERE / name).read_text() != content:
                sys.exit(f"{name} differs")
        else:
            (HERE / name).write_text(content)
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
