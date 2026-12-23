# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""stage0 (reference/stage0/stage0.sh, BACKEND=backend-a64) on Modal's Linux machines.

stage0's results (the WORK steps and the flat image that assemble.sh writes, `executable`) are pure
data, so a many-core Linux container can make them, and only the final link (clang -arch arm64, Apple's
ld) has to run on the Mac. In the container the link is replaced by a copy: the output is the flat
image [0, bss), which backend-a64/container/link.sh on the Mac turns into a Mach-O.

The image is Debian slim, a Rust toolchain (antt's rust-toolchain.toml picks the nightly), and the public
repository cloned at COMMIT; antt --release is built in a layer of its own, so once per commit.

    MODAL_PROFILE=rattle modal run tools/modal/stage0_modal.py --jobs 8 --crates core --then addresses

--crates is a crate set (core: core + tools/arm64-ladder/ci/base-core, as bases.sh; std: bases.sh's std
base; stage1: compile_with_antt's list for compiler/cli/bootstrap). --then names a set to build next from
the first run's WORK with bootstrap/stage0-cache.sh (an incremental build). Results go to
tools/modal/results/<tag>/: result.json (times, CPU, RSS, phases, the cost estimate), steps.tsv (every
antt process), samples.tsv, the flat images and the sha256 of every file in each WORK. The run appends a
line to ledger.tsv.
"""

import base64
import json
import os
import pathlib
import time

import modal

COMMIT = os.environ.get("RATTLE_COMMIT", "d95e3d8c85f329f3e1ea20bc1c4153a04cf19b67")
REPO_URL = "https://github.com/punnerud/rattle-mpe.git"
REPO = "/opt/rattle"  # the clone; the Rattle tree is REPO/rattle
CORE_RATE = 0.0473 / 3600  # $ per physical core per second (modal billing rates, Functions)
GIB_RATE = 0.008 / 3600  # $ per GiB per second
HERE = pathlib.Path(__file__).resolve().parent

# Every antt process is logged by this wrapper, which is first on the PATH as `antt`.
ANTT_WRAPPER = r"""#!/bin/bash
t0=$(date +%s.%N)
tf=$(mktemp)
/usr/bin/time -f '%e %U %S %M' -o "$tf" /opt/antt/antt "$@"
rc=$?
t1=$(date +%s.%N)
target=-
for a; do case $a in *.antt) target=${a##*/}; target=${target%.antt} ;; esac; done
printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$t0" "$t1" "$rc" "$(tail -n 1 "$tf")" "$1" "$target" >> "${ANTT_STEPLOG:-/tmp/antt-steps.tsv}"
rm -f "$tf"
exit $rc
"""

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "curl", "ca-certificates", "build-essential", "pkg-config", "bash", "gawk", "sed", "grep",
                 "findutils", "coreutils", "diffutils", "time", "procps", "xz-utils", "zstd")
    .run_commands("curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain none")
    .env({"PATH": "/root/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"})
    .run_commands(
        f"git init -q {REPO} && cd {REPO} && git remote add origin {REPO_URL} && "
        f"git fetch -q --depth 1 origin {COMMIT} && git checkout -q FETCH_HEAD && git log --oneline -1")
    # antt, once per commit. Its rust-toolchain.toml installs the pinned nightly.
    .run_commands(
        f"cd {REPO}/antt && (rustup toolchain install || rustup show) && cargo build --release -p antt --target-dir /opt/antt-target && "
        "mkdir -p /opt/antt && cp /opt/antt-target/release/antt /opt/antt/antt && rm -rf /opt/antt-target && "
        "/opt/antt/antt --version || true")
    # One line: a heredoc would be split into Dockerfile commands.
    .run_commands(f"echo {base64.b64encode(ANTT_WRAPPER.encode()).decode()} | base64 -d > /usr/local/bin/antt && "
                  "chmod +x /usr/local/bin/antt")
)

app = modal.App("rattle-stage0", image=image)

# The crate sets, as manifests relative to the Rattle tree (R). bases.sh's apps are named as it names them.
SETS = {
    "core": "core R/library/core/src/lib.rt\napp R/tools/arm64-ladder/ci/base-core/main.rt core\n",
    # A ladder program (m1.1, exits 47), as tools/arm64-ladder/run.sh names it, for the byte comparison.
    "addresses": "core R/library/core/src/lib.rt\naddresses R/compiler/typeck/tests/addresses/src/main.rt core\n",
    "std": ("core R/library/core/src/lib.rt\nos R/library/os/src/lib.rt core\naccess R/library/access/src/lib.rt core os\n"
            "global R/library/global/src/lib.rt core\nalloc R/library/alloc/src/lib.rt core global\n"
            "heap R/library/heap/src/lib.rt core access os\nstd R/library/std/src/lib.rt core access alloc global heap os\n"
            "app R/tools/arm64-ladder/ci/base-std/main.rt core std\n"),
    "stage1": None,  # written in the container as compile_with_antt does
}

# Writes stage1.crates as bootstrap/steps.sh's compile_with_antt does, after generate_sources.
STAGE1_MANIFEST = r"""
set -euo pipefail
cd "$R"
source bootstrap/steps.sh
generate_sources
for crate in $(crates compiler/cli/bootstrap); do
  echo "$(name "$crate") $PWD/$(root "$crate")" $(for dependency in $(dependencies "$crate"); do name "$dependency"; done)
done > "$1"
"""

LINK_STUB = '#!/bin/bash\n# Modal: no Apple ld here, so the output is the flat image; link it on the Mac.\ncp "$1" "$2"\n'


def _sh(cmd, env=None, cwd=None, log=None, phases=None, t_zero=None):
    """Runs bash -c CMD; stderr lines are timestamped into PHASES. Returns (status, wall, rusage delta)."""
    import resource
    import subprocess

    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.time()
    proc = subprocess.Popen(["bash", "-c", cmd], env=env, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace")
    for line in proc.stdout:
        stamp = time.time() - (t_zero or start)
        if log is not None:
            log.write(f"{stamp:9.1f} {line}")
            log.flush()
        if phases is not None and len(phases) < 20000:
            phases.append([round(stamp, 1), line.rstrip()[:300]])
        print(f"{stamp:8.1f} {line}", end="", flush=True)
    status = proc.wait()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return status, time.time() - start, {"user": after.ru_utime - before.ru_utime,
                                         "sys": after.ru_stime - before.ru_stime}


def _sampler(stop, out, period=2.0):
    """Every PERIOD s: the antt processes, the sum of their RSS, the cgroup's memory."""
    def cgroup(name):
        try:
            return int(open(f"/sys/fs/cgroup/{name}").read().split()[0])
        except Exception:
            return -1

    t0 = time.time()
    while not stop.is_set():
        n = rss = top = 0
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                if os.readlink(f"/proc/{pid}/exe") != "/opt/antt/antt":
                    continue
                for line in open(f"/proc/{pid}/status"):
                    if line.startswith("VmRSS:"):
                        kib = int(line.split()[1])
                        n, rss, top = n + 1, rss + kib, max(top, kib)
            except Exception:
                continue
        out.append([round(time.time() - t0, 1), n, rss, top, cgroup("memory.current")])
        stop.wait(period)


def _hashes(work):
    import hashlib

    sums = {}
    for path in sorted(pathlib.Path(work).rglob("*")):
        if path.is_file() and not path.is_symlink():
            sums[str(path.relative_to(work))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return sums


def _cpu_info():
    model = "?"
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    except Exception:
        pass
    return {"model": model, "nproc": os.cpu_count()}


@app.function(timeout=3600, retries=0, cpu=4.0, memory=(4096, 24576))
def stage0(jobs: int, crates: str, then: str = "", job_memory: int = 4, scratch: str = "/tmp") -> dict:
    """Cold stage0 run of the crate set CRATES at JOBS, then (if THEN) an incremental run from its WORK.

    SCRATCH holds the WORK folders and antt's cache: /tmp (the container's disk) or /dev/shm (memory).
    """
    import subprocess
    import threading

    t_zero = time.time()
    R = f"{REPO}/rattle"
    run = pathlib.Path(scratch) / "run"
    run.mkdir(parents=True, exist_ok=True)
    pathlib.Path(f"{R}/bootstrap/backend-a64/container/link.sh").write_text(LINK_STUB)
    env = dict(os.environ, LC_ALL="C", JOBS=str(jobs), JOB_MEMORY=str(job_memory), BACKEND="backend-a64",
               SKIP_BACKEND_PROOF="1", LOCK="none", ANTT_CACHE_DIR=str(run / "antt-cache"),
               ANTT_STEPLOG=str(run / "steps.tsv"))
    for name in ("ANTT", "TIME", "MAX_TYPE_DEPTH", "SEARCH_DEPTH", "MAX_MACRO_DEPTH", "SOURCE_BYTES", "WORK"):
        env.pop(name, None)
    result = {"jobs": jobs, "crates": crates, "then": then, "commit": COMMIT, "cpu": _cpu_info(), "runs": {},
              "scratch": scratch}
    log = open(run / "log.txt", "w")

    samples, stop = [], threading.Event()
    sampler = threading.Thread(target=_sampler, args=(stop, samples), daemon=True)
    sampler.start()

    # stage0.sh runs reference/mounts/generate.sh --check and bootstrap/mounts/generate.sh itself (about
    # 100 s here, in Bash over many small files), so they are not run before it as CI does.

    def manifest(which, path):
        if SETS[which] is None:
            pathlib.Path(run / "stage1.sh").write_text(STAGE1_MANIFEST)
            st, w, _ = _sh(f"bash {run}/stage1.sh {path}", env=dict(env, R=R), cwd=R, log=log, t_zero=t_zero)
            result["stage1_manifest"] = {"status": st, "wall": round(w, 1)}
            env.update(SKIPPED=f"{R}/bootstrap/skipped", UNCOMPILED=f"{R}/bootstrap/uncompiled")
        else:
            path.write_text(SETS[which].replace("R/", R + "/"))
        return path

    def one(label, which, base, work):
        crates_file = manifest(which, run / f"{which}.crates")
        output = run / f"{label}.bin"
        steps_before = (run / "steps.tsv").stat().st_size if (run / "steps.tsv").exists() else 0
        phases = []
        cmd = f"bash bootstrap/stage0-cache.sh {base} {crates_file} {output}"
        status, wall, cpu = _sh(cmd, env=dict(env, WORK=str(work)) if work else env, cwd=R, log=log,
                                phases=phases, t_zero=t_zero)
        image_path = pathlib.Path(work or base) / "executable"
        steps = (run / "steps.tsv").read_text()[steps_before:] if (run / "steps.tsv").exists() else ""
        entry = {"status": status, "wall": round(wall, 1), "cpu_user": round(cpu["user"], 1),
                 "cpu_sys": round(cpu["sys"], 1), "phases": phases, "steps": steps,
                 "executable": image_path.read_bytes() if image_path.exists() else None,
                 "hashes": _hashes(work or base) if pathlib.Path(work or base).exists() else {}}
        maxrss = [int(line.split("\t")[3].split()[3]) for line in steps.splitlines()
                  if len(line.split("\t")) > 3 and len(line.split("\t")[3].split()) == 4]
        entry["max_step_rss_kib"] = max(maxrss, default=0)
        result["runs"][label] = entry
        return status

    status = one("cold", crates, run / "base", None)
    if status == 0 and then:
        one("then", then, run / "base", run / "then.work")

    stop.set()
    sampler.join(timeout=10)
    result["samples"] = samples
    result["peak_rss_sum_kib"] = max((s[2] for s in samples), default=0)
    result["peak_cgroup_bytes"] = max((s[4] for s in samples), default=-1)
    try:
        result["cgroup_memory_peak"] = int(open("/sys/fs/cgroup/memory.peak").read())
    except Exception:
        result["cgroup_memory_peak"] = -1
    try:
        result["cgroup_cpu_stat"] = open("/sys/fs/cgroup/cpu.stat").read()
    except Exception:
        result["cgroup_cpu_stat"] = ""
    result["df"] = subprocess.run(["df", "-h", "/tmp", "/dev/shm"], capture_output=True, text=True).stdout
    result["container_wall"] = round(time.time() - t_zero, 1)
    log.close()
    result["log"] = (run / "log.txt").read_text()[-200000:]
    return result


def resources(jobs: int, crates: str):
    """CPU (physical cores) and memory (request, limit in MiB) for a run at JOBS."""
    cpu = float(max(jobs, 2))
    if crates in ("std", "stage1"):
        # Resolving std's names takes 17 GB alone (reference/stage0/README.md); Ends of stage 1 8.7 GB.
        request, limit = max(24, 3 * jobs) * 1024, max(48, 5 * jobs + 16) * 1024
    else:
        request, limit = (2 * jobs + 2) * 1024, (4 * jobs + 8) * 1024
    return cpu, (request, min(limit, 344064))


def cost(result: dict, cpu: float, memory_request_mib: int) -> dict:
    """The estimate: cores x seconds and GiB x seconds, each the greater of the request and the use."""
    wall = result["container_wall"] + 30  # start-up and shut-down, which are billed too
    cpu_used = sum(r["cpu_user"] + r["cpu_sys"] for r in result["runs"].values())
    cores = max(cpu, cpu_used / max(result["container_wall"], 1) / 2)  # one physical core is 2 vCPU
    peak_gib = max(result["peak_cgroup_bytes"], result["cgroup_memory_peak"], 0) / 2**30
    peak_gib = max(peak_gib, result["peak_rss_sum_kib"] / 2**20)
    gib = max(memory_request_mib / 1024, peak_gib)
    dollars = cores * wall * CORE_RATE + gib * wall * GIB_RATE
    return {"billed_wall": round(wall, 1), "cores": cores, "gib": round(gib, 2), "dollars": round(dollars, 4)}


@app.local_entrypoint()
def main(jobs: int = 4, crates: str = "core", then: str = "", tag: str = "", timeout: int = 3600,
         scratch: str = "/tmp"):
    cpu, memory = resources(jobs, crates)
    tag = tag or f"{crates}-j{jobs}-{time.strftime('%Y%m%d-%H%M%S')}"
    out = HERE / "results" / tag
    out.mkdir(parents=True, exist_ok=True)
    print(f"stage0 on Modal: {crates} JOBS={jobs} cpu={cpu} memory={memory} timeout={timeout} -> {out}")
    started = time.time()
    result = stage0.with_options(cpu=cpu, memory=memory, timeout=timeout, retries=0).remote(
        jobs, crates, then, scratch=scratch)
    result["local_wall"] = round(time.time() - started, 1)
    result["resources"] = {"cpu": cpu, "memory": memory, "timeout": timeout}
    result["cost"] = cost(result, cpu, memory[0])

    write(out, result)
    line = "\t".join(str(x) for x in (time.strftime("%F %T"), tag, crates, then or "-", jobs, cpu, memory[0],
                                       result["container_wall"], result["cost"]["cores"], result["cost"]["gib"],
                                       result["cost"]["dollars"]))
    ledger = HERE / "ledger.tsv"
    if not ledger.exists():
        ledger.write_text("when\ttag\tcrates\tthen\tjobs\tcpu\tmem_request_mib\twall_s\tcores_billed\tgib_billed\tdollars\n")
    with ledger.open("a") as f:
        f.write(line + "\n")
    print(json.dumps({k: result[k] for k in ("container_wall", "peak_rss_sum_kib", "cgroup_memory_peak", "cost")}))
    for label, entry in result["runs"].items():
        print(label, "status", entry["status"], "wall", entry["wall"], "cpu", entry["cpu_user"] + entry["cpu_sys"],
              "max step RSS KiB", entry["max_step_rss_kib"])


def write(out: pathlib.Path, result: dict):
    for label, entry in result["runs"].items():
        flat = entry.pop("executable", None)
        if flat is not None:
            (out / f"{label}.flat").write_bytes(flat)
        entry["flat_bytes"] = len(flat) if flat is not None else 0
        (out / f"{label}.steps.tsv").write_text(entry.pop("steps"))
        (out / f"{label}.hashes.json").write_text(json.dumps(entry.pop("hashes"), indent=0, sort_keys=True))
        (out / f"{label}.phases.tsv").write_text("".join(f"{t}\t{line}\n" for t, line in entry.pop("phases")))
    (out / "samples.tsv").write_text("t\tantt\trss_sum_kib\trss_max_kib\tcgroup_bytes\n" +
                                     "".join("\t".join(map(str, s)) + "\n" for s in result.pop("samples")))
    (out / "log.txt").write_text(result.pop("log"))
    (out / "result.json").write_text(json.dumps(result, indent=1, sort_keys=True))
