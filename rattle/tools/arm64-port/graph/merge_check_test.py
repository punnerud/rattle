#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""merge_check_test.py [NAME...]: pairs of small branches that merge_check.py has to find, each with a near twin
that it must not. With $RATTLE, the compiler also says of each pair whether the merged tree is accepted while each
side alone is. A pair that only the merged tree fails has to be found: that is how a missed one would show.

It works in a repository of its own, in a temporary folder or $MERGE_CHECK_WORK."""

import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import merge_check as mc  # noqa: E402
import regions  # noqa: E402

LOW, MORE, HIGH, SPEC, PROOF = ("rattle/low/src/lib.rt", "rattle/low/src/more.rt", "rattle/high/src/lib.rt",
                                "rattle/low/specs/Lib.antt", "rattle/low/proofs/Lib.antt")
BASE = {
    "rattle/low/BUILD.bazel": 'rattle_library(\n    name = "low",\n)\n',
    "rattle/high/BUILD.bazel": 'rattle_library(\n    name = "high",\n    deps = ["//low"],\n)\n',
    "rattle/apart/BUILD.bazel": 'rattle_library(\n    name = "apart",\n)\n',
    "rattle/top/BUILD.bazel": 'rattle_library(\n    name = "top",\n    deps = ["//low", "//apart"],\n)\n',
    "rattle/top/src/lib.rt": "pub fn top(a: u32) -> u32 {\n    apart::apart(low::last(a))\n}\n",
    "rattle/apart/src/lib.rt": "pub fn apart(a: u32) -> u32 { a }\n",
    "rattle/apart/proofs/Lib.antt": "from Small use half\nfrom Small use sealed\n\npub lemma : Nat → Nat\nlemma n = n\n",
    "proofs/Small.antt": "pub mod Inner\n\nabbrev pub half : Nat → Nat\nhalf n = n\n\npub sealed : Nat → Nat\nsealed n = n\n\nabbrev pub whole : Nat → Nat\nwhole n = n\n",
    "proofs/Small/Inner.antt": "from Small use sealed\n\npub inner : Nat → Nat\ninner n = n\n",
    "proofs/Passing.antt": "pub from Small use half\n\npub other-half : Nat → Nat\nother-half n = n\n",
    "rattle/apart/proofs/Far.antt": "from Passing use half\n\npub far : Nat → Nat\nfar n = n\n",
    "rattle/apart/proofs/Own.antt": "from Elsewhere use half\n\npub own : Nat → Nat\nown n = n\n",
    "notes.txt": "one\ntwo\nthree\nfour\nfive\n",
    LOW: """// The crate below.
#[macro_use]
mod macros;
pub mod more;

#[derive(Clone, Copy)]
pub struct Point {
    pub x: u32,
    pub y: u32,
}

pub enum Side {
    Left,
    Right,
}

pub const LIMIT: usize = 4;

pub trait Named {
    fn id(&self) -> u32;
}

impl Named for Point {
    fn id(&self) -> u32 {
        self.x
    }
}

pub trait Marked {
    fn mark(&self) -> u32;
}

pub struct Early;

impl Early {
    pub fn make() -> Point {
        Point { x: 1, y: 1 }
    }
}

pub struct Later;

impl Later {
    pub fn make() -> Point {
        Point { x: 2, y: 2 }
    }
}

pub fn area(p: &Point) -> u32 {
    p.x.wrapping_mul(p.y)
}

pub fn origin() -> Point {
    Point { x: 0, y: 0 }
}

pub fn bounded(a: u32) -> u32
    requires { a < 100 }
{
    a
}

#[inline]
pub fn quick(a: u32) -> u32 {
    a
}

pub const fn size() -> usize {
    3
}

pub fn other(a: u32) -> u32 {
    a
}

pub fn last(a: u32) -> u32 {
    a
}
""",
    "rattle/low/src/macros.rt": "macro_rules! twice {\n    ($e:expr) => { $e ^ $e };\n}\n",
    MORE: """use crate::Point;

pub fn sum(p: &Point) -> u32 {
    p.x.wrapping_add(p.y)
}

pub fn plain(a: u32) -> u32 {
    a
}

pub fn joined(a: u32) -> u32 {
    crate::other(crate::last(a))
}
""",
    HIGH: """use low::{area, origin};

