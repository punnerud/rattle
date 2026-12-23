#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests parts.py: every way in which a module can go missing has to be seen, whatever left it out."""
import os, shutil, sys, tempfile
sys.dont_write_bytecode = True
import parts

work = os.path.realpath(tempfile.mkdtemp())
CRATES = {"low": ["low"], "top": ["top", "low"]}
parts.RECORD = work + "/left_out.tsv"


def put(path, text):
    os.makedirs(os.path.dirname(f"{work}/{path}"), exist_ok=True); open(f"{work}/{path}", "w").write(text)


class Fake:
    src = work
    dropped, copies = set(), {}

    def antt(self, crate, part, prefix):
        words = []
        for down, _, names in os.walk(f"{work}/{crate}/{part}"):
            for name in names:
                path = os.path.relpath(f"{down}/{name}", work)
                if path in self.dropped: continue
                words += ["--antt", f"{prefix}{os.path.relpath(path, f'{crate}/{part}')}={self.copies.get(path, path)}"]
        return words


def found(proved=("low", "top")): return parts.left_out(proof, CRATES, list(CRATES), proved)


try:
    proof = Fake()
    put("low/specs/Lib.antt", "pub mod Lemmas\n"); put("low/specs/Lemmas.antt", "pub mod One\n")
    put("low/lemmas/One.antt", "from Rattle.away.specs.X use y\n"); put("low/lemmas/Two.antt", "z\n"); put("low/proofs/Lib.antt", "p\n")
    put("top/lemmas/Uses.antt", "from Rattle.low.specs.Lemmas.One use y\n"); put("top/lemmas/Again.antt", "from Rattle.top.specs.Lemmas.Uses use y\n")
    assert parts.lines(found()) == [] and not parts.differs(found(), work, True)
    assert parts.verdict("low", found()) == "accepted" and parts.told(found()) == ""
    # With the missing crate, also for those that need the module, in its own crate and above.
    proof.dropped = {"low/lemmas/One.antt", "top/lemmas/Uses.antt", "top/lemmas/Again.antt"}
    wanted = ["low\tlemmas/One.antt\tneeds away", "top\tlemmas/Again.antt\tneeds away", "top\tlemmas/Uses.antt\tneeds away"]
    assert parts.lines(found()) == wanted, parts.lines(found())
    assert parts.verdict("low", found()) == "accepted in part: 4 of 5 modules of low"
    # A run fails until the record has the list, and again when one more goes missing or one comes back.
    assert "now left out:  low\tlemmas/One.antt" in parts.differs(found(), work, True)
    assert not parts.differs(found(), work, True)  # the record is OUT's own file here
    proof.dropped |= {"low/lemmas/Two.antt"}
    assert "now left out:  low\tlemmas/Two.antt\tnamed in prove.py" in parts.differs(found(), work, False)
    proof.dropped = {"low/lemmas/One.antt", "top/lemmas/Uses.antt"}
    assert "only recorded: top\tlemmas/Again.antt" in parts.differs(found(), work, False)
    # A copy may lose lines that name modules, and nothing else.
    proof.dropped = set(); put("copy", ""); proof.copies = {"low/specs/Lemmas.antt": "copy"}; assert parts.lines(found()) == []
    proof.copies = {"low/lemmas/Two.antt": "copy"}; assert parts.lines(found()) == ["low\tlemmas/Two.antt\tnamed in prove.py"]
    proof.copies = {}; proof.dropped = {"low/proofs/Lib.antt"}; assert len(parts.lines(found())) == 1 and parts.lines(found(["top"])) == []
    # over/absent takes a module from the tree itself.
    real = parts.absent_from; parts.absent_from = lambda folder: {"lemmas/Gone.antt"} if folder == "low" else set()
    proof.dropped = set(); assert parts.lines(found()) == ["low\tlemmas/Gone.antt\tover/absent"]; parts.absent_from = real
finally: shutil.rmtree(work)
print("ok")
