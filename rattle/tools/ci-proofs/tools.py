#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""tools.py: takes the Linux tools of ci-proofs from an earlier run, if everything that they are made from is the same.

    tools.py export FOLDER           copies the files that the build may read, and nothing else, to FOLDER
    tools.py key PART [FILE...]      the key of `tools`, `antt` or `image`, from the files beside this script. FILEs are more inputs
    tools.py fetch NAME FOLDER       unpacks the newest artifact NAME of our own runs of ci-proofs to FOLDER. Exit code 1: there is none
    tools.py keep NAME FOLDER FILE   packs FOLDER, with the sum of each file, for the runs after this one
    tools.py compare OLD NEW         fails unless the two folders have the same files, byte for byte

A build runs in a folder that `export` has made. So it can't read a file that isn't in its key: it would be missing. Nor does it have
the history, or what another build left. See README.md for what the key covers and who may write."""
import hashlib, json, os, re, shutil, subprocess, sys

ROOT = os.path.realpath(os.path.dirname(os.path.realpath(__file__)) + "/../../..")
WORKFLOW = ".github/workflows/ci-proofs.yml"
HOW = ("rattle/bootstrap/steps.sh", "rattle/bootstrap/for-musl.sh", "rattle/bazel/rust.bzl", "rattle/tools/ci-proofs/build.sh", "rattle/tools/ci-proofs/tools.py")
ANTT = (*HOW, "antt/", "rattle/bootstrap/image/")
IMAGE = (*ANTT, "rattle/compiler/antt-facade/")
TOOLS = (*IMAGE, "x86-model/", "rattle/antt/", "rattle/bazel/", "rattle/logic/", "rattle/library/", "rattle/compiler/")
PARTS = {"antt": ANTT, "image": IMAGE, "tools": TOOLS}
# What only proofs, tests or the ARM64 compiler read. The first group that fits decides.
READ = r"^(antt/|rattle/(antt|logic|bootstrap)/|rattle/compiler/backend/abi/tables/)"
UNREAD = r"(^rattle/compiler/backend/arm64/|^rattle/(library|compiler)/((?!src/)[^/]+/)*tests/|^rattle/(library|compiler)/.*\.(antt|md)$)"


def is_read(path, part="tools"):
    return path.startswith(PARTS[part]) and (re.search(READ, path) is not None or not re.search(UNREAD, path))


def tracked():
    """The files here: git's, or in a folder from `export` all that it has."""
    if os.path.exists(ROOT + "/.git"):
        return subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], check=True, capture_output=True, text=True).stdout.split("\0")[:-1]
    # A build writes only below these, and in `build` itself.
    return [os.path.relpath(os.path.join(at, n), ROOT) for at, folders, names in os.walk(ROOT)
            for n in names + [f for f in folders if os.path.islink(os.path.join(at, f))] if not os.path.relpath(at, ROOT).startswith("rattle/build")]


def inputs(part):
    """The files of a part, with those that its links lead to: some sources are links to third_party."""
    every = tracked()
    found = {p for p in every if is_read(p, part)}
    ahead = sorted(found)
    while ahead:
        path = ahead.pop()
        if not os.path.islink(f"{ROOT}/{path}"): continue
        to = os.path.relpath(os.path.realpath(f"{ROOT}/{path}"), ROOT)
        its = {p for p in every if p == to or p.startswith(to + "/")}
        if not its: raise SystemExit(f"{path} is a link to {to}, which isn't here")
        ahead += its - found
        found |= its
    return sorted(found)


def sum_of(path):
    with open(path, "rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()


def key(part, more=()):
    """Everything that decides the bytes: the files with their modes, the seed, and the machine's own tools and Rust."""
    lines = [f"part {part}", *(f"{name} {os.environ[name]}" for name in ("SEED_SHA256", "ImageOS", "ImageVersion"))]
    for path in inputs(part):
        at = f"{ROOT}/{path}"
        if os.path.islink(at): lines.append(f"link {path} {os.readlink(at)}")
        else: lines.append(f"{'program' if os.access(at, os.X_OK) else 'file'} {path} {sum_of(at)}")
    lines += [f"more {os.path.basename(p)} {sum_of(p)}" for p in more]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:32]


