# SPDX-License-Identifier: Apache-2.0
"""What prove.py and quick.py leave out of the crates that they check, read from what they give the compiler.

A module that isn't given to the compiler is neither checked nor missed: the step says `accepted` without it. So each is
listed in left_out.tsv, with why, and a run whose list is another one fails."""
import os, re

HERE = os.path.dirname(os.path.realpath(__file__))
RECORD = HERE + "/left_out.tsv"
HEAD = "# The modules that prove.py leaves out, and the crates that aren't here which they need. See README.md.\n"


def absent_from(folder):
    start = f"{folder}/"
    return {f.removeprefix(start) for f in open(HERE + "/over/absent").read().split()
            if f.startswith(start) and re.match(r"(specs|lemmas|proofs)/", f.removeprefix(start)) and f.endswith(".antt")}


def is_emptied(source, given):
    """Whether a changed copy has lost more than lines that name modules."""
    if os.path.realpath(source) == os.path.realpath(given): return False
    left = open(given).read().split("\n")
    return any(l not in left for l in open(source).read().split("\n") if l.strip() and not re.fullmatch(r"pub mod \w+", l))


def of_crate(proof, crate, crates, with_proofs):
    """The crate's modules, by path in its folder, and those of them that the compiler isn't given."""
    folder = crates[crate][0]
    every, gone = {}, set()
    for part, prefix in (("specs", ""), ("lemmas", "Lemmas/"), *([("proofs", "")] if with_proofs else [])):
        at = f"{proof.src}/{folder}/{part}"
        words = proof.antt(crate, part, prefix)
        given = dict(w.split("=", 1) for w in words[1::2])
        for down, _, names in os.walk(at, followlinks=True):
            for name in names:
                if not name.endswith(".antt"): continue
                inside = os.path.relpath(f"{down}/{name}", at)
                path, source = f"{part}/{inside}", f"{at}/{inside}"
                every[path] = open(source).read()
                its = given.get(prefix + inside)
                if its is None or is_emptied(source, os.path.join(proof.src, its)): gone.add(path)
    for path in absent_from(folder): every[path] = ""; gone.add(path)
    return every, gone


def path_of(module, every):
    path = module.replace(".", "/") + ".antt"
    if "specs/" + path in every: return "specs/" + path
    return "lemmas/" + path.removeprefix("Lemmas/")


def left_out(proof, crates, wanted, proved):
    """By crate: how many modules it has, and why each that is left out is."""
    all = {c: of_crate(proof, c, crates, c in proved) for c in wanted}
    why, needs = {}, {}
    for crate, (every, gone) in all.items():
        for path in gone:
            used = re.findall(r"^\s*(?:pub )?(?:from|use) Rattle\.(\w+)(?:\.specs\.([\w.]+))?", every[path], re.M)
            why[crate, path] = {c for c, _ in used if c not in crates}
            to = {(c, path_of(m, all[c][0])) for c, m in used if m and c in all}
            needs[crate, path] = {(c, p) for c, p in to if p in all[c][1]} - {(crate, path)}
    itself = {at for at in why if not why[at] and not needs[at]}
    for crate, path in itself: why[crate, path] = {f"{crate}/{path}"}
    while True:
        more = {at: why[at].union(*(why[n] for n in needs[at])) for at in why}
        if more == why: break
        why = more
    def said(at):
        if at in itself: return "over/absent" if at[1] in absent_from(crates[at[0]][0]) else "named in prove.py"
        return "needs " + ", ".join(sorted(why[at]))
    return {c: (len(every), {p: said((c, p)) for p in sorted(gone)}) for c, (every, gone) in all.items()}


def lines(found): return [f"{c}\t{p}\t{why}" for c, (_, gone) in found.items() for p, why in gone.items()]


def differs(found, out, whole):
    """What is wrong with the record, or nothing. `whole` says that every crate was looked at."""
    have = lines(found)
    kept = [l for l in open(RECORD).read().split("\n") if l and not l.startswith("#")] if os.path.exists(RECORD) else []
    if not whole: kept = [l for l in kept if l.split("\t")[0] in found]
    if set(have) == set(kept): return ""
    said = [f"  now left out:  {l}" for l in have if l not in kept] + [f"  only recorded: {l}" for l in kept if l not in have]
    if whole:
        at = out + "/left_out.tsv"
        open(at, "w").write(HEAD + "".join(l + "\n" for l in have))
        said.append(f"If that is meant, copy {at} to arm64/left_out.tsv, and bring the table in arm64/README.md up to date.")
    return "what is left out differs from left_out.tsv:\n" + "\n".join(said)


def verdict(crate, found):
    count, gone = found[crate]
    return f"accepted in part: {count - len(gone)} of {count} modules of {crate}" if gone else "accepted"


def told(found):
    """Each module that is left out, under its crate."""
    said = []
    for crate, (count, gone) in found.items():
        if gone: said += [f"{crate} has {len(gone)} of {count} modules left out, so nothing here says that they hold:"]
        said += [f"  {path}: {why}" for path, why in gone.items()]
    return "\n".join(said)
