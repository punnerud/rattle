#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""rows_to_try.py RESULTS [--all] [--run OUT]: the wrong variants of O3 and Quick to try here before a round.

RESULTS is a folder with the logs of the jobs with wrong variants of the last run (logs/*.log) and its results (all/*/*.json). A row
is picked if it didn't count in that run, or if since that run's commit its own text, a file that it edits, or the lemma where it was
refused has changed. With --all, the other rows follow. With --run, they are tried one after another, in this order: first each part's
ground, then row by row, until less than 5 GB of disk are free. RATTLE and ANTT are those of the trial, and may stand on a store: a
trial says how the rows are written, and the check is the run on GitHub, which tries all of them."""
import ast, glob, json, os, re, shutil, subprocess, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import ci_proofs, preflight

PARTS = ("quick", "o3")
ENOUGH = 5_000_000_000


def old_text(commit, path):
    r = subprocess.run(["git", "-C", preflight.ROOT, "show", f"{commit}:{path}"], capture_output=True, text=True, errors="replace")
    return r.stdout if r.returncode == 0 else None


def rows_of(source):
    """The text of each row that is written out, by its name, with the values of the names that it uses. And all the others' text."""
    tree = ast.parse(source)
    values = {t.id: ast.get_source_segment(source, n.value) for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    found, others = {}, []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "WRONG" for t in n.targets):
            for it in ast.walk(n.value):
                if isinstance(it, ast.Tuple) and it.elts and isinstance(it.elts[0], ast.Constant) and isinstance(it.elts[0].value, str) and len(it.elts) >= 5:
                    used = sorted({x.id for x in ast.walk(it) if isinstance(x, ast.Name)} & set(values))
                    found[it.elts[0].value] = "\n".join([ast.get_source_segment(source, it), *(values[u] for u in used)])
            others.append(ast.get_source_segment(source, n.value))
    for text in found.values(): others = [o.replace(text.split("\n)")[0], "") for o in others]
    return found, "\n".join(others)


def lemma_at(text, name):
    """The lemma's lines: its signature and clauses, with all that is indented below them."""
    lines, it = text.split("\n"), re.escape(name)
    for n, line in enumerate(lines):
        if m := re.match(rf"(\s*)(?:(?:pub(?:\(crate\))?|abbrev|const|unsafe) )*(?:fn {it}\b|{it}(?: \{{.*\}})?(?: :|$))", line):
            own, end = len(m[1]), n + 1
            while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > own or lines[end].lstrip().startswith((name + " ", "|", "}", ")"))): end += 1
            return "\n".join(l.rstrip() for l in lines[n:end] if l.strip())
    return None


def said_last(results):
    """The commit of the run, and by each row's name where it was refused, or nothing for a control that was accepted."""
    commits = set()
    for path in glob.glob(f"{glob.escape(results)}/all/*/*.json"):
        with open(path) as f: commits.add(json.load(f)["commit"])
    if len(commits) != 1: raise SystemExit(f"{results}/all has results of {len(commits)} commits, not of one")
    said = {}
    for path in glob.glob(f"{glob.escape(results)}/logs/*.log"):
        part = os.path.basename(path).split("-")[0]
        with open(path, errors="replace") as f:
            for line in f.read().split("\n"):
                if m := re.match(r"refused (?:in|by) .*?, at ([^:]+):(\d+): (.*)", line): said[part, m[3]] = (m[1], int(m[2]))
                elif m := re.match(r"accepted(?:: control,|, as the control has to be:|:) (.*)", line): said[part, m[1]] = None
    return commits.pop(), said


def why(part, variant, commit, said, changed, old, now, refused):
    name, file, before, after = variant[:4]
    if name not in old[0]:
        if name not in now[0] and old[1] == now[1]: pass  # made by a comprehension, and none of those has changed
        else: return "the row is new"
    elif old[0][name] != now[0].get(name): return "the row's text has changed"
    if (part, name) not in said: return "it didn't count last time, or didn't run"
    edited = [f for f, *_ in before] if after is None or isinstance(before, list) and before and isinstance(before[0], tuple) else [file]
    for f in edited:
        if (path := preflight.place(f)) is None or path in changed: return f"{f} has changed, which it edits"
    if at := said[part, name]:
        path = preflight.place(at[0])
        was = path and old_text(commit, path)
        if not was: return f"{at[0]}, where it was refused, is new or gone"
        claim = refused.named_at(was, at[1])
        with open(f"{preflight.ROOT}/{path}", errors="replace") as f: text = f.read()
        if not claim or lemma_at(was, claim) != lemma_at(text, claim): return f"{claim or at[0]}, where it was refused, has changed"
    return ""