def export(folder):
    if os.path.lexists(folder): raise SystemExit(f"{folder} is there already")
    count = 0
    for path in inputs("tools"):
        os.makedirs(os.path.dirname(f"{folder}/{path}"), exist_ok=True)
        shutil.copy2(f"{ROOT}/{path}", f"{folder}/{path}", follow_symlinks=False)
        count += 1
    print(f"{count} files that the tools are made from")


def files(folder):
    found = {}
    for at, folders, names in os.walk(folder):
        for name in folders + names:
            if os.path.islink(os.path.join(at, name)): raise SystemExit(f"{at}/{name} is a link")
        for name in names: found[os.path.relpath(os.path.join(at, name), folder)] = sum_of(os.path.join(at, name))
    return found


def keep(name, folder, archive):
    sums = {n: s for n, s in files(folder).items() if n != "from.json"}
    with open(folder + "/from.json", "w") as f: json.dump({"name": name, "run": os.environ["GITHUB_RUN_ID"], "commit": os.environ.get("COMMIT", ""), "sums": sums}, f, indent=1)
    subprocess.run(["tar", "--create", "--use-compress-program", "zstd -T0 -10", "--file", archive, "--directory", folder, *sorted(os.listdir(folder))], check=True)
    print(f"{name}: {len(sums)} files, {os.path.getsize(archive) / 1e6:.0f} MB")


def gh(*words): return subprocess.run(["gh", *words], check=True, capture_output=True, text=True, timeout=1200).stdout


def is_ours(run, repo, branch=None):
    """Whether a run of ci-proofs in this repository made it, started by hand or by the clock. Its first job sees that the commit is
    one of the branch that it was started on, so no fork's commit gets this far. With a branch, only a run that was started on it."""
    r = json.loads(gh("api", f"repos/{repo}/actions/runs/{run}"))
    return (r["path"].split("@")[0] == WORKFLOW and r["event"] in ("workflow_dispatch", "schedule")
            and r["head_repository"]["full_name"] == r["repository"]["full_name"] == repo
            and (branch is None or r["head_branch"] == branch))


def runs_with(name, repo, branch=None):
    """Our own runs that have an artifact of this name which hasn't expired, the newest first."""
    found = json.loads(gh("api", f"repos/{repo}/actions/artifacts?name={name}&per_page=20"))["artifacts"]
    for it in sorted(found, key=lambda it: it["created_at"], reverse=True):
        run = str(it["workflow_run"]["id"])
        if it["name"] == name and not it["expired"] and is_ours(run, repo, branch): yield run


def download(run, name, folder, repo):
    os.makedirs(folder, exist_ok=True)
    gh("run", "download", run, "--repo", repo, "--name", name, "--dir", folder)


def fetch(name, folder):
    """Any fault here only means that it is built again."""
    repo = os.environ["GITHUB_REPOSITORY"]
    try:
        for run in runs_with(name, repo):
            shutil.rmtree(folder, ignore_errors=True)
            download(run, name, folder + "/in", repo)
            archive, = os.listdir(folder + "/in")
            subprocess.run(["tar", "--extract", "--use-compress-program", "zstd -d", "--file", f"{folder}/in/{archive}", "--directory", folder], check=True)
            shutil.rmtree(folder + "/in")
            with open(folder + "/from.json") as f: said = json.load(f)
            os.remove(folder + "/from.json")
            if (said["name"], said["run"], said["sums"]) == (name, run, files(folder)): print(run); return True
            print(f"::warning::{name} of run {run} isn't what it was, and isn't used", file=sys.stderr)
    except (Exception, SystemExit) as e:
        print(f"::warning::{name} couldn't be fetched, so it is built: {e} {getattr(e, 'stderr', '') or ''}", file=sys.stderr)
    shutil.rmtree(folder, ignore_errors=True)
    return False


def compare(old, new):
    a, b = files(old), files(new)
    if wrong := sorted(n for n in a.keys() | b.keys() if a.get(n) != b.get(n)):
        raise SystemExit(f"::error::the same input gave other bytes than the kept ones: {', '.join(wrong)}")
    print(f"{len(a)} files have the same bytes as the kept ones")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["export", folder]: export(folder)
        case ["key", part, *more] if part in PARTS: print(key(part, more))
        case ["fetch", name, folder]: sys.exit(0 if fetch(name, folder) else 1)
        case ["keep", name, folder, archive]: keep(name, folder, archive)
        case ["compare", old, new]: compare(old, new)
        case _: sys.exit(__doc__)
