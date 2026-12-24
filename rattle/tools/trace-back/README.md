# Trace back

> **An experimental development tool and demo.** It's outside what Rattle MPE proves, and no part of [M7](../../docs/STATUS.md). A program that doesn't use the crate `traceable` contains none of it. One that does has no marks in an ordinary build, but still has that crate's page elements and state functions. [What it costs](#what-it-costs-to-be-able-to-swap) is below.

Mark something in a running Rattle program, get the code behind it, change it, and put the change in the program while it runs. A person marks and approves. An LLM, or a person at a terminal, does the rest through a local tool.

**It works only for programs that use the crate `traceable`:** the program describes its page with that crate's elements, keeps its state in types with `#[derive(Keep)]`, and is run by its `serve`. It can't be attached to another program. `shop/` and `world/` are two examples.

**It's a development tool on 127.0.0.1, not for a public network.** It's for native arm64 macOS only. Don't forward its port, and don't run a shop for real customers on it. It proves nothing itself: where it says "proved", `rattle-prove` has checked the contracts of that crate.

**What an agent may do,** when it has only this tool's commands:

| Without asking you | Only when you say yes on the page | Never |
|---|---|---|
| See the page and the state, with private fields hidden | Put a version in the running program (`swap`) | Click, pay or type in the running program |
| Read and change its own copy of the source | Take it back (`undo`) | Answer the page's questions |
| Compile it, run it beside the program and prove it | Write it to your project (`keep`) | See private fields that you haven't shown it |

What it writes also runs without asking you, in macOS's sandbox: no network, no file writes, no other processes, and no reading of files under `/Users`, `/Volumes` and the temporary folders, except the version's own. That limits mistakes. It isn't a wall against code that is made to break out. An agent with a shell of its own has all your rights, and none of this holds it back.

## Write your own program

The Homebrew package has two commands for this from version 2026.12.23.3. The next Python package will have them too. Both are experimental.

```sh
rattle-live new counter
cd counter
rattle-live
```

It prints an address. Open it and press **Add** a few times. Then change `STEP` in `app/src/main.rs` and save. The new code takes over, and the count is kept. If your change doesn't compile, the page and the terminal say why, and the old version goes on.

To find the code behind something, press **Mark** on the page and click it. Then, in the same folder in another terminal:

```sh
rattle-trace                # the lines behind what you marked
rattle-trace app::view      # the line of a function
rattle-trace 0x1a2b         # the line of an address in the running program
```

With the Python package, write `python -m rattle_native live` and `python -m rattle_native trace` instead.