pub fn start() -> u32 {
    area(&origin())
}

pub fn free(a: u32) -> u32 {
    a
}

pub mod inner {
    use low::more::*;

    pub fn uses(a: u32) -> u32 {
        plain(a)
    }
}
""",
    SPEC: "abbrev pub small : Nat → Type\nsmall n = n < 100\n\nabbrev pub large : Nat → Type\nlarge n = 100 ≤ n\n",
    PROOF: "from Rattle.low.specs use small\n\npub area-given : small 1\narea-given = trivial\n\npub other-given : small 2\nother-given = trivial\n",
}
FREE = ("pub fn free(a: u32) -> u32 {\n    a\n}", HIGH)


def edit(path, *pairs):
    def go(files):
        text = files[path]
        for old, new in pairs:
            assert text.count(old) == 1, (path, old, text.count(old))
            text = text.replace(old, new)
        files[path] = text
    return go


def put(path, text):
    return lambda files: files.__setitem__(path, text)


def move(old, new):
    return lambda files: files.__setitem__(new, files.pop(old))


def both(*edits):
    return lambda files: [e(files) for e in edits]


def add(path, text):
    return lambda files: files.__setitem__(path, files[path] + "\n" + text + "\n")


def free(body):
    """A new body for high's free(), which rests on nothing otherwise."""
    return edit(HIGH, (FREE[0], "pub fn free(a: u32) -> u32 {\n    %s\n}" % body))


