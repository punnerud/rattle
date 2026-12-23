#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""check.py [STORE] [--remove], with STORE or $RATTLE_STORE: reads every stored result of version 4 again and compares each file with its listed hash.

It asks nothing of files.db. A result that is damaged is named, and with --remove it is dropped, so that its step runs
again. It also names what an ended process left (`new-*`, `old-*`), which no run ever reads. Run it with nothing else running."""
import glob, hashlib, json, os, shutil, sqlite3, stat, sys
args = [a for a in sys.argv[1:] if a != "--remove"]; remove = "--remove" in sys.argv
store = args[0] if args else os.environ["RATTLE_STORE"]


def of_file(path):
    with open(path, "rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()


def of(path):
    """As rattle-store.py's `any`: a file's sum, or a folder's by its files in order and then its folders."""
    if not os.path.isdir(path): return of_file(path)
    all = hashlib.sha256()
    def look(at, shown):
        folders = []
        for n in sorted(os.listdir(at)):
            if stat.S_ISDIR(os.stat(f"{at}/{n}").st_mode): folders.append(n)
            else: all.update(f"{shown}{n}\0{of_file(f'{at}/{n}')}\n".encode())
        for n in folders: look(f"{at}/{n}", f"{shown}{n}/")
    look(path, "")
    return all.hexdigest()


bad = good = 0
for entry in glob.glob(store + "/entries/*/*"):
    try:
        kept = json.load(open(entry + "/entry.json"))
        if kept["key"][0] != "rattle-store 4": continue
        is_good = hashlib.sha256("\n".join(kept["key"][:-1]).encode()).hexdigest().startswith(os.path.basename(os.path.dirname(entry)))
        is_good &= all(of(f"{entry}/{name}") == sum for name, sum in kept["files"].items())
    except (OSError, ValueError, KeyError): is_good = False
    good += is_good
    if not is_good:
        bad += 1; print("damaged:", entry)
        if remove: shutil.rmtree(entry, ignore_errors=True)
for left in glob.glob(store + "/new-*") + glob.glob(store + "/old-*"):
    print("left by an ended process:", left)
    if remove: shutil.rmtree(left, ignore_errors=True)
print("files.db:", sqlite3.connect(store + "/files.db", timeout=30).execute("pragma quick_check").fetchone()[0])
print(f"{good} results of version 4 are whole, {bad} are damaged")
sys.exit(bool(bad))