- **Saving is your yes.** Each save that compiles, and is proved where there are proofs, takes over without a question. So an agent that can write your files can swap in code too. `--no-watch` turns this off, and then only the page activates.
- **Whoever has the address can use the page,** and a yes there runs code on your Mac. The server is on 127.0.0.1 only. Keep the address to yourself.
- **If an agent's version is kept while you have saved the same file,** both changes go in the file, unless they are on the same lines. Then yours stays, the page says so, and the agent's change to that file is gone from the running program.
- **To go back,** undo the change in your editor and save.
- **If you change the state's type,** `app/src/change.rs` has to say how the old state becomes the new one. If it doesn't, the swap is refused. See [The state](#the-state).
- **What can't be undone,** such as a payment or a sent message, isn't taken back by a swap or an undo.
- **For an editor or an agent:** `rattle-live --json` prints one JSON object for each event (`ready`, `building`, `swapped`, `refused`, `waiting`), and `rattle-trace --json` gives the whole trace. `rattle-trace help` lists the other commands, which always give JSON, and `rattle-trace mcp` is the MCP server.
- **Where things are:** the versions and state in `~/Library/Caches/rattle-mac/live` (or `$RATTLE_STORE/live`), in a folder for each program. `--folder` chooses another. Your state is lost if you empty that cache. Nothing is written where Rattle is installed.
- **Your copy of `traceable`** is in the new folder. If a later version of the tool has another one, it says so at the start.

## Run the examples from a checkout

You need an Apple Silicon Mac with macOS 13 or later, Xcode's Command Line Tools (`xcode-select --install`, which has Python 3.9) and [Homebrew](https://brew.sh). Homebrew's package has the compiler, its library and Bash. The examples come from a checkout.

```sh
brew install punnerud/rattle/rattle-macos
git clone --depth 1 https://github.com/punnerud/rattle-mpe
cd rattle-mpe/rattle/tools/trace-back
export RATTLE_BIN="$(brew --prefix)/bin/rattle"
/usr/bin/python3 host.py shop/shop.crates --folder ~/shop-run
```

The first start compiles the example and proves what it needs. That took 2 minutes and 220 MB on a busy M3 Pro, with nothing in place from before.

It prints an address when it's ready. Stop it with Ctrl-C: the next start goes on where it was. All that it writes is in `~/shop-run`, but for the build store in `~/Library/Caches/rattle-mac`.

Open the address, press **Mark**, and click the total. Then, in the same folder in another terminal, with the same `RATTLE_BIN`:

```sh
t() { /usr/bin/python3 tool.py --folder ~/shop-run "$@"; }
t help                    # all the commands
t trace
t source function=prices::member_price
t edit file=prices/src/lib.rt "old_text=price / 10" "new_text=price / 5"
t build
t compare                 # the page now shows both versions
t swap                    # the page asks you; add mode=restart for stop, dump, start and load
t finish action=undo      # or keep, which also writes the edit to the project
```

An LLM gets the same commands from the MCP server `python3 tool.py --folder ~/shop-run mcp`, over stdio. It calls no LLM and needs no key.

## How it works

| Part | What it does |
|---|---|
| `host.py`, `live.py`, `worker.py` | The process that stays. It owns the page, the tool's socket, the input since each snapshot, and a process for each version |
| `page.html` | The user's page: the program, the marking, the questions |
| `tool.py` | The commands, as CLI and MCP |
| `cli.py`, `template/` | The installed commands `rattle-live` and `rattle-trace`, and the program that `new` makes |
| `trace.py`, `macho.py`, `source.py` | From stack addresses to functions, MIR items and lines |
| `build.py` | Versions, by the compiler's own steps |
| `sets.py`, `trial.py` | Each session's edits, compared at every `edit`, and the trial version with all of them |
| `mapped.py`, `journal.py` | What a killed host goes on from |
| `shadow.py`, `probe.py`, `traceable/probe.c` | The comparison, and the first function that differs |
| `traceable/` | What a program links: the elements, and the walk of its state |
| `shop/` | The example |
| `world/` | A second example, which goes on by itself |
| `draw.js` | Draws a program's `canvas` element |

**A version is a process of its own**, in macOS's sandbox with no network, no file writes, no children and no reading of your files. Units of state (an order, in the example) move between the two processes. So the old code is gone when its process ends, and no pointer can lead back to it.

**The map isn't stored.** `trace` builds the source again and compares all code with the running program's memory. If it differs, it tries the source that was recorded with the version, and says so. If that differs too, it refuses and gives no line.

**Where a line comes from** is in each answer: from the compiler (`Location::caller()`, for the element itself), or from scanning the source (definitions and callers). `Location::caller()` is empty in a crate that isn't unconfined. The trace then says "no place recorded", and gives the function and its definition but no guess of a line.

**The marks are only in development builds**, under the feature `traceable/dev`. The tests check that an ordinary build has the same code as one whose source has no marks.

**Development builds use `--baseline`.** Only the baseline keeps a chain of frame records of its own, at x5. Quick's and O3's code has none, so nothing there can be traced back this way (`tests/rattle-mac/deep-calls.sh`), and it inlines. No compiled function writes x29. The baseline's chain is on a stack of our code's own at x4. With a compiler whose baseline has the older encoder (`build-native.sh --quick-arm64`), it refuses to build.

## A world that goes on by itself

```sh
python3 host.py world/world.crates --folder /tmp/world-run --tick 33
```

320 creatures fly over a lake, and the number of ticks since the start is always in the picture. `--tick 33` gives the program the action `tick` every 33 ms, or less often if the machine is busy. The program works out all movement and colour, and the page only draws the shapes that the `canvas` element lists.

The crate `flight` moves the creatures, and two of its contracts are proved: after a step each creature is inside the world, and the creatures are the same ones in the same order. The crate `world` steers and draws them and isn't proved. A build proves `flight` again only if `flight` changed.

## Several developers at once

Each session has its own copy of the source. For a session with a name of its own, set `TRACE_BACK_NAME`. At each `edit`, the host compares that copy with every other one and answers at once:

- **A collision:** both changed the same item, or one changed what the other removed.
- **A contract or a type that the other's code uses** has changed.
- **A body that the other's code calls** has changed. This is only a notice, since both can go in.
- **Text that doesn't parse yet** stays private, and nobody else is told.

Nothing is blocked. The other session gets a notice with its next answer, or at once from `watch`. `claim` tells the others what you mean to change, and `diff` shows what your copy changes in the running version. When another version takes over, each copy gets it under its own edits.

The rule is `merge_check.py`'s, and `sets.py` only runs it in memory. `RATTLE_MERGE_CHECK` can name another folder that has it. `tests/sets_test.py` compares the two on all 272 ordered pairs of 17 edits, and they gave the same answers: 18 collisions, 34 to prove or check again, and 220 free. It took 4 to 5 ms for each pair in memory, and 416 to 752 ms with git, in two runs. The check reads the source only. It doesn't say that two edits are right together.

A whole `edit`, from the call to the answer, took a median of 6 ms with two sessions, 8 ms with four and 12 ms with eight, and 21 ms at most, in 180 edits on a Mac with a load average of 30. The other session had its notice after 13 ms (median of 20). The answer doesn't wait until the file is written. The next command that reads the copy, such as `source` or `build`, does.

### The trial version

Nobody has to call `build`. After each edit, the host puts together the edits of all sessions that compile, and runs the result beside the live program, on the same input and with nothing sent outside. The page shows both.

- **An edit comes in when it compiles,** marked "not proved yet". An error is told only to its author. If it compiles alone but not with the others' edits, both sides are told.
- **When a newer version comes,** the trial goes over to it with the data that it has. If the shape of the data is another one, it begins again from the live program's data.
- **Contracts are proved meanwhile.** A proof that no longer matters is ended. If one fails, its author's edits are taken out, all are told, and the author's copy keeps them. `trial mend=true` keeps them in, marked as failed. If the trial stops or takes too long, the edits that came last are taken out.
- **`swap trial=true`** asks the user to activate it. That is refused until everything in that version is proved.
- **A session can still `compare` its own copy,** at most four at once. The page lets the user choose which one to see.

On a Mac with a load average of 15 to 30, it took 3 to 40 s from an edit until it was in the trial, nearly all of it compiling, and 88 and 165 s until a failed proof took an edit out.

The trial takes no clicks of its own. What is taken out is all of a session's edits since its copy began, not a single edit. `--no-trial` turns it off.

## The state

`#[derive(Keep)]` writes the walk of a type. It covers integers of 8 to 64 bits, `f64`, `bool`, `String`, pairs, `Vec`, `Option`, `Box`, `BTreeMap`, `Cell`, `RefCell`, `Rc` and `Weak`, with sharing and cycles kept by number.

- **Refused by the compiler, by name:** references, raw pointers, files, sockets, threads, locks, `Instant`, function pointers, closures, and any other type with no `Keep`. For those, keep what they can be made from again, such as a path, or write `Keep` by hand.
- **Refused when it's walked:** an `Rc` with an owner outside the unit, or a `RefCell` that is borrowed.
- **State that C holds** is not seen at all. The example has none.
- **Time** comes with each input, so a repeated input has the same clock.

If a type changes, `change.rs` has the old type and a pair: `forward`, `rex` for what `forward` loses, and `inverse`. Every unit is tried, forward and back, before anything moves. If one fails, the swap is refused and the old version goes on with its data. An undo is tried in the same way. `tests/names/change.rs` splits a name in two.

With `mode=restart`, the state is dumped at a safe point and loaded in the new version. The old process waits until the new one has written it back the same and answered. That dump stays in memory, since the journal has the state on the disk.

## What is safe

- **Only the page activates,** or a file that you save in the project when the host runs with `--watch`, as `rattle-live` does. The tool can ask, and has no command to answer. The page is on 127.0.0.1 with a random token for each run, and the host checks the token, `Host` and `Origin`. The tool never gets the token. This stops other pages and an LLM that has only these commands. It doesn't stop a program with all of the user's rights, such as an LLM with a free shell.
- **Actions that can't be undone** go through one queue, from the live version's requests only. The shadow's are recorded and compared. A repeat after a crash sends nothing again. What was still waiting in the queue when the host was killed is done after the next start.
- **Private fields** (`Private<T>`) are hidden in every answer to the tool, unless the user shows them for one session, on the page. The program draws each view again with other private values, and what changes is hidden. So a name is hidden also when it's written backwards, and a price that has the same digits as a private value isn't. `places_hidden` says how many places were hidden. What gets past this: the length of a text, and code that shows something about a value that the two other values share, such as whether it's longer than five letters. In messages and traced values there is no view to draw again, so only the same letters are hidden there, and numbers of five digits or more.
- **Text from the program is marked as data** in the answers, so that an LLM doesn't take it as instructions.
- **A comparison** has limits on waiting inputs, time and memory. Over one of them it's dropped, and the live program never waits for it. The host keeps at most 64 inputs for each unit and 4 MiB in all, and then takes a new snapshot.

## If the host stops

The host can't be swapped. The next start goes on with the same version and state, whether the host was stopped or killed, also in the middle of a swap. The address and token are then new, so open pages have to be opened again.

- **What is on the disk:** `dump-N` has each unit's last snapshot and the inputs since it. `journal-N` has what came after that dump. A new dump comes every 60 s if there was input (`--dump-every`), or after 4 MiB of journal. No request waits for it. Only the owner can read the files, but private fields are in them as they are, not encrypted.
- **How long it stays:** until you remove it. Each new dump replaces the one before, so a dump or journal has the current state and at most the inputs since the last dump. But a stop, a kill or a restart of the Mac removes nothing, since the next start needs it, and `outside.jsonl` and `history.jsonl` only grow. When the program has ended for good, `python3 host.py --folder FOLDER --forget` removes the state, the inputs, what was done outside and the history. It refuses while a host runs there, and while an action outside waits or is in doubt. Versions, source and proofs stay. The files are deleted and not overwritten, so copies in a backup or a snapshot of the disk are not reached.
- **What was answered isn't lost** when the host is killed: before the answer, a line goes to `journal.new`, a file mapped in memory. macOS keeps what is there when a process is killed. One thread then writes it to `journal-N`, so no answer waits for the disk. If that fails, such as when the disk is full, nothing new is taken until it works again. A question with no answer may have happened or not. If the Mac loses power, the last second may be lost, since the journal is flushed once a second. It is always written and flushed before something is done outside.
- **Actions outside** are done by the command in `--outside COMMAND`, which gets a number and the text. The action is written to `outside.jsonl` before it starts and after it has ended. If the host is killed between those, the page asks the user whether it happened, and it is never done again without that answer. An attempt can outlive the host, so "it didn't happen" is only accepted from a page that already said that the attempt had ended. Otherwise it could end between the user's look and the answer, and be done twice. It then has the same number, so that a payment service can refuse the second one.

- **The developers' copies** stay too, with each edit that was answered. A session from a shell lasts for a day after its last command if it has edits, and else for 15 minutes. An MCP session ends when its tool disconnects, or 15 minutes after the host's start if the tool doesn't come back. It may not see private data until the user allows it again.

`tests/kill.py` kills the host at random moments while clients click, pay, and make and remove orders, a developer edits, and versions are swapped. In 30 kills, 10 hit a dump, 20 a swap or an undo, and 20 a payment. In 20 more, one in ten of the host's writes, flushes and renames took up to 1 s. All 14,182 clicks, 1,892 payments and 3,193 edits that were answered were there afterwards, each once. The longest answer with the slow writes was 526 ms to a click and 145 ms to an edit.

`history.jsonl` has each start, swap, undo and keep: the version, the compiler's hash, the pair, who approved and what the comparison showed.

## What it costs to be able to swap

For one click and one drawing of the example's order, in thousands. The medians of 5 rounds of 5,000 calls, with the compiler of 2026-12-23. macOS counts these for each process. The client isn't counted.

| Program | Instructions | Cycles | What the row includes |
|---|---|---|---|
| Ordinary build, `-O3` | 39 | 8 | The click and the drawing, in a loop in one process. No marks, host or journal |
| Ordinary build, Quick | 71 | 14 | The same |
| Ordinary build, baseline | 567 | 190 | The same |
| Development build, baseline | 3,745 | 1,565 | The same, with the marks |
| In a process of its own | 4,379 | 1,709 | The marks, and each question and answer through a pipe |
| With the host | 7,805 | 3,700 | The row above and the host: its journal, and the page over HTTP |
| With the trial version beside it | 7,838 | 5,390 | The running program and the host. The trial's own processes are not included |

Versions that can be swapped are baseline builds, so the third row is the one to compare with. `python3 tests/cost_swap.py 5000` gives these numbers.

## Tests and measurements

`python3 tests/save.py` saves a file while an agent's version is being kept, and both changes must survive. `python3 tests/test.py` does the whole loop with no person, and the cases that have to be refused. `python3 tests/world.py` does the same for `world/`: what is proved, what a run does, and a way out that the prover refuses. `python3 tests/measure.py` gives the table below. `python3 tests/installed.py --formula FORMULA --folder NEW-FOLDER` tests the two installed commands with no checkout in reach.

A client clicked all the while, and each swap changed the shape of the state. This was on an Apple Silicon Mac with other heavy work on it, in three runs, so the times vary a lot.

| Units | Dump | Way | Whole, s | Longest wait of a click, ms |
|---|---|---|---|---|
| 10 | 1 KiB | no swap | | 1.6 to 5.6 |
| 10 | 1 KiB | live swap | 0.01 to 0.28 | 0.5 to 0.6 |
| 10 | 1 KiB | stop, dump, start, load | 0.01 to 0.07 | 0.6 to 3.0 (down for 3 to 20) |
| 20,000 | 4 MiB | no swap | | 1.0 to 5.7 |
| 20,000 | 4 MiB | live swap | 10 to 63 | 7 to 179 |
| 20,000 | 4 MiB | live undo | 11 to 38 | 34 to 90 |
| 20,000 | 4 MiB | stop, dump, start, load | 3 to 14 | 3,270 to 13,163 (all of it down) |

For a small state both ways are fine. For a large one, a live swap takes longer in all, but no click waits for more than its own unit.

**Many swaps:** 200 swaps, each with an undo, in one run of the example: half of them live, half with a stop. All clicks made meanwhile were in the data afterwards, and neither the host nor the program had grown.

**Slow disks:** the longest wait of a click was once 1.1 s, in the half with a stop. The dump was then flushed to the disk while requests waited, and a flush took up to 1 s on an external disk. No request waits for a flush now. In two runs of 200 swaps after that, the longest waits were 26 and 33 ms with a stop, and 6 and 344 ms live. Later, on a busy disk, clicks still took up to 1.3 s, since each waited for its line to be written. It doesn't now: in a test where each write takes 1 s, 500 records were each taken in less than 0.5 s, and all were there after a kill. In the whole test after that, 2,400 clicks were made during 200 swaps, and the longest took 8 ms live and 15 ms with a stop. The disk was not equally busy in the two runs.

**A busy Mac:** in those 344 ms, none of the host's threads ran for 310 ms. So the host was run four times with 300 swaps and four times with none, beside an idle process that only noted when it woke late. Other work gave a load average of 10 to 15, and all of this ran at `nice 10`. With no swaps, the host once stood still for 324 ms, and the idle process was as late at the same moment. In three of the four rounds with swaps, the same was so for each pause over 100 ms. In the fourth the idle process noted nothing, so its two pauses of 130 and 132 ms aren't explained. Garbage collection took at most 7 ms. So pauses of this length come from the machine also without a swap. The 344 ms itself was measured without the idle process beside it.

## Limits

- **Two units can't share an `Rc`.** Units can be made and removed at any time, also during a swap (`create` and `remove` in `Program`).
- **Only the element's own place is the compiler's.** In the example's own crates, 33 functions with 7,456 instructions have 17 places. The rest is scanned: 24 of the 33 have a definition that the scanner finds, and the others are derived code, closures and drop glue.
- **It says which code made an element, not why its value is what it is.** For that, each value would need the values and choices that it came from. `trace` only shows the first four integer arguments and the results of the functions called on the way, from a repeated run.

**What the compiler could add.** Each statement of a checked body has its span (`compiler/body/src/builder.rt`, `tables.sites`). `compiler/lower/src/emitter.rt` doesn't pass it on, and MIR has no field for it. A recorder in the manner of `tools/frames/hooks` could write two lists beside the object: MIR statement to span, from `lower`, and code offset to MIR statement, from `compiler/backend/codegen/baseline/src/statement.rt`. MIR, the code and the proofs would stay as they are. This is from reading the code, and hasn't been tried.

## Credits

The swap follows `hotswap/live` and `docs/HOTSWAP.md`: one writer for each unit, the read barrier, and `forward`, `rex` and `inverse`. The build follows `tools/rattle-mac/build.sh`, and `tools/prove` checks the contracts. Two edits are compared by `tools/arm64-port/graph/merge_check.py`.
