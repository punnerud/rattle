#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""corpus.py COMPILER TREE OUT [--jobs N] [OPTION...]: builds the test programs of TREE/rattle for aarch64-macos, one object each.

It reads the BUILD.bazel files for each binary's crates. OPTION goes to `rattle build`: --baseline, or -O3 --whole-program,
or none for Quick. It prints how each ended, and words.py takes the objects. A program that this compiler refuses is only
named, with the reason, since many of them are for Linux or need a proof."""
import concurrent.futures, os, re, subprocess, sys

LIBRARY = "core os access global alloc heap std".split()


def main():
    compiler, tree, out = sys.argv[1:4]; options = sys.argv[4:]; jobs = 1
    if "--jobs" in options: i = options.index("--jobs"); jobs = int(options[i + 1]); del options[i:i + 2]
    root = os.path.realpath(tree) + "/rattle"; targets = {}
    for folder, folders, files in os.walk(root):
        folders[:] = [f for f in folders if f not in (".git", "bazel", "node_modules")]
        if "BUILD.bazel" not in files: continue
        text = open(folder + "/BUILD.bazel").read(); at = "//" + os.path.relpath(folder, root)
        for kind, body in re.findall(r"^rattle_(library|binary)\(\n(.*?)^\)", text, re.S | re.M):
            name = re.search(r'^    name = "([^"]+)"', body, re.M)
            if not name: continue
            deps = re.search(r"^    deps = \[(.*?)\]", body, re.S | re.M); given = re.search(r'^    (?:crate_root|root) = "([^"]+)"', body, re.M)
            own = re.search(r'^    crate_name = "([^"]+)"', body, re.M)
            files_ = [given[1]] if given else ["src/lib.rt", "src/lib.rs", "src/main.rt", "src/main.rs"]
            path = next((f"{folder}/{f}" for f in files_ if os.path.exists(f"{folder}/{f}")), None)
            targets[f"{at}:{name[1]}"] = (
                kind, own[1] if own and own[1] else re.sub(r"\W", "_", name[1].split(".")[0]), path,
                # bazel/rules.bzl gives each crate `core` first, unless it says otherwise.
                ([] if re.search(r"uses_core = False", body) or at == "//library/core" else ["//library/core:core"])
                + [label(d.removeprefix("@rattle"), at) for d in re.findall(r'"([^"]+)"', deps[1] if deps else "")])
    os.makedirs(out, exist_ok=True)

    def build(target):
        crates, seen = [], set()
        def add(t):
            if t in seen: return
            seen.add(t)
            if t not in targets or not targets[t][2]: raise KeyError(t)
            for d in targets[t][3]: add(d)
            crates.append(t)
        try: add(target)
        except KeyError as e: return target, f"no source for {e}"
        named = [f"{targets[t][1]}={targets[t][2]}" + "".join("," + targets[d][1] for d in targets[t][3]) for t in crates]
        library = [n for n in LIBRARY if any(targets[t][1] == n for t in crates)]
        file = out + "/" + re.sub(r"\W+", "-", target[2:]) + ".o"
        r = subprocess.run(["nice", "-n", "10", compiler, "build", "--unproved", "--threads", "1", "--target", "aarch64-macos", "--library-crates", ",".join(library),
                            "--crate-name", targets[target][1], "--output", file, *options, *named], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        said = [l for l in r.stderr.splitlines() if l.startswith("error")]
        return target, "built" if not r.returncode else (said or ["failed"])[0][:160]

    programs = sorted(t for t, it in targets.items() if it[0] == "binary" and it[2] and t.startswith("//tests") and "." not in t)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        ended = []
        for target, how in pool.map(build, programs): ended.append((target, how)); print(f"{target}: {how}", flush=True)
    print(f"{sum(how == 'built' for _, how in ended)} of {len(ended)} programs built")


def label(d, at):
    if d.startswith(":"): return at + d
    return d if ":" in d else d + ":" + d.rsplit("/", 1)[-1]


if __name__ == "__main__": main()
