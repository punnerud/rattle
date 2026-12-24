#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests raw_code.py on copies of the sources: a new use of `Code::new` or `Code::checked` has to fail, however it is written."""
import os, shutil, sys, tempfile
sys.dont_write_bytecode = True
import raw_code

work = os.path.realpath(tempfile.mkdtemp())
try:
    assert not raw_code.differs(), raw_code.differs()
    for folder in raw_code.FOLDERS: shutil.copytree(f"{raw_code.BACKEND}/{folder}", f"{work}/{folder}")
    shutil.copytree(f"{raw_code.BACKEND}/{raw_code.OVER}", f"{work}/{raw_code.OVER}")
    assert not raw_code.differs(work)

    def said(file, change):
        at = f"{work}/{file}"
        was = open(at).read()
        open(at, "w").write(change(was))
        try: return raw_code.differs(work)
        finally: open(at, "w").write(was)

    # A new function in each folder, in each way to write it.
    BYTES = "vec![0x1F, 0x20, 0x03, 0xD5]"
    for folder in raw_code.FOLDERS:
        for body in (f"Code::new({BYTES}, Vec::new())", f"object::Code::new({BYTES}, Vec::new())", f"Code\n        ::checked(&{BYTES}, Vec::new()).unwrap()",
                     f"<Code>::new({BYTES}, Vec::new())", f"<object::Code>::new({BYTES}, Vec::new())", "Code::decode(input).unwrap()"):
            it = said(f"{folder}/lib.rt", lambda text: text + f"\nfn planted() -> Code {{\n    {body}\n}}\n")
            assert it == f"{folder}/lib.rt: planted makes code from bytes 1 times, and 0 are listed", (folder, body, it)
    # A file that takes another's place counts, and the one whose place it takes doesn't.
    encode, planted = "codegen/quick/src/encode.rt", "\nfn planted() -> Code { Code::new(Vec::new(), Vec::new()) }\n"
    assert said(f"{raw_code.OVER}/{encode}", lambda text: text + planted) == f"{encode}: planted makes code from bytes 1 times, and 0 are listed"
    assert not said(encode, lambda text: text + planted)
    # Another name for the type, a second use where one is listed, and a new file.
    for line in ("use object::Code as Raw;", "use object::{Code as Raw, Symbol};", "type Raw = Code;", "type Raw = object::Code;"):
        assert "1 times, and 0 are listed" in said("abi/tables/src/lib.rt", lambda text: line + "\n" + text), line
    listed = "runtime/src/macos_arm64.rt"
    assert said(listed, lambda text: text.replace("    Code::new(bytes, relocations)\n", "    let _ = Code::new(Vec::new(), Vec::new());\n    Code::new(bytes, relocations)\n")) \
        == f"{listed}: code_of makes code from bytes 2 times, and 1 are listed"
    new = f"{work}/abi/ffi/hosted/src/planted.rt"
    open(new, "w").write("fn planted() -> Code { Code::new(Vec::new(), Vec::new()) }\n")
    assert "hosted/src/planted.rt: planted" in raw_code.differs(work); os.remove(new)
    # A listed use that is gone, and what isn't a use.
    assert "return_to_c does so 0 times, and 1 are listed" in said(listed, lambda text: text.replace("Code::new(runtime_words::RET", "keep(runtime_words::RET"))
    for harmless in ("// Code::new(bytes)", "/* Code::new(bytes) */", 'const A: &str = "Code::new";', "fn f() { LargeCode::new(); Encode::new(); }"):
        assert not said("abi/tables/src/lib.rt", lambda text: text + "\n" + harmless + "\n"), harmless
    # Every use needs a reason.
    record = work + "/raw_code.tsv"
    open(record, "w").write("a.rt\tf\t1\t \n")
    try: raw_code.listed(record)
    except SystemExit: pass
    else: raise AssertionError("a use without a reason was taken")
finally:
    shutil.rmtree(work)
print("raw_code: passed")
