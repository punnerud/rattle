#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""recheck.py OUT [--of performs|quick] [--wrong] [--write]: AnTT's checker with no elaborator checks the final theorems again.

It is a second check for a release, after `prove.py OUT` has run from nothing. It reads the terms that the compiler left
in OUT/proved, and $ANTT_CORE checks all of them, from the logic up: by both kernels, or by the one that $KERNEL names
(proved, new or both). Then each theorem in statements.tsv must be there, rest on no axiom, and have the statement whose
hash is listed. The hash is of the statement's own words. What those words mean is in OUT/recheck.txt, by hashes too:
compare it with the last release's.

It does not say that the terms are of today's sources. That is why prove.py has to run first, with no store.

--of takes the theorems of performs/prove.py or quick/prove.py, the statements.tsv beside it, and an OUT that it has filled.

--wrong also sees wrong ones refused: a changed statement, another theorem's term, and damaged files.
--write writes statements.tsv anew, with a row for each theorem that lacks one. Read what changed."""
import importlib.util, os, re, struct, subprocess, sys, tempfile, time
USAGE = "usage: ANTT_CORE=... recheck.py OUT [--of performs|quick] [--wrong] [--write]"
if len(sys.argv) < 2 or sys.argv[1].startswith("-"): sys.exit(USAGE)
OPTIONS, sys.argv[2:] = sys.argv[2:], []
OF = ""  # the folder whose prove.py says which theorems, or none for the one beside this file
if "--of" in OPTIONS:
    at = OPTIONS.index("--of")
    OF = (OPTIONS[at + 1:] or [""])[0]
    if OF not in ("performs", "quick"): sys.exit(USAGE)
    del OPTIONS[at:at + 2]
if set(OPTIONS) - {"--wrong", "--write"} or OF and "--wrong" in OPTIONS: sys.exit(USAGE)  # --wrong changes theorems of ../prove.py
for name in ("RATTLE", "ANTT"): os.environ.setdefault(name, "/none")  # prove.py asks for them, and nothing here runs them
sys.dont_write_bytecode = True
import layers, prove

PROVED = prove.OUT + "/proved"


def list_of(of): return f"{prove.HERE}/{of}/statements.tsv" if of else prove.HERE + "/statements.tsv"


def rows_of(of):
    """The list's rows, or none if there is no list yet."""
    if not os.path.exists(list_of(of)): return {}
    return dict(l.split("\t") for l in open(list_of(of)).read().splitlines() if not l.startswith("#"))


def theorems(of):
    """Each crate whose theorem is checked again, with the theorems in it that have a name: where they are, or that alone. A
    theorem takes the contracts of the crates below as given, so theirs are needed too. Those with a row in the baseline's
    list aren't here, and those that quick shares with performs are in performs' list only: the second result."""
    if not of: return prove.THEOREMS, {}
    found = importlib.util.spec_from_file_location(of, f"{prove.HERE}/{of}/prove.py")
    script = importlib.util.module_from_spec(found)
    found.loader.exec_module(script)  # it adds its crates to prove.CRATES, and quick's a layer to layers.LAYERS
    def its(script):
        needed = script.theorems_needed() if hasattr(script, "theorems_needed") else script.GOALS
        return {c: getattr(script, "NAMED", {}).get(c, []) for c in needed if c not in prove.THEOREMS}
    own, others = its(script), its(script.performs) if of == "quick" else {}
    return {c: n for c, n in own.items() if c not in others}, {c: n for c, n in others.items() if c in own}


(THEOREMS, SHARED), LIST = theorems(OF), list_of(OF)
KERNEL = os.environ.get("KERNEL", "both")
AXIOMS = "Prim.Axiom.ac,Prim.Axiom.lem"  # AnTT's library declares them. No theorem of ours may rest on one.


