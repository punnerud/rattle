#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Links a program without C that refers to more than 33 of macOS's calls, and runs it: our writer of executables gives
# each a stub, and the call of a stub far down the table reaches the right function.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 2 ] || { echo "usage: $0 RATTLE WORK" >&2; exit 2; }
rattle=$1
mkdir -p "$2"
work=$(mktemp -d "$2/stubs.XXXXXXXX")
libs=core,os,access,heap,global,alloc,std

"$rattle" object --baseline --target aarch64-macos --library-crates $libs --crate-name std \
  --output "$work/many_rows.rto" "$here/stubs/many_rows.rt"
"$rattle" link --unproved --target aarch64-macos --library-crates $libs --crate-name std --executable \
  --output "$work/many_rows" "$work/many_rows.rto"
codesign -v "$work/many_rows"
imports=$(xcrun dyld_info -imports "$work/many_rows" | grep -c 'from libSystem')
[ "$imports" -ge 33 ] || { echo "FAIL: $imports imports" >&2; exit 1; }
# `exec` keeps the shell's id.
status=0
bash -c 'echo $(($$ % 256)) > "$1"; exec "$2"' _ "$work/expected" "$work/many_rows" || status=$?
[ "$status" = "$(cat "$work/expected")" ] || { echo "FAIL: exited with $status, expected $(cat "$work/expected")" >&2; exit 1; }
echo "ok: $imports imports"

# More thread locals than our writer takes: without a proof `ld` writes the program, and nobody loses it.
"$rattle" object --baseline --target aarch64-macos --library-crates $libs --crate-name large_locals \
  --output "$work/large_locals.rto" "$here/stubs/large_locals.rt"
"$rattle" link --unproved --target aarch64-macos --library-crates $libs --crate-name large_locals --executable \
  --output "$work/large_locals" "$work/large_locals.rto"
status=0
"$work/large_locals" || status=$?
[ "$status" = 7 ] || { echo "FAIL: large_locals exited with $status, expected 7" >&2; exit 1; }
echo "ok: large thread locals go through ld"

# Programs with pointers in statics, which the start has to fill in, from our writer. build.sh compiles the objects and
# links them with `cc`, so they are linked once more, by `rattle link`, and only that file counts.
# STD_LIBRARY, if set, is the library to take `std` from. It has to be one whose `std` calls no C of ours, which our
# writer's files can't have.
run_std() {  # NAME EXPECTED, with the source in $work/NAME.rt
    echo "$1 $1.rt std" > "$work/$1.crates"
    RATTLE_BIN=$rattle "$here/../../tools/rattle-mac/build.sh" "$work/$1.crates" -o "$work/$1.cc" --work "$work/$1.build" \
        ${STD_LIBRARY:+--library "$STD_LIBRARY"} > "$work/$1.log" 2>&1
    "$rattle" link --unproved --target aarch64-macos --library-crates $libs --crate-name "$1" --executable \
        --output "$work/$1" $(cat "$work/$1.build/link.objects")
    codesign -v "$work/$1"
    [ "$("$work/$1")" = "$2" ] || { echo "FAIL: $1" >&2; exit 1; }
    # Our writer's file has no symbol: one through `ld`, which the link falls back to, has.
    ! nm "$work/$1" 2>/dev/null | grep -q . || { echo "FAIL: $1 was written through ld" >&2; exit 1; }
    echo "ok: $1"
}
printf 'fn main() {\n    let name = 7u32;\n    println!("hello {name} from println");\n}\n' > "$work/pr.rt"
run_std pr "hello 7 from println"
cat > "$work/spawn.rt" <<'END'
fn main() {
    let thread = std::thread::spawn(|| 6u32 * 7);
    let answer = thread.join().unwrap();
    println!("the thread says {answer}");
}
END
run_std spawn "the thread says 42"
cat > "$work/traits.rt" <<'END'
trait Sound {
    fn count(&self) -> u32;
}

struct Dog;
struct Cat;

impl Sound for Dog {
    fn count(&self) -> u32 {
        3
    }
}

impl Sound for Cat {
    fn count(&self) -> u32 {
        4
    }
}

static ANIMALS: [&(dyn Sound + Sync); 2] = [&Dog, &Cat];

fn main() {
    let mut total = 0u32;
    for animal in ANIMALS.iter() {
        total = total * 10 + animal.count();
    }
    println!("sounds {total}");
}
END
run_std traits "sounds 34"
