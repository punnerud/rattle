#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests targets.py: a crate that begins to depend on the target has to be seen, and so has a library crate with no proof."""
import os, shutil, sys, tempfile
sys.dont_write_bytecode = True
import targets

work = os.path.realpath(tempfile.mkdtemp())


def put(path, text):
    os.makedirs(os.path.dirname(f"{work}/{path}"), exist_ok=True); open(f"{work}/{path}", "w").write(text)


def said(): return targets.differs(list(targets.rows(work, set())), record)


try:
    put("library/heap/src/lib.rt", "mod alloc;\n"); put("library/heap/proofs/Lib.antt", "-- nothing\n")
    put("library/plain/src/lib.rt", "// no theorem\n")
    put("compiler/one/src/lib.rt", '#![targets("x86_64-linux", "aarch64-macos")]\n'); put("compiler/one/proofs/Lib.antt", "")
    record = targets.table(targets.rows(work, set()))
    assert "library/heap" not in record and "library/plain" not in record and "compiler/one" in record
    assert said() == ""

    put("library/third_party/other/src/lib.rt", ""); put("library/README.md", "")
    assert targets.library(work) == ["heap", "plain"]

    # As host.rs came into heap.
    put("library/heap/src/host.rs", "// cfg(target_os) in a comment is nothing.\n"); assert said() == ""
    for line in ('#[cfg(target_os = "macos")]', '#[cfg(all(\n    feature = "x",\n    target_arch = "aarch64"))]', "#[cfg(not(unix))]",
                 'if cfg!(target_vendor = "apple") {}', '#[cfg_attr(target_os = "macos", inline)]'):
        put("library/heap/src/host.rs", line + "\npub const DECLINING: usize = 0;\n")
        assert "library/heap\tcfg in src/host.rs\tcheck.sh\tcheck.sh" in said(), line
    put("library/heap/src/host.rs", '#[cfg(feature = "x")]\nconst TARGET: u8 = 0;\n'); assert said() == ""

    put("library/heap/proofs/Lib.antt", "let target = S.declarations.target in\n"); assert "library/heap" in said()
    put("library/heap/proofs/Lib.antt", ""); assert said() == ""
    put("compiler/one/src/lib.rt", '#![targets("x86_64-linux")]\n'); assert "compiler/one" in said()
    put("compiler/one/src/lib.rt", '#![targets("x86_64-linux", "aarch64-macos")]\n')
    put("compiler/two/src/main.rt", '#![targets("aarch64-macos")]\n'); put("compiler/two/proofs/Lib.antt", ""); assert "compiler/two" in said()
    shutil.rmtree(work + "/compiler/two"); assert said() == ""
    shutil.rmtree(work + "/compiler/one"); assert "only in targets.tsv: compiler/one" in said()

    # heap refused, or never asked for.
    put("cache/crates/core-1/core.done", "k"); put("cache/crates/heap-1/heap.contracts", "")
    assert targets.left_out(work + "/cache", ["core", "heap"]) == ["heap"]
    put("cache/crates/heap-2/heap.done", "k"); assert targets.left_out(work + "/cache", ["core", "heap"]) == []
finally: shutil.rmtree(work)
print("targets.py sees each crate that begins to depend on the target, and each that isn't proved.")