def inputs(crates):
    """The folders of terms for these crates, each after those that it uses."""
    below = list(dict.fromkeys(d for c in crates for d in prove.below(c) + [c]))
    its = [layers.folder(PROVED, layers.LAYERS[-1])] + [f"{PROVED}/{c}.contracts.cache" for c in below]
    its += [f"{PROVED}/{c}.theorem.cache" for c in below if c in crates]
    gone = [i for i in its if not os.path.isdir(i)]
    if gone: sys.exit(f"there is no {gone[0]}: run prove.py first")
    return its


def core(its, names, *options, kernel=KERNEL):
    """The exit status, and what was printed."""
    words = [os.environ["ANTT_CORE"], "--kernel", kernel, "-j", os.environ.get("JOBS", "2"), "--allow-native-ext", "nat,char,string",
             "--allow-axioms", AXIOMS, *options, *(w for n in names for w in ("--show", n)), *its]
    r = subprocess.run(words, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def statements(said):
    """The hash of each shown statement, and the axioms that its proof rests on."""
    found = re.findall(r'^-- content hash of the statement of "(.*)": ([0-9a-f]{64});.*\n-- it rests on .*; axioms: (.*)$', said, re.M)
    return {name: (hash, axioms) for name, hash, axioms in found}


def faults(listed, code, said):
    """What is wrong with a run that should show the listed statements."""
    if code or said.rstrip("\n").split("\n")[-1] != "passed": return [f"exit status {code}: {said[-1500:]}"]
    found = statements(said)
    wrong = [f"{n} was not shown" for n in listed if n not in found]
    wrong += [f"{n} rests on {found[n][1]}" for n in found if found[n][1] != "none"]
    return wrong + [f"{n} has another statement" for n in listed if n in found and listed[n] != found[n][0]]


def wanted(of_all):
    return [(c, n) for c, all in of_all.items() for n in ["theorem", *(n for n in all if " " not in n)]]


def is_it(row, crate, name):
    """Whether this row of the list is the theorem of the crate, or the one in it with this name."""
    start = f"Rattle-{crate}-" + "crate-link." * (name == "theorem")
    return row.startswith(start) and (row.endswith("." + name) or row == start + name)


def left_out(names, of_all=None):
    """The theorems of prove.py that the list lacks: each one that has a name, and each crate's own."""
    return [f"{c}: {n}" for c, n in wanted(THEOREMS if of_all is None else of_all) if not any(is_it(m, c, n) for m in names)]


def full_name(crate, name):
    """A theorem's name in AnTT. In a crate of many pieces the last one has the crate's theorem."""
    if name != "theorem": return f"Rattle-{crate}-{name}"
    pieces = [m[1] for f in os.listdir(f"{PROVED}/{crate}.theorem.cache") if (m := re.fullmatch(rf"(Rattle-{crate}-crate-link\.piece'(\d+))\.oantt", f))]
    last = max(pieces, key=lambda p: int(p.rsplit("'", 1)[1]), default=f"Rattle-{crate}-crate-link")
    return last + ".theorem"


def crate_of(name): return name.split("-")[1]


def xxh64(data):
    """The sum in a checked file, as in antt/crates/antt-bytes/src/checksum.rs."""
    p1, p2, p3, p4, p5 = 0x9E3779B185EBCA87, 0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9, 0x85EBCA77C2B2AE63, 0x27D4EB2F165667C5
    m = (1 << 64) - 1
    turn = lambda x, n: (x << n | x >> 64 - n) & m
    round = lambda lane, x: turn((lane + x * p2) & m, 31) * p1 & m
    lanes, whole = [(p1 + p2) & m, p2, 0, -p1 & m], len(data) // 32 * 32
    for four in struct.iter_unpack("<4Q", data[:whole]): lanes = [round(l, x) for l, x in zip(lanes, four)]
    h = p5
    if whole:
        h = sum(turn(l, n) for l, n in zip(lanes, (1, 7, 12, 18))) & m
        for l in lanes: h = ((h ^ round(0, l)) * p1 + p4) & m
    h, rest = (h + len(data)) & m, data[whole:]
    while len(rest) >= 8: h, rest = (turn(h ^ round(0, struct.unpack("<Q", rest[:8])[0]), 27) * p1 + p4) & m, rest[8:]
    if len(rest) >= 4: h, rest = (turn(h ^ struct.unpack("<I", rest[:4])[0] * p1 & m, 23) * p2 + p3) & m, rest[4:]
    for b in rest: h = turn(h ^ b * p5 & m, 11) * p1 & m
    h = (h ^ h >> 33) * p2 & m
    h = (h ^ h >> 29) * p3 & m
    return h ^ h >> 32


def parts(file):
    """A checked file: its head without the sum, the sum, and in the body where the items end and what the sum leaves out."""
    start = file.index(b"\n--@ body ") + 1
    start = file.index(b"\n", start) + 1
    head, body = file[:start], file[start:]
    number = lambda key: int(re.search(rb"^--@ %s (?:complete \d+ )?(\d+)$" % key, head, re.M)[1])
    line = re.search(rb"^--@ digest xxh64:([0-9a-f]{16})\n", head, re.M)
    reads, shows, directory = number(b"reads"), number(b"shows"), number(b"directory")
    end = len(body) - reads - shows
    return head[:line.start()], head[line.end():], line[1].decode(), body, end - directory, (end, end + shows)


def sum_of(file):
    before, after, _, body, _, (a, b) = parts(file)
    return f"{xxh64(before + after + body[:a] + body[b:]):016x}"


def damaged(file, place):
    """The file with one bit changed at that place (0 to 1) in its items, and a sum that fits, so only the kernel can tell."""
    before, after, _, body, items, _ = parts(file)
    at = int(place * items)
    body = body[:at] + bytes([body[at] ^ 1]) + body[at + 1:]
    made = before + b"--@ digest xxh64:%016d\n" % 0 + after + body
    return made.replace(b"xxh64:%016d\n" % 0, b"xxh64:" + sum_of(made).encode() + b"\n", 1)


# The theorem, and what to change in its statement.
WRONG_STATEMENTS = [("sum_ends_with_55", r"\nat 55", r"\nat 56")]
DAMAGED = "arm64_follows"
PLACES = [(33 + 8 * k) / 100 for k in range(9)]  # past the names, which come first


def wrong(listed):
    """Sees wrong ones refused, by the proved kernel unless $KERNEL is `new`."""
    kernel = "new" if KERNEL == "new" else "proved"
    find = lambda name: next(n for n in listed if n.endswith("." + name))
    with tempfile.TemporaryDirectory(dir=prove.OUT) as at:
        def ends(name, its, status, words=""):
            start = time.time()
            code, said = core(its, [], kernel=kernel)
            if code != status or words not in said: raise prove.Surprise(f"{name}: exit status {code}\n{said[-1500:]}")
            print(f"  {'passed' if not code else 'refused'}: {name} ({time.time() - start:.0f} s)", flush=True)
            return said
        def text(statement, term):
            open(at + "/t.core.antt", "w").write(f'"Recheck.t" : {statement}\n"Recheck.t" = "{term}"\n')
            return at + "/t.core.antt"
        for name, old, new in WRONG_STATEMENTS:
            full = find(name)
            its = inputs([crate_of(full)])
            code, said = core(its, [full], kernel=kernel)
            statement = re.search(rf'^"{re.escape(full)}" : (.*)$', said, re.M)
            # Status 3 is right if all was accepted and something that the statement mentions is too large to print.
            if code and "antt-core: all was accepted" not in said: raise prove.Surprise(f"exit status {code}: {said[-1500:]}")
            if not statement or old not in statement[1]: raise prove.Surprise(f"the statement of {name} has no {old}")
            ends(f"{name} as it is", [*its, text(statement[1], full)], 0)
            ends(f"{name} with {new} for {old}", [*its, text(statement[1].replace(old, new), full)], 1, "Recheck.t")
            ends(f"{name} by the term of {DAMAGED}", [*its, text(statement[1], find(DAMAGED))], 1, "Recheck.t")
        full = find(DAMAGED)
        its, module = inputs([crate_of(full)]), full.rsplit(".", 1)[0]
        folder = next(i for i in its if os.path.exists(f"{i}/{module}.oantt"))
        copy = at + "/copy"
        os.mkdir(copy)
        for f in os.listdir(folder): os.symlink(f"{folder}/{f}", f"{copy}/{f}")
        os.remove(f"{copy}/{module}.oantt")
        its[its.index(folder)] = copy
        good = open(f"{folder}/{module}.oantt", "rb").read()
        assert sum_of(good) == parts(good)[2], "the sum of a good file"
        def put(file): open(f"{copy}/{module}.oantt", "wb").write(file)
        put(good[:-1] + bytes([good[-1] ^ 1]))
        ends(f"{module} with a changed bit", its, 1, "is damaged")
        # A bit can also be part of a name, and then the proof is as good as before. So one that passes must have the listed statement.
        by_kernel = 0
        for place in PLACES:
            put(damaged(good, place))
            code, said = core(its, [full], "--hashes", kernel=kernel)
            name = f"{module} with a changed bit at {place:.0%}, and a sum that fits"
            if code == 1:
                read = "Parse:" not in said
                by_kernel += read
                print(f"  refused {'by the kernel' if read else 'as it is read'}: {name}", flush=True)
            elif its_faults := faults({full: listed[full]}, code, said): raise prove.Surprise(f"{name}: {its_faults}")
            else: print(f"  passed, with the same statement: {name}", flush=True)
        if by_kernel < 2: raise prove.Surprise("the kernel refused too few of the damaged files: change PLACES")


def write(of, listed):
    text = open(list_of(of)).read() if os.path.exists(list_of(of)) else ""
    head = "".join(l + "\n" for l in text.splitlines() if l.startswith("#")) or "# SPDX-License-Identifier: Apache-2.0\n"
    open(list_of(of), "w").write(head + "".join(f"{n}\t{h}\n" for n, h in listed.items()))


def main():
    listed, others = rows_of(OF), rows_of("performs") if SHARED else {}
    shared = {row: hash for row, hash in others.items() if any(is_it(row, c, n) for c, n in wanted(SHARED))}
    if "--write" in OPTIONS:
        for rows, its in ((listed, THEOREMS), (shared, SHARED)):
            rows.update({full_name(c, n): "" for c, n in wanted(its) if not any(is_it(m, c, n) for m in rows)})
    if gone := left_out(shared, SHARED): raise prove.Surprise(f"performs/statements.tsv lacks {', '.join(gone)}")
    if gone := left_out(listed, THEOREMS): raise prove.Surprise(f"statements.tsv lacks {', '.join(gone)}")
    start = time.time()
    code, said = core(inputs([*THEOREMS, *SHARED]), [*listed, *shared], "--hashes")
    open(f"{prove.OUT}/recheck{OF and '-' + OF}.txt", "w").write(said)
    if "--write" in OPTIONS and not code:
        found = statements(said)
        if gone := [n for n in [*listed, *shared] if n not in found]: raise prove.Surprise(f"not shown: {', '.join(gone)}")
        listed, new = {n: found[n][0] for n in listed}, {n: found[n][0] for n in shared if not shared[n]}
        write(OF, listed)
        shared.update(new)  # a shared row that is there already has to agree, and only performs' own run changes it
        if new: write("performs", {**others, **new})
    if its := faults({**listed, **shared}, code, said): raise prove.Surprise("\n".join(its))
    count = len(listed) + len(shared)
    print(f"accepted by the kernel ({KERNEL}): {count} statements, {re.search(r'^checked: (.*)$', said, re.M)[1]}, {time.time() - start:.0f} s", flush=True)
    for of in ("", "performs", "quick"):
        rows = len(rows_of(of)) - (len(shared) if of == "performs" else 0)
        if of != OF: print(f"  not checked by this run: {f'{rows} statements' if os.path.exists(list_of(of)) else 'nothing is listed'} of {of or 'the baseline'}", flush=True)
    if "--wrong" in OPTIONS: wrong(listed)


if __name__ == "__main__":
    try: main()
    except prove.Surprise as error: sys.exit(f"recheck.py: {error}")