CONTRACT = edit(LOW, ("requires { a < 100 }", "requires { a < 50 }"))
FIELD = edit(LOW, ("    pub y: u32,\n}", "    pub y: u32,\n    pub z: u32,\n}"), ("Point { x: 0, y: 0 }", "Point { x: 0, y: 0, z: 0 }"))
# name: (A, B, what it has to say, whether git merges it without a word: None if it doesn't matter)
WIDER = both(edit(LOW, ("pub fn other(a: u32) -> u32", "pub fn other(a: u32, _b: u32) -> u32")), edit(MORE, ("crate::other(crate::last(a))", "crate::other(crate::last(a), 0)")))
FOUND, CLEAN = {"COLLISION"}, {"MERGES"}
NAMED, MAYBE = {"CHECK AGAIN"}, {"CHECK AGAIN", "UNKNOWN, CHECK THE WHOLE CRATE"}
CASES = {
    "contract": (CONTRACT, free("low::bounded(a & 63)"), NAMED, True),
    "contract after signature": (
        edit(LOW, ("pub fn last(a: u32) -> u32 {", "pub fn last(b: u32) -> u32\n    ensures { result ≡ b }\n{"), ("ensures { result ≡ b }\n{\n    a", "ensures { result ≡ b }\n{\n    b")),
        edit("rattle/top/src/lib.rt", ("low::last(a))", "low::last(a) ^ 1)")), NAMED, True),
    "contract, twin": (CONTRACT, free("low::other(a & 63)"), CLEAN, True),
    "contract, called through a macro": (both(CONTRACT, put("rattle/low/src/x.txt", "")),
                                         both(edit("rattle/low/src/macros.rt", ("$e ^ $e };\n}", "$e ^ $e };\n}\nmacro_rules! checked {\n    ($e:expr) => { $crate::bounded($e) };\n}")),
                                              add(MORE, "pub fn far(a: u32) -> u32 {\n    checked!(a & 7)\n}")), MAYBE, True),
    "same function": (edit(LOW, ("p.x.wrapping_mul(p.y)", "p.x.wrapping_mul(p.y) ^ 1")), edit(LOW, ("p.x.wrapping_mul(p.y)", "p.x.wrapping_mul(p.y) ^ 2")), FOUND, False),
    "same function, twin: another function": (edit(LOW, ("p.x.wrapping_mul(p.y)", "p.x.wrapping_mul(p.y) ^ 1")), edit(LOW, ("pub fn other(a: u32) -> u32 {\n    a", "pub fn other(a: u32) -> u32 {\n    a ^ 2")), CLEAN, True),
    "same tokens": (edit(LOW, ("    p.x.wrapping_mul(p.y)", "    // by columns\n    p.y.wrapping_mul(p.x)")), edit(LOW, ("    p.x.wrapping_mul(p.y)", "    p.y\n        .wrapping_mul(p.x)")), CLEAN, False),
    "same MIR": (edit(LOW, ("p.x.wrapping_mul(p.y)", "let wide = p.x;\n    wide.wrapping_mul(p.y) ^ 1")), edit(LOW, ("p.x.wrapping_mul(p.y)", "let first = (p.x);\n    first.wrapping_mul(p.y) ^ 1")), {"MIR"}, False),
    "same MIR, twin: another number": (edit(LOW, ("p.x.wrapping_mul(p.y)", "let wide = p.x;\n    wide.wrapping_mul(p.y) ^ 1")), edit(LOW, ("p.x.wrapping_mul(p.y)", "let first = (p.x);\n    first.wrapping_mul(p.y) ^ 3")), FOUND, False),
    "same MIR, with an item added before it": (both(edit(LOW, ("p.x.wrapping_mul(p.y)", "let wide = p.x;\n    wide.wrapping_mul(p.y) ^ 1")), edit(LOW, ("pub enum Side", "fn before() -> u32 {\n    9\n}\n\npub enum Side"))),
                                              edit(LOW, ("p.x.wrapping_mul(p.y)", "let first = (p.x);\n    first.wrapping_mul(p.y) ^ 1")), {"MIR"}, False),
    "equal bytes that name another nested item": (edit(LOW, ("p.x.wrapping_mul(p.y)", "fn part() -> u32 {\n        1\n    }\n    p.x ^ part()")), edit(LOW, ("p.x.wrapping_mul(p.y)", "fn part() -> u32 {\n        2\n    }\n    p.x ^ part()")), FOUND, False),
    "same MIR but for a clause in a closure": (edit(LOW, ("p.x.wrapping_mul(p.y)", "let f = |v: u32| -> u32\n        ensures { result ≡ v }\n    { v };\n    f(p.x)")),
                                              edit(LOW, ("p.x.wrapping_mul(p.y)", "let f = |v: u32| -> u32\n        ensures { result ≤ v }\n    { v };\n    f(p.x)")), FOUND, False),
    "same MIR but for cfg": (edit(LOW, ("p.x.wrapping_mul(p.y)", "if cfg!(target_os = \"linux\") { 1 } else { p.x }")), edit(LOW, ("p.x.wrapping_mul(p.y)", "if cfg!(target_os = \"linux\") { 2 } else { p.x }")), FOUND, False),
    "same name, other item": (both(add(MORE, "pub fn pick() -> u32 {\n    1\n}"), edit(LOW, ("p.x.wrapping_mul(p.y)", "use more::pick;\n    pick()"))),
                              both(put("rattle/low/src/third.rt", "pub fn pick() -> u32 {\n    1\n}\n"), edit(LOW, ("pub mod more;", "pub mod more;\npub mod third;"), ("p.x.wrapping_mul(p.y)", "use third::pick;\n    pick()"))), FOUND, False),
    "signature": (WIDER, free("low::other(a)"), MAYBE, True),
    "signature, twin": (WIDER, free("low::last(a)"), CLEAN, True),
    "body only": (edit(LOW, ("pub fn other(a: u32) -> u32 {\n    a", "pub fn other(a: u32) -> u32 {\n    a ^ 1")), free("low::other(a)"), CLEAN, True),
    "inline body": (edit(LOW, ("pub fn quick(a: u32) -> u32 {\n    a", "pub fn quick(a: u32) -> u32 {\n    a ^ 1")), free("low::quick(a)"), NAMED, True),
    "inline body, twin": (edit(LOW, ("pub fn quick(a: u32) -> u32 {\n    a", "pub fn quick(a: u32) -> u32 {\n    a ^ 1")), free("low::last(a)"), CLEAN, True),
    "type": (both(edit(LOW, ("    pub y: u32,\n}", "    pub y: u64,\n}"), ("p.x.wrapping_mul(p.y)", "p.x")), edit(MORE, ("p.x.wrapping_add(p.y)", "p.x"))), free("let p = low::Point { x: a, y: a };\n    p.x"), NAMED, True),
    "type, by a field": (both(edit(LOW, ("    pub y: u32,\n}", "    pub y: u64,\n}"), ("p.x.wrapping_mul(p.y)", "p.x")), edit(MORE, ("p.x.wrapping_add(p.y)", "p.x"))), free("low::origin().y ^ a"), MAYBE, True),
    "type, twin": (FIELD, free("low::quick(a)"), CLEAN, True),
    "type not named: Copy": (edit(LOW, ("#[derive(Clone, Copy)]", "#[derive(Drop)]")), free("let p = low::origin();\n    let q = p;\n    let r = p;\n    q.x ^ r.x ^ a"), MAYBE, True),
    "type not named, from a second method of one name": (edit(LOW, ("#[derive(Clone, Copy)]", "#[derive(Drop)]")), free("let p = low::Later::make();\n    let q = p;\n    let r = p;\n    q.x ^ r.x ^ a"), MAYBE, True),
    "type not named, twin": (edit(LOW, ("#[derive(Clone, Copy)]", "#[derive(Drop)]")), free("let p = low::more::plain(a);\n    p ^ 1"), CLEAN, True),
    "enum variant": (edit(LOW, ("    Right,\n", "    Right,\n    Middle,\n")), free("let s = if a > 1 { low::Side::Left } else { low::Side::Right };\n    match s { low::Side::Left => 1, low::Side::Right => 2 }"), NAMED, True),
    "constant": (edit(LOW, ("LIMIT: usize = 4", "LIMIT: usize = 5")), free("let t: [u32; 4] = [a; low::LIMIT];\n    t[0]"), NAMED, True),
    "constant, twin": (edit(LOW, ("LIMIT: usize = 4", "LIMIT: usize = 5")), free("let t: [u32; 4] = [a; 4];\n    t[0]"), CLEAN, True),
    "constant through another": (edit(LOW, ("LIMIT: usize = 4", "LIMIT: usize = 5")), both(add(LOW, "pub const DOUBLE: usize = LIMIT * 2;"), free("let t: [u32; 8] = [a; low::DOUBLE];\n    t[0]")), MAYBE, True),
    "body of a const fn": (edit(LOW, ("usize {\n    3", "usize {\n    2")), free("let t: [u32; 3] = [a; low::size()];\n    t[0]"), NAMED, True),
    "body of a const fn, twin": (edit(LOW, ("usize {\n    3", "usize {\n    2")), free("let t: [u32; 3] = [a; 3];\n    t[0]"), CLEAN, True),
    "deleted item": (both(edit(LOW, ("pub fn quick(a: u32) -> u32 {\n    a\n}\n\n", ""), ("#[inline]\n", ""))), free("low::quick(a)"), NAMED, True),
    "deleted item, twin": (both(edit(LOW, ("pub fn quick(a: u32) -> u32 {\n    a\n}\n\n", ""), ("#[inline]\n", ""))), free("low::last(a)"), CLEAN, True),
    "deleted and changed": (edit(LOW, ("#[inline]\npub fn quick(a: u32) -> u32 {\n    a\n}\n\n", "")), edit(LOW, ("quick(a: u32) -> u32 {\n    a", "quick(a: u32) -> u32 {\n    a ^ 7")), FOUND, False),
    "macro": (edit("rattle/low/src/macros.rt", ("($e:expr) => { $e ^ $e };", "($e:expr, $f:expr) => { $e ^ $f };")), edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    twice!(a)")), NAMED, True),
    "macro, twin": (edit("rattle/low/src/macros.rt", ("($e:expr) => { $e ^ $e };", "($e:expr, $f:expr) => { $e ^ $f };")), edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    a ^ 1")), CLEAN, True),
    "macro that writes items": (edit("rattle/low/src/macros.rt", ("$e ^ $e };\n}", "$e ^ $e };\n}\nmacro_rules! make {\n    () => { pub fn made(a: u32) -> u32 { a } };\n}")),
                                both(edit("rattle/low/src/macros.rt", ("macro_rules! twice", "macro_rules! make {\n    () => { pub fn made() -> u32 { 1 } };\n}\nmacro_rules! twice")), add(MORE, "make!{}")), FOUND, True),
    "shadowed by a glob": (add(MORE, "pub fn fresh(a: u32) -> u32 {\n    a\n}"), both(put("rattle/high/src/own.rt", "pub fn fresh(a: u32) -> u32 {\n    a\n}\n"),
                           edit(HIGH, ("pub mod inner {\n    use low::more::*;", "pub mod own;\npub mod inner {\n    use low::more::*;\n    use crate::own::*;"), ("plain(a)", "fresh(a)"))), MAYBE, True),
    "shadowed, twin": (add(MORE, "pub fn fresh(a: u32) -> u32 {\n    a\n}"), free("fn fresh(b: u32) -> u32 { b }\n    fresh(a)"), CLEAN, True),
    "glob import": (edit(MORE, ("use crate::Point;", "use crate::*;")), edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    crate::last(a)")), MAYBE, True),
    "glob import, twin": (edit(MORE, ("use crate::Point;", "use crate::*;")), free("low::last(a)"), CLEAN, True),
    "import": (edit(MORE, ("use crate::Point;", "use crate::Point as Spot;"), ("p: &Point", "p: &Spot")), add(MORE, "pub fn first(p: &Point) -> u32 {\n    p.x\n}"), NAMED, True),
    "two impls of a trait": (add(MORE, "impl crate::Named for crate::Side {\n    fn id(&self) -> u32 {\n        1\n    }\n}"), add(LOW, "impl Named for Side {\n    fn id(&self) -> u32 {\n        2\n    }\n}"), NAMED, True),
    "two impls, twin: other types": (add(MORE, "pub struct One;\nimpl crate::Named for One {\n    fn id(&self) -> u32 {\n        1\n    }\n}"), add(LOW, "pub struct Two;\nimpl Named for Two {\n    fn id(&self) -> u32 {\n        2\n    }\n}"), CLEAN, True),
    "impl for many types": (add(LOW, "impl<T: Copy> Marked for T {\n    fn mark(&self) -> u32 {\n        1\n    }\n}"), add(MORE, "#[derive(Clone, Copy)]\npub struct One;\nimpl crate::Marked for One {\n    fn mark(&self) -> u32 {\n        1\n    }\n}"), MAYBE, True),
    "trait method": (edit(LOW, ("    fn id(&self) -> u32;\n", "    fn id(&self) -> u32;\n    fn more(&self) -> u32;\n"), ("        self.x\n    }\n", "        self.x\n    }\n\n    fn more(&self) -> u32 {\n        1\n    }\n")),
                     add(HIGH, "pub struct Own;\nimpl low::Named for Own {\n    fn id(&self) -> u32 {\n        1\n    }\n}"), NAMED, True),
    "two methods of one name": (add(LOW, "impl Side {\n    pub fn turn(&self) -> u32 {\n        1\n    }\n}"), add(MORE, "impl crate::Side {\n    pub fn turn(&self) -> u32 {\n        2\n    }\n}"), MAYBE, True),
    "two methods of one name, twin": (add(LOW, "impl Side {\n    pub fn turn(&self) -> u32 {\n        1\n    }\n}"), add(MORE, "impl crate::Side {\n    pub fn back(&self) -> u32 {\n        2\n    }\n}"), MAYBE | CLEAN, True),
    "one name added twice": (add(LOW, "pub fn helper() -> u32 {\n    1\n}"), edit(LOW, ("pub enum Side", "pub fn helper() -> u32 {\n    2\n}\n\npub enum Side")), FOUND, True),
    "the same added twice": (add(LOW, "pub fn helper() -> u32 {\n    1\n}"), edit(LOW, ("pub enum Side", "pub fn helper() -> u32 {\n    1\n}\n\npub enum Side")), CLEAN, True),
    "side by side": (edit(LOW, ("pub fn last(a", "pub fn one() -> u32 {\n    1\n}\n\npub fn last(a")), edit(LOW, ("pub fn last(a", "pub fn two() -> u32 {\n    2\n}\n\npub fn last(a")), CLEAN, False),
    "neither changed it": (edit(LOW, ("pub fn other(a: u32) -> u32 {\n    a", "pub fn other<T: Copy>(_a: T) -> u32 {\n    1")),
                           edit(LOW, ("pub fn last(a: u32) -> u32 {", "pub fn last(a: u32) -> u32\n    ensures { result ≡ a }\n{")), NAMED, True),
    "neither changed it, and it breaks": (edit(LOW, ("pub fn other(a: u32) -> u32 {\n    a", "pub fn other<T: Copy>(_a: T) -> u32 {\n    1")),
                                          edit(LOW, ("pub fn last(a: u32) -> u32 {\n    a", "pub fn last<T: From<u32>>(a: u32) -> T {\n    T::from(a)")), NAMED, True),
    "neither changed it, and one side can't be named": (add(LOW, "pub use more::*;"), edit("rattle/apart/src/lib.rt", ("apart(a: u32) -> u32 {", "apart(a: u32) -> u32\n    ensures { result ≡ a }\n{")), MAYBE, True),
    "neither changed it, twin: one side is a body": (add(LOW, "pub use more::*;"), edit("rattle/apart/src/lib.rt", ("{ a }", "{ a ^ 1 }")), CLEAN, True),
    "neither changed it: contract after signature": (
        edit(LOW, ("pub fn last(a: u32) -> u32 {", "pub fn last(b: u32) -> u32\n    ensures { result ≡ b }\n{"), ("ensures { result ≡ b }\n{\n    a", "ensures { result ≡ b }\n{\n    b")),
        edit("rattle/apart/src/lib.rt", ("apart(a: u32) -> u32 { a }", "apart(b: u32) -> u32 { b }")), NAMED, True),
    "neither changed it, twin": (edit(LOW, ("pub fn quick(a: u32) -> u32 {", "pub fn quick<T: Copy>(_t: T, a: u32) -> u32 {")), edit(LOW, ("pub fn last(a: u32) -> u32 {", "pub fn last(a: u32) -> u32\n    ensures { result ≡ a }\n{")), CLEAN, True),
    "renamed file": (both(move(MORE, "rattle/low/src/extra.rt"), edit(LOW, ("pub mod more;", "pub mod extra;")), edit(HIGH, ("low::more::*", "low::extra::*"))), free("low::more::plain(a)"), NAMED, True),
    "renamed file, twin: changed inside": (both(move(MORE, "rattle/low/src/extra.rt"), edit(LOW, ("pub mod more;", "pub mod extra;")), edit(HIGH, ("low::more::*", "low::extra::*"))), edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    a ^ 1")), CLEAN, True),
    "moved function": (both(edit(MORE, ("pub fn plain(a: u32) -> u32 {\n    a\n}\n\n", "")), add(LOW, "pub fn plain(a: u32) -> u32 {\n    a\n}"), edit(HIGH, ("        plain(a)", "        low::plain(a)"))), edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    a ^ 1")), FOUND, False),
    "build file": (edit("rattle/high/BUILD.bazel", ('["//low"]', '["//low", "//apart"]')), free("a ^ 1"), MAYBE, True),
    "build file, twin": (edit("rattle/high/BUILD.bazel", ('["//low"]', '["//low", "//apart"]')), edit(LOW, ("pub fn last(a: u32) -> u32 {\n    a", "pub fn last(a: u32) -> u32 {\n    a ^ 1")), CLEAN, True),
    "attribute of a file": (edit(MORE, ("use crate::Point;", "#![total]\nuse crate::Point;")), edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    a ^ 1")), MAYBE, True),
    "spec and clause": (edit(SPEC, ("small n = n < 100", "small n = n < 10")), edit(LOW, ("requires { a < 100 }", "requires { specs.small a }")), MAYBE, True),
    "spec and proof": (edit(SPEC, ("small n = n < 100", "small n = n < 10")), edit(PROOF, ("other-given = trivial", "other-given = by_small small")), NAMED, True),
    "spec and proof, twin": (edit(SPEC, ("small n = n < 100", "small n = n < 10")), edit("rattle/apart/proofs/Lib.antt", ("lemma n = n", "lemma n = n + 0")), CLEAN, True),
    "AnTT library in no crate": (edit("proofs/Small.antt", ("half n = n", "half n = n + n")), edit("rattle/apart/proofs/Lib.antt", ("lemma n = n", "lemma n = half n")), NAMED, True),
    "AnTT library in no crate, twin": (edit("proofs/Small.antt", ("whole n = n", "whole n = n + n")), edit("rattle/apart/proofs/Lib.antt", ("lemma n = n", "lemma n = half n")), CLEAN, True),
    "AnTT library in no crate, twin: a sealed body": (edit("proofs/Small.antt", ("sealed n = n", "sealed n = n + n")), edit("rattle/apart/proofs/Lib.antt", ("lemma n = n", "lemma n = sealed n")), CLEAN, True),
    "a sealed body, from a module inside": (edit("proofs/Small.antt", ("sealed n = n", "sealed n = n + n")), edit("proofs/Small/Inner.antt", ("inner n = n", "inner n = sealed n")), NAMED, True),
    "AnTT name passed on by another module": (edit("proofs/Small.antt", ("half n = n", "half n = n + n")), edit("rattle/apart/proofs/Far.antt", ("far n = n", "far n = half n")), NAMED, True),
    "AnTT name passed on, twin: another module's": (edit("proofs/Small.antt", ("half n = n", "half n = n + n")), edit("rattle/apart/proofs/Own.antt", ("own n = n", "own n = half n")), CLEAN, True),
    "AnTT import list, both add": (edit("proofs/Passing.antt", ("from Small use half\n", "from Small use half, sealed\n")), edit("proofs/Passing.antt", ("from Small use half\n", "from Small use half, whole\n")), CLEAN, False),
    "AnTT import list, one adds and one takes away": (edit("proofs/Passing.antt", ("from Small use half\n", "from Small use half, sealed\n")), edit("proofs/Passing.antt", ("from Small use half\n", "from Small use whole\n")), CLEAN, False),
    "AnTT module deleted": (edit("proofs/Small.antt", ("pub mod Inner\n\n", "")), edit("rattle/apart/proofs/Far.antt", ("from Passing use half\n", "from Passing use half\nfrom Small.Inner use inner\n")), NAMED, True),
    "AnTT module deleted, twin: another of that name": (edit("proofs/Small.antt", ("pub mod Inner\n\n", "")), edit(LOW, ("pub fn last(a: u32) -> u32 {\n    a", "pub fn last(a: u32) -> u32 {\n    struct Inner;\n    a")), CLEAN, True),
    "body and its proof": (edit(LOW, ("p.x.wrapping_mul(p.y)", "p.y.wrapping_mul(p.x)")), edit(PROOF, ("area-given = trivial", "area-given = by_hand")), MAYBE, True),
    "same definition in AnTT": (edit(SPEC, ("small n = n < 100", "small n = n < 10")), edit(SPEC, ("small n = n < 100", "small n = n < 20")), FOUND, False),
    "text file": (put("notes.txt", "ONE\ntwo\nthree\nfour\nfive\n"), put("notes.txt", "One\ntwo\nthree\nfour\nfive\n"), FOUND, False),
    "text file, twin": (put("notes.txt", "ONE\ntwo\nthree\nfour\nfive\n"), put("notes.txt", "one\ntwo\nthree\nfour\nFIVE\n"), CLEAN, True),
}


def git(repo, *args, data=None):
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
    names = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    return subprocess.run(["git", "-C", repo, *names, *args], capture_output=True, text=True, check=True, env=env, input=data).stdout.strip()


def crossed(repo, base, root, wanted):
    """Two branches that merged each other, so that they have two merge bases. One then deletes a function that only
    one of the bases has. It has to stay deleted."""
    name = "two merge bases"
    if wanted and not any(w in name for w in wanted):
        return 0
    x, y, both_ = dict(base), dict(base), dict(base)
    add(LOW, "pub fn fresh() -> u32 {\n    7\n}")(x)
    edit(HIGH, ("area(&origin())", "area(&origin()) ^ 1"))(y)
    add(LOW, "pub fn fresh() -> u32 {\n    7\n}")(both_)
    edit(HIGH, ("area(&origin())", "area(&origin()) ^ 1"))(both_)
    x1, y1 = commit(repo, x, root), commit(repo, y, root)
    a, b = dict(both_), dict(both_)
    edit(MORE, ("plain(a: u32) -> u32 {\n    a", "plain(a: u32) -> u32 {\n    a ^ 1"))(a)
    edit(LOW, ("pub fn fresh() -> u32 {\n    7\n}", ""))(b)
    a1, b1 = commit(repo, a, commit(repo, both_, x1, y1)), commit(repo, b, commit(repo, both_, y1, x1))
    g = mc.Git(repo, os.path.join(os.path.dirname(repo), "out"))
    bad = 0
    for one, two in ((a1, b1), (b1, a1)):
        tree, count = mc.fork_tree(g, one, two)
        r = mc.merge(g, tree, g.tree(one), "A", g.tree(two), "B")
        kept = "fn fresh" in g.text(g.files(r.tree)[LOW][1])
        ok = count == 2 and not kept and r.status() == "MERGES"
        bad += not ok
        print("%s %-42s %s, %d bases, the deleted function is %s" % ("ok  " if ok else "BAD ", name, r.status(), count, "back" if kept else "gone"))
    return bad


def commit(repo, files, *parents):
    for name in os.listdir(repo):
        if name != ".git":
            shutil.rmtree(os.path.join(repo, name)) if os.path.isdir(os.path.join(repo, name)) else os.remove(os.path.join(repo, name))
    for path, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(repo, path)) or repo, exist_ok=True)
        with open(os.path.join(repo, path), "w") as f:
            f.write(text)
    git(repo, "add", "-A")
    return git(repo, "commit-tree", git(repo, "write-tree"), *(x for p in parents for x in ("-p", p)), "-m", "x")


def library(repo):
    """The real core, for the compiler, as {path: text}. It has links, which we follow."""
    out, at = {}, os.path.join(regions.TOP, "rattle/library/core")
    for folder, _, names in os.walk(at, followlinks=True):
        for n in names:
            p = os.path.join(folder, n)
            if "/tests/" not in p and (n.endswith((".rt", ".rs")) or n == "BUILD.bazel"):
                out[os.path.relpath(p, regions.TOP)] = regions.read_text(p) if n != "BUILD.bazel" else 'rattle_library(\n    name = "core",\n)\n'
    return out


def main():
    wanted = sys.argv[1:]
    rattle = os.environ.get("RATTLE")
    keep = os.environ.get("MERGE_CHECK_WORK")
    work = keep or tempfile.mkdtemp(prefix="merge-check-test-")
    repo = os.path.join(work, "repo")
    shutil.rmtree(repo, ignore_errors=True)
    os.makedirs(repo)
    git(repo, "init", "-q")
    base = dict(BASE, **(library(repo) if rattle else {}))
    root = commit(repo, base)
    g = mc.Git(repo, os.path.join(work, "out"))
    compiler = mc.Compiler(g, rattle, os.path.join(work, "out")) if rattle else None
    bad = missed = broke = 0
    for name, (a, b, want, silent) in CASES.items():
        if wanted and not any(w in name for w in wanted):
            continue
        sides = []
        for change in (a, b):
            files = dict(base)
            change(files)
            sides.append(g.tree(commit(repo, files, root)))
        for one, two in ((0, 1), (1, 0)):  # the order of the branches can't matter
            r = mc.merge(g, g.tree(root), sides[one], "AB"[one], sides[two], "AB"[two])
            disputed = bool(r.disputed)
            if compiler and disputed:
                mc.settle(g, r, compiler, ("aarch64-macos", "x86_64-linux"))
            said = r.status()
            ok = said in want
            if want == {"MIR"}:
                ok = any(e["by"].startswith("MIR") for e in r.equal) and said != "COLLISION" if compiler else disputed
            if "contract" in name and r.again and not any("proofs" in x["needs"] for x in r.again):
                ok, said = False, said + ", but it says nothing of contracts"
            if silent is not None and silent != (not r.git_conflicts):
                ok, said = False, said + ", but git %s" % ("conflicts" if r.git_conflicts else "merges it")
            truth = ""
            if compiler:
                got = []
                for tree in (*sides, r.tree):
                    crates = mc.Crates(g, tree)
                    got.append(all(compiler.mir(tree, crates, "rattle/" + c, "aarch64-macos")[0] == "ok" for c in ("low", "apart", "high", "top")))
                truth = "; compiler: A %s, B %s, merged %s" % tuple("ok" if x else "refused" for x in got)
                if got == [True, True, False]:
                    broke += 1
                    if said == "MERGES":
                        missed, ok = missed + 1, False
            bad += not ok
            print("%s %-42s %s%s" % ("ok  " if ok else "BAD ", name + " (%s)" % "AB BA".split()[one], said, truth), flush=True)
            if not ok:
                mc.report(r, 5)
    bad += crossed(repo, base, root, wanted)
    print("%d wrong; %s" % (bad, "%d merges that only the merged tree fails, %d of them missed" % (broke, missed) if compiler else "no compiler, so no MIR and no second opinion"))
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
