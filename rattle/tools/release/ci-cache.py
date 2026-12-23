#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""ci-cache.py: carries build-native.sh's --cache folder from one CI run to the next.

  pack CACHE WORK STORE     puts what the build in WORK used of CACHE into the new folder STORE: each crate's
                            entry, antt and the Rust image. Older entries, Cargo's folders and linked programs
                            stay behind, so the folder doesn't grow from run to run.
  unpack STORE CACHE        moves STORE into CACHE, if every file has the hash that `pack` wrote. Otherwise it
                            removes STORE, and the build starts from nothing.
  compare STORE FRESH       fails if the two folders have an entry with the same key and different content.
                            FRESH is packed from a build without a cache.

Whether an entry may be used is decided by build-native.sh's own keys, which hash the compiler and every source.
The name of the CI cache only says which folder to begin with. This isn't for releases: those use no cache.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

SUMS = "SUMS.json"


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def files(folder):
    """Each file below `folder`, by its relative path. A link is an error: it could lead out of the folder."""
    found = {}
    for at, folders, names in os.walk(folder):
        for name in folders + names:
            path = Path(at, name)
            if path.is_symlink():
                raise SystemExit(f"ci-cache: {path} is a link")
        for name in names:
            path = Path(at, name)
            found[path.relative_to(folder).as_posix()] = path
    return found


def pack(cache, work, store):
    if store.exists():
        raise SystemExit(f"ci-cache: {store} exists")
    info = dict(line.split(" ", 1) for line in (work / "dist/BUILDINFO").read_text().splitlines())
    used = [Path("store/crates", name, key)
            for name, key in json.loads((work / "last-build.json").read_text())["keys"].items()]
    used.append(Path("image", info["image_key"]))
    antts = [path.relative_to(cache) for path in cache.glob("antt/*/antt") if digest(path) == info["antt_sha256"]]
    if not antts:
        raise SystemExit("ci-cache: the cache doesn't have the antt that the build used")
    for path in used:
        shutil.copytree(cache / path, store / path)
    for path in antts:
        (store / path).parent.mkdir(parents=True)
        shutil.copy2(cache / path, store / path)
    sums = {name: digest(path) for name, path in files(store).items()}
    (store / SUMS).write_text(json.dumps(sums, indent=0, sort_keys=True))
    size = sum(path.stat().st_size for path in files(store).values())
    print(f"ci-cache: packed {len(used) - 1} crates, {len(sums)} files, {size / 2**20:.0f} MiB")


def fault(store):
    """Why `store` can't be used, or None."""
    try:
        sums = json.loads((store / SUMS).read_text())
    except (OSError, ValueError) as error:
        return f"no list of hashes ({error})"
    found = files(store)
    found.pop(SUMS)
    if set(found) != set(sums):
        return f"{len(set(found) ^ set(sums))} files are missing or extra"
    return next((f"{name} has changed" for name, path in found.items() if digest(path) != sums[name]), None)


def unpack(store, cache):
    if not store.exists():
        print("ci-cache: nothing restored, so the build starts from nothing")
        return
    if why := fault(store):
        shutil.rmtree(store)
        print(f"::warning::ci-cache: the restored cache isn't used: {why}")
        return
    if cache.exists():
        raise SystemExit(f"ci-cache: {cache} exists")
    (store / SUMS).unlink()
    cache.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(store, cache)
    print(f"ci-cache: restored {len(list(cache.glob('store/crates/*/*')))} crates")


def compare(store, fresh):
    for folder in (store, fresh):
        if why := fault(folder):
            raise SystemExit(f"ci-cache: {folder}: {why}")
    # meta.json has times and paths. The outputs beside it are what a build reads.
    ours, theirs = ({name: value for name, value in json.loads((folder / SUMS).read_text()).items()
                     if name.startswith("store/") and not name.endswith("/meta.json")} for folder in (store, fresh))
    shared = ours.keys() & theirs.keys()
    different = sorted(name for name in shared if ours[name] != theirs[name])
    for name in different:
        print(f"::error::ci-cache: {name} differs from a build from nothing")
    print(f"ci-cache: {len(shared)} files have the same key, {len(different)} differ")
    if different or not shared:
        raise SystemExit(1)


if __name__ == "__main__":
    commands = {"pack": (pack, 3), "unpack": (unpack, 2), "compare": (compare, 2)}
    command, count = commands.get(sys.argv[1] if len(sys.argv) > 1 else "", (None, 0))
    if command is None or len(sys.argv) != count + 2:
        raise SystemExit(__doc__)
    command(*map(Path, sys.argv[2:]))