def pick(results):
    """Each row as (part, name, why), those that have to be tried first. An empty `why` says that nothing of it has changed."""
    commit, said = said_last(results)
    changed = set(subprocess.run(["git", "-C", preflight.ROOT, "diff", "--name-only", "--no-renames", commit], check=True, capture_output=True, text=True).stdout.split("\n"))
    scripts = ci_proofs.load_script("quick")  # it loads O3's too
    sys.path.insert(0, ci_proofs.ARM64)
    import refused
    found = []
    for part, its in (("quick", scripts), ("o3", scripts.performs)):
        path = os.path.relpath(f"{ci_proofs.ARM64}/{ci_proofs.SCRIPTS[part][0]}", preflight.ROOT)
        with open(f"{preflight.ROOT}/{path}") as f: now = rows_of(f.read())
        before = old_text(commit, path)
        old = rows_of(before) if before else ({}, "")
        found += [(part, v[0], why(part, v, commit, said, changed, old, now, refused)) for v in its.WRONG]
    return commit, sorted(found, key=lambda it: not it[2])


def try_rows(part, out, names):
    """In a process of its own, as a part's script changes prove.py's lists."""
    its = ci_proofs.load_script(part, out)
    prove, tree = its.prove, its.OUT + "/tree"
    (its.lay_out_all if part == "quick" else prove.lay_out)(tree)
    proof = prove.Proof(tree, its.OUT + "/proved")
    its.left_out(proof)
    rows, bad = {v[0]: v for v in its.WRONG}, []
    for n, name in enumerate(names):
        if shutil.disk_usage(out).free < ENOUGH: sys.exit(f"STOPPED: less than {ENOUGH // 10 ** 9} GB of disk are free. Not tried: {'; '.join(names[n:])}")
        try: its.one_wrong(tree, proof, rows[name])
        except prove.Surprise as e: bad.append(name); print(f"FAILED: {e}", flush=True)
    if bad: sys.exit(f"{part}: {len(bad)} of {len(names)} rows are not as they should be: {'; '.join(bad)}")
    print(f"{part}: all {len(names)} rows are as they should be", flush=True)


def main():
    words = sys.argv[1:]
    if words[:1] == ["try"]: return try_rows(words[1], words[2], words[3:])
    out = None
    if "--run" in words: at = words.index("--run"); out = os.path.abspath(words[at + 1]); del words[at:at + 2]
    every = "--all" in words
    words = [w for w in words if w != "--all"]
    if len(words) != 1: sys.exit(__doc__)
    commit, rows = pick(os.path.abspath(words[0]))
    rows = [r for r in rows if every or r[2]]
    for part, name, reason in rows: print(f"{part}\t{name}\t{reason or 'unchanged'}")
    print(f"{len(rows)} rows, {sum(bool(r[2]) for r in rows)} of them for a change since {commit[:9]}, or as they didn't count there", flush=True)
    if not out: return
    bad = []
    os.makedirs(out, exist_ok=True)
    for changed in (True, False):  # all changed rows, of both parts, before any other
        for part in PARTS:
            names = [name for p, name, reason in rows if p == part and bool(reason) == changed]
            if not names: continue
            if not os.path.exists(f"{out}/{part}"):
                if subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", f"{part}-ground", f"{out}/{part}"]).returncode: sys.exit(f"the ground of {part} failed")
            if subprocess.run([sys.executable, "-B", os.path.realpath(__file__), "try", part, f"{out}/{part}", *names]).returncode: bad.append(part)
    if bad: sys.exit(f"not all rows are as they should be, in {', '.join(dict.fromkeys(bad))}")


if __name__ == "__main__": main()
