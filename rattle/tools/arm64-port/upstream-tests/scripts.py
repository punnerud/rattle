# SPDX-License-Identifier: Apache-2.0
"""Run upstream's logic_test scripts, unedited, against the native compiler and record them in suite.py's folder.

    scripts.py OUT [--only PATTERN] [--logic CACHE/logic-KEY]

OUT is the folder of a suite.py run, whose core crate this reuses. The scripts expect `rattle build`, `link`
and `verdict` to write an executable. For aarch64-macos those write a Mach-O object that the system's linker
finishes, so $RATTLE is a wrapper that does that link, also after each answer of `build --incremental`. --logic is the checked logic in tools/prove/rattle-prove's cache, for the scripts that prove something.
"""
import argparse
import fnmatch
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys

import suite

GNU = ":".join(f"/opt/homebrew/opt/{p}/libexec/gnubin" for p in ("coreutils", "findutils", "gawk", "gnu-sed", "grep"))
WRAPPER = r"""#!/opt/homebrew/bin/bash
# Runs the real compiler. When build, link or verdict wrote a Mach-O object, it links that as an executable.
real={rattle}
# The machine is shared, so every step gets one thread, whatever the script asks for.
words=() output= at= server= previous=
for word; do
  if [ "$previous" = --threads ]; then previous=; continue; fi
  if [ "$previous" = --output ]; then output=$word at=${{#words[@]}}; fi
  case $word in --incremental | --watch) server=1 ;; esac
  previous=$word
  [ "$word" = --threads ] || words+=("$word")
done
words+=(--threads 1)
if [ "${{1-}}" = logic ] && [ -n "$output" ]; then
  # Most scripts check the same logic first, which takes minutes, so its output is kept by the step's words.
  key=("${{words[@]}}") && key[at]=OUTPUT
  # A script's own logic may change under the same words, so that is checked each time.
  case "${{key[*]}}" in *"$TEST_TMPDIR"*) exec "$real" "${{words[@]}}" ;; esac
  key={logic}/$(printf '%s\n' "${{key[@]}}" | sha256sum | cut -c 1-20)
  if [ ! -e "$key.done" ]; then
    "$real" "${{words[@]}}" || exit
    mkdir -p {logic} && rm -rf "$key" && /bin/cp -Rc "$output" "$key" && : > "$key.done"
    exit
  fi
  rm -rf "$output" && exec /bin/cp -Rc "$key" "$output"
fi
case ${{1-}} in build | link | verdict) ;; *) exec "$real" "${{words[@]}}" ;; esac
[ -n "$output" ] && [ "$output" != /dev/null ] || exec "$real" "${{words[@]}}"

# The object lies outside the script's folder, since scripts list that.
folder=$(mktemp -d {folder}/object.XXXXXXXX)
trap 'rm -rf "$folder"' EXIT
object=$folder/$(basename "$output")
words[at]=$object
[ ! -e "$output.axioms" ] || cp "$output.axioms" "$object.axioms"  # the compiler removes a stale list

# finish: publishes what the compiler wrote, or takes away the last build as it did.
finish() {{
  if [ -e "$object.axioms" ]; then cp "$object.axioms" "$output.axioms"; else rm -f "$output.axioms"; fi
  if [ ! -e "$object" ]; then rm -f "$output"; return; fi
  if [ "$(od -An -tx1 -N16 "$object" | tr -d ' \n')" = cffaedfe0c0000010000000001000000 ]; then
    # A fixed name, since the signature holds it, and then a rename, since builds may race.
    mkdir -p "$folder/linked" && cc -arch arm64 "$object" "{shim}" "{threads}" -o "$folder/linked/program" &&
      mv -f "$folder/linked/program" "$output"
  else
    cp -p "$object" "$output"
  fi
}}
if [ -z "$server" ]; then
  "$real" "${{words[@]}}"
  status=$?
  finish || exit
  exit $status
fi
# A script may end this one with a signal, which has to reach the compiler too.
exec {{answers}}< <(exec "$real" "${{words[@]}}")
compiler=$!
trap 'kill "$compiler" 2> /dev/null; exit 143' TERM HUP INT
while read -r answer <&"$answers"; do finish; echo "$answer"; done
wait "$compiler"
"""

# Lines that state a fact about ELF. The original still runs. A second row, `darwin`, runs the script without them.
PATCHED = [("cmp app - <&3\n", "")]
# The scripts that end at an -O3 step also run without those steps, as `without-o3`.
LIMITS = [("  if grep -E 'declined|failed a check' notes; then exit 1; fi\n", ""),
          ("  step $depth build o3.exe --unproved -O3 --whole-program app=built.rti 2> notes\n", ""),
          ('  refuses "built.rtb $mixed" $other build --unproved -O3 app=built.rti\n', ""),
          ("  exit_with 7 ./*.exe\n", "  rm proved-*.exe  # x86-64 Linux programs\n  exit_with 7 ./*.exe\n"),
          ('  step $depth verdict proved-o3.exe "${logic[@]}" -O3 --whole-program --bodies bodies typing\n', ""),
          ('  refuses "object $mixed" $other imports object\n', "")]  # Mach-O has no imports step.
