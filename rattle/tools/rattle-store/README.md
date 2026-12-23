# rattle-store

Keeps the results of the compiler's checking steps, and takes one from the store if nothing that it was made from has
changed. In a full check of the ARM64 proofs, 35 to 47 % of the time went to `core`, `std` and the rest of the library,
which hardly ever change.

It stands where the compiler does, so the scripts that run `$RATTLE` need no change:

```sh
export RATTLE_REAL=/path/to/rattle-aarch64-macos
export RATTLE_STORE=/path/to/store            # its own folder; several runs may share it at once
export RATTLE=$PWD/rattle/tools/rattle-store/rattle-store.py
bash rattle/compiler/backend/arm64/check.sh OUT
```

`$RATTLE_STORE/log.tsv` says of each step whether it was a `hit`, was `stored`, or why it couldn't be. The store drops
what was used longest ago once it's over `RATTLE_STORE_GB` (80). To empty it, delete the folder.

A step that has waited `RATTLE_STORE_WAIT` seconds (30) for another run's lock runs the compiler without the store, and the log says
`no-lock`. `quick.py` can't do without the store, so it stops with exit code 2 and says why.

`rattle-store.py why CRATE STEP` prints the lines that differ between the keys of the newest two results for that step, and
`why KEY KEY` those of any two, named as in the log. They tell why a step got no hit: another compiler, option, file or interface.

## What a key covers

SHA-256 of everything that a step can read: the compiler's own bytes, the step and its options, the crate's `src`
folder, each `--antt` file, the interfaces and contracts of the crates below with the files beside them, the logic's
sources and the checked logic. So a change far down gives new keys to all that rests on it, but only if it changes
what the crates above read.

`--threads` and the prover's `.cache` folders aren't in the key, since they only save time.

- A step with an option that the script doesn't know runs as if there were no store. So does a crate with a path that
  leaves its folder.
- A line of a file in `lemmas/` that is blank or only a `-- ` comment isn't in the key, as the outputs don't depend on it. A file with
  a block comment or another language's syntax counts whole. So do `specs/` and `proofs/`, whose text the compiler reads itself,
  and all files if the step isn't `--untracked`, as it then records their hashes. A step that printed something may have named lines, so its result is
  only for the very same text. Comments in Rattle files count, since a panic's message has its line.
- Only accepted results are kept, never refusals.
- The logic step trusts the checked files that it finds in its output folder, so they are in its key.
- A step never starts from the crate's own earlier `.cache`, and one that finds such a folder adds nothing to the store. AnTT's
  [soundness record](../../../antt/docs/soundness-record.md) lists open faults of its cache, some of which accept false statements.
- The key is computed again after the step. If an input changed as it ran, the result isn't kept.
- A result is used only if its files still have the hashes that they were stored with.
- The logic libraries that a step is given are in its key, as they are in the compiler's own outputs. `prove.py` gives a crate only
  the layer that it needs, so a change to the ARM64 model leaves `core` as it was.

## Comparing

With `RATTLE_STORE_COMPARE=1` every step runs, and one that is in the store is compared with it, byte for byte. The log then says
`compared`, and `same` or `DIFFERS`. [compared.tsv](compared.tsv) lists what has been compared so far.

## When not to use it

**Before a push to `main` or a release, run the check with the compiler itself, in a new folder and without `COPY_LAYERS`.** A result from the store is no
better than the key: if a step read something that isn't in it, an old result could hide a proof that no longer holds.
Anyone who can write in the folder can also put results there, so it isn't for sharing with others.

## After a process was ended in the middle

A result is written in a folder of its own and renamed into place when it's whole, and each file is compared with its
hash before it's used. So an ended process leaves at most a folder `new-*` or `old-*`, which nothing reads.
`python3 check.py`, with nothing else running, reads every result again; `--remove` drops what is damaged or left over.

`python3 test.py` checks, with a stand-in for the compiler, that a change to each kind of input runs the step again.
