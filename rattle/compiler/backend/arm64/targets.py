#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""targets.py [--write | --library | --prove OUT [TARGET]...]: which crates with a theorem depend on the target, and for which targets check.sh proves them.

`cfg(target_os)` and its like give a crate other code on macOS than on Linux, and the logic knows the target's
name too. So a theorem that was accepted for one target says nothing about the other. Without a word, this compares the crates with
targets.tsv: a crate that begins to depend on the target, or a new one, has to be written there. `--write` writes it.

`--prove OUT` proves the library for both targets, or for those named, as a user's `rattle-prove` does: with its words, its
features and an empty cache, in OUT. Then it sees that no crate in library/ was left out. $RATTLE is the compiler. `--library`
prints those crates with commas between them, for others that prove them, such as tools/ci-proofs/mac-library.sh."""
import ast, glob, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(HERE + "/../../..")
RECORD = HERE + "/targets.tsv"
BOTH = ("x86_64-linux", "aarch64-macos")
HEAD = ("crate", "why its theorem depends on the target", *BOTH)
NAMES_IT = re.compile(r"\bThisTarget\b|\bthis_target\b|\.target\b")


def text(path): return open(path, encoding="utf-8").read()


def found_in(folder, ends):
    for at, _, names in os.walk(folder):
        for name in names:
            if name.endswith(ends): yield os.path.join(at, name)


def reads_target(source):
    """Whether the file has a `cfg` about the target outside comments. Only a `.rs` file can."""
    code = re.sub(r"//[^\n]*", "", source)
    return any("target_" in m[0] or re.search(r"\b(unix|windows)\b", m[0]) for m in re.finditer(r"\bcfg(?:_attr)?!?\s*\([^\]]*", code))


def crates(root=ROOT):
    """The folders of crates that have a theorem: those with proofs/ beside src/."""
    for base in ("library", "compiler"):
        for at, folders, _ in os.walk(f"{root}/{base}"):
            folders[:] = sorted(f for f in folders if f not in ("tests", "src", "specs", "lemmas", "proofs"))
            here = os.path.relpath(at, root)
            if here.startswith("library/third_party"): continue
            if os.path.isdir(at + "/proofs") and any(os.path.exists(f"{at}/src/{f}.rt") for f in ("lib", "main")): yield here


def why(root, crate):
    at = f"{root}/{crate}"
    reasons = [f"cfg in {os.path.relpath(f, at)}" for f in sorted(found_in(at + "/src", ".rs")) if reads_target(text(f))]
    top = text(next(f for f in (at + "/src/lib.rt", at + "/src/main.rt") if os.path.exists(f)))
    if named := re.search(r"#!\[targets\(([^)]*)\)\]", top):
        reasons.append("targets " + " ".join(sorted(re.findall(r'"([^"]+)"', named[1]), reverse=True)))
    if any(NAMES_IT.search(text(f)) for part in ("specs", "lemmas", "proofs") if os.path.isdir(f"{at}/{part}") for f in found_in(f"{at}/{part}", ".antt")):
        reasons.append("specs or proofs name it")
    return reasons


def proved_for_linux():
    """The folders whose theorems prove.py checks, all as for x86_64-linux."""
    tree = ast.parse(text(HERE + "/prove.py"))
    values = {t.id: n.value for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    names = {k.value for k in values["THEOREMS"].keys}
    lines = re.search(r'for line in f"""\n(.*?)"""', text(HERE + "/prove.py"), re.S)[1]
    lines = lines.replace("{A}", "{B}arm64/").replace("{B}", "compiler/backend/")
    return {line.split()[1] for line in lines.split("\n") if line and line.split()[0] in names}


def rows(root=ROOT, linux=None):
    linux = proved_for_linux() if linux is None else linux
    for crate in crates(root):
        library = crate.startswith("library/")
        if reasons := why(root, crate):
            yield (crate, "; ".join(reasons), "check.sh" if library or crate in linux else "-", "check.sh" if library else "-")


def table(found): return "".join("\t".join(row) + "\n" for row in (HEAD, *found))


def differs(found, record):
    """What to say if the crates aren't those of the record."""
    old, new = set(record.split("\n")), set(table(found).split("\n"))
    said = [f"  not in targets.tsv: {line}" for line in sorted(new - old)] + [f"  only in targets.tsv: {line}" for line in sorted(old - new)]
    return "\n".join(said)


def compare():
    if said := differs(list(rows()), text(RECORD)):
        sys.exit("FAILED: other crates depend on the target than targets.tsv says. A crate with other code on macOS needs its theorem "
                 "for aarch64-macos too. Then run targets.py --write.\n" + said)
    print("targets.tsv names every crate with a theorem that depends on the target.", flush=True)


def left_out(cache, wanted):
    """Of the crates in library/, those with no finished proof in the cache."""
    return [c for c in wanted if not glob.glob(f"{glob.escape(cache)}/crates/{c}-*/{c}.done")]


def library(root=ROOT):
    """Every crate that a program can name without giving it, whether it has a theorem or depends on the target or not."""
    return sorted(d for d in os.listdir(root + "/library") if d != "third_party" and os.path.exists(f"{root}/library/{d}/src/lib.rt"))


def prove(out, target):
    out = os.path.realpath(out)
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out + "/program/src")
    open(out + "/program/src/main.rt", "w").write("fn main() -> u8 { 42 }\n")
    wanted = library()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RATTLE_PROVE", "RATTLE_STORE", "RATTLE_SOURCE"))}
    words = ["bash", ROOT + "/tools/prove/rattle-prove", "--rattle", os.path.realpath(os.environ["RATTLE"]), "--source", ROOT, "--target", target,
             "--cache", out + "/cache", "--work", out + "/work", "--threads", os.environ.get("THREADS", "1"), "--prove-only",
             "program=" + ",".join([out + "/program", *wanted])]
    if code := subprocess.run(words, env=env).returncode: sys.exit(f"FAILED: rattle-prove refused the library for {target}, or didn't run ({code})")
    if gone := left_out(out + "/cache", wanted): sys.exit(f"FAILED: not proved for {target}: {', '.join(gone)}")
    print(f"The library's crates have their theorems accepted for {target}, as `rattle-prove` checks them: {', '.join(wanted)}. "
          "Those that list unproved modules in their BUILD.bazel leave them out there too.", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == []: compare()
    elif sys.argv[1:] == ["--library"]: print(",".join(library()))
    elif sys.argv[1:] == ["--write"]: open(RECORD, "w").write(table(rows()))
    elif sys.argv[1:2] == ["--prove"] and len(sys.argv) > 2 and set(sys.argv[3:]) <= set(BOTH):
        for target in sys.argv[3:] or BOTH: prove(f"{sys.argv[2]}/{target}", target)
    else: sys.exit("usage: targets.py [--write | --library | --prove OUT [TARGET]...]")