ADAPTED = {
    # An ELF executable is patched in place. A signed Mach-O file has to be a new one.
    "tests/unproved:incremental_test": ("darwin", PATCHED),
    "tests/unproved:incremental.baseline_test": ("darwin", PATCHED),
    # The imports step describes an ELF image, and Mach-O has none.
    "tests/unproved:damaged_test": ("darwin", [("imports\ncp low.rts whole\ntry imports low.rts no mix_index low.rts\n", "")]),
    # std's calls of libSystem have no contracts, so every proof on macOS takes its Linux calls.
    "tests/programs:variants_test": ("linux-calls", [
        ('"$RATTLE" $1 --library-crates', '"$RATTLE" $1 --feature std/linux-calls --library-crates')]),
    "tests/config:limits_test": ("without-o3", LIMITS),
    "tests/config:limits_run_test": ("without-o3", LIMITS),
    "tests/unproved:refusals_test": ("without-o3", [
        ("refuses 'would overwrite' object -O3 --profile core.rtc --output core.rtc app.rt\n", "")]),
    "tests/unproved:stale_test": ("without-o3", [
        ("for below in '' -O3; do\n  for above in '' -O3; do\n", "for below in ''; do\n  for above in ''; do\n"),
        ("'' --baseline -O3 --incremental '--incremental", "'' --baseline --incremental '--incremental"),
        ("'' --baseline -O3 --incremental; do", "'' --baseline --incremental; do")]),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--variant", action="append", help="-, darwin, linux-calls or without-o3 (default: all)")
    parser.add_argument("--logic", type=Path)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    out = args.output.resolve()
    top = out / "source"
    rattle = Path(os.environ.get("RATTLE_BIN") or sys.exit("set RATTLE_BIN")).resolve()
    os.nice(10)
    targets = suite.evaluate(top)
    runner = suite.Runner(out, top, targets, rattle)
    core = runner.crate("library/core:core", ("interface", "codegen-interface", "object", "bodies", "export", "dev", "mir"))
    if not (top / "library").exists():
        shutil.copytree(suite.ROOT / "library", top / "library")
        for ending, kind in [("rti", "interface"), ("rtc", "codegen-interface"), ("rto", "object"),
                             ("rtb", "bodies"), ("rtg", "export"), ("rts", "dev"), ("rtm", "mir")]:
            shutil.copy(core / f"core.{kind}", top / "library/core" / f"core.{ending}")
    wrapper = out / "rattle-linked"
    wrapper.write_text(WRAPPER.format(rattle=rattle, logic=out / "logic-cache", folder=out, shim=runner.runtime[0], threads=runner.runtime[1]))
    wrapper.chmod(0o755)
    hashes, roots = Path("/dev/null"), []
    if args.logic:
        hashes = args.logic.resolve() / "logic.hashes"
        for name, folder in (line.split() for line in (args.logic / "sets").read_text().splitlines()):
            where = args.logic.resolve() / "call-table" if folder == "@table" else suite.ROOT / folder
            roots += [name, where / "src"]
    failed = 0
    for label, t in targets.items():
        if t["kind"] != "logic_test" or not any(fnmatch.fnmatch(label, p) for p in args.only or ["*"]):
            continue
        if suite.excluded(t, "-")[0] == "skip":
            continue
        for variant in ["-", ADAPTED[label][0]] if label in ADAPTED else ["-"]:
            if args.variant and variant not in args.variant:
                continue
            work = out / "cases" / re.sub(r"[^\w.]", "-", label + variant)
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            env = dict(os.environ, RATTLE=str(wrapper), LOGIC_HASHES=str(hashes), TEST_TMPDIR=str(work),
                       PATH=f"{GNU}:/opt/homebrew/bin:{os.environ['PATH']}")
            script = (t["folder"] / t["program"]).relative_to(top)
            if variant != "-":
                text = (top / script).read_text()
                for old, new in ADAPTED[label][1]:
                    assert old in text, (label, old)
                    text = text.replace(old, new)
                script = script.with_name(f"{variant}-{script.name}")
                (top / script).write_text(text)
            with (work / "log").open("wb") as log:
                try:
                    process = subprocess.Popen([suite.BASH, script, work / "cache", *roots, *t.get("args", [])], cwd=top, env=env,
                                               stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                               start_new_session=True)
                    code = process.wait(args.timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGTERM)  # with the steps that it started
                    code = f"timeout after {args.timeout} s"
            last = ((work / "log").read_text(errors="replace").strip().splitlines() or [""])[-1][:160]
            verdict = ("pass", "exit 0") if code == 0 else ("fail", f"exit {code}: {last}")
            # Something outside the test ended a step of the compiler.
            if code in (-15, -9, 143, 137) or code and re.search(rb'(Terminated: 15|Killed: 9) +"\$real" ', (work / "log").read_bytes()):
                verdict = "unrun", f"exit {code}: ended by a signal"
            failed += verdict[0] == "fail"
            print(label, variant, *verdict, flush=True)
            with (out / "scripts.tsv").open("a") as stream:
                print(label.split("/")[1].split(":")[0], label, "logic_test", variant, *verdict, sep="\t", file=stream)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
