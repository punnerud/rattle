# SPDX-License-Identifier: Apache-2.0
"""Where the crates of the baseline and of Quick make code from bytes and not from their assembler: `Code::new` and `Code::checked`.

`object::Code` takes any bytes, as in the original. A routine is closed otherwise: `assembler` takes only instructions, and what
isn't the encoder's is made of `runtime_words::Word`, which no other crate can make. So each other use of these two functions is
listed in raw_code.tsv with its reason, and a run fails if the sources have one that isn't. It reads the sources' text. It proves
nothing, and a name that hides `Code` from it is refused only in the forms below.

    python3 raw_code.py    prints the uses that aren't listed, and those that are gone"""
import collections, os, re, sys

HERE = os.path.dirname(os.path.realpath(__file__))
BACKEND = os.path.dirname(HERE)
RECORD = HERE + "/raw_code.tsv"
FOLDERS = ("runtime/src", "runtime/words/src", "abi/ffi/hosted/src", "abi/ffi/adapters/src", "abi/tables/src", "codegen/src",
           "codegen/quick/src", "codegen/quick/emission/src", "codegen/quick/ir/src", "codegen/quick/machine/src",
           "codegen/quick/rules/src", "codegen/quick/stages/src", "codegen/quick/sweeping/src")
# A file here takes the place of the one with the same path in the backend, as in the build. It's named as that one is.
OVER = "arm64/over/compiler/backend"
# `Code` under another name counts too, and so does decoding one from bytes. A.B.Code is a path in a proof and not in code.
USE = re.compile(r"\bCode\s*(?:::\s*<[^>]*>\s*)?::\s*(?:new|checked|decode)\b|\bCode\s*>\s*::\s*\w+|(?<!\.)\bCode\s+as\s+\w+|=\s*(?:object\s*::\s*)?Code\s*;")
TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', re.S)


def uses(backend=BACKEND):
    """How often each function does it, by file and function."""
    files = {}
    for root in (backend, f"{backend}/{OVER}"):
        for folder in FOLDERS:
            for down, _, names in os.walk(f"{root}/{folder}"):
                for name in names:
                    path = os.path.join(down, name)
                    if name.endswith(".rt"): files[os.path.relpath(path, root)] = path
    found = collections.Counter()
    for file in sorted(files):
        text = TOKEN.sub(" ", open(files[file]).read())
        for use in USE.finditer(text):
            before = re.findall(r"\bfn\s+(\w+)", text[:use.start()])
            found[file, before[-1] if before else "-"] += 1
    return found


def listed(record=RECORD):
    rows = [line.rstrip("\n").split("\t") for line in open(record) if line.strip() and not line.startswith("#")]
    for row in rows:
        if len(row) != 4 or not row[3].strip(): raise SystemExit(f"raw_code.tsv: a use needs a file, a function, a count and a reason: {row}")
    return {(file, function): int(count) for file, function, count, _ in rows}


def differs(backend=BACKEND, record=RECORD):
    """What is wrong, as text, or nothing."""
    found, known = uses(backend), listed(record)
    more = [f"{file}: {function} makes code from bytes {n} times, and {known.get((file, function), 0)} are listed"
            for (file, function), n in sorted(found.items()) if n > known.get((file, function), 0)]
    gone = [f"{file}: {function} does so {found[file, function]} times, and {n} are listed"
            for (file, function), n in sorted(known.items()) if n > found[file, function]]
    return "\n".join(more + gone)


if __name__ == "__main__":
    said = differs()
    print(said or f"{sum(uses().values())} uses, all listed")
    sys.exit(bool(said))
