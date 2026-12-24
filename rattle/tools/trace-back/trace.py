# SPDX-License-Identifier: Apache-2.0
"""From an element to the source: stack addresses -> functions and code -> MIR items -> definitions and lines.

The map isn't stored. The program is compiled again from its source, and there is a map only if all of its code is
the same as in the memory of the running program.
"""
from pathlib import Path
import tempfile

import build
import macho
import source as text

FORMAT = "trace-back.trace/1"
OWN = "traceable"


def mir_item(data, name):
    """Where the crate's `mir` file has this item: a length byte and the name, then a length and the item."""
    key = bytes([len(name)]) + name.encode() if len(name) < 128 else None
    at = data.find(key) if key else -1
    if at < 8:
        return None
    size = int.from_bytes(data[at + len(key):at + len(key) + 4], "little")
    return {"item": name, "id": data[at - 8:at].hex(), "bytes": size}


def trace(mark, read_code, builder, sources, homes={}):
    """`read_code(address, size)` reads the running program. `sources` are (label, folder), best first.

    `homes` has the user's own folder of each crate in the first of them. A mark with no element is an address, or
    where a function starts, with 4 added as for a return address.
    """
    stack = mark["origin"]["stack"]
    for number, (label, folder) in enumerate(sources):
        try:
            built = builder.version(folder)
        except build.Refused as why:
            if number + 1 == len(sources):
                raise
            problem = f"{label} doesn't build: {why}"[:500]
            continue
        image = macho.Image(built / "program")
        rows = build.crates(Path(folder) / "program.crates")
        own = {n for n, _, _ in rows} - {OWN}
        frames, all_same = [], True
        for index, address in enumerate(stack):
            name = image.function_at(address - 4)
            if name is None:
                # The C half of the runtime, if both have the same code there.
                all_same &= image.has(address) and read_code(address - 4, 8) == image.code(address - 4, address + 4)
                continue
            if name.split("::")[0] not in own:
                continue
            start, end = image.functions[name]
            running = read_code(start, end - start)
            is_same = running == image.code(start, end)
            all_same &= is_same
            frames.append((index, address, name, start, end, running, is_same))
        # Not only the functions of the chain: with other code elsewhere this isn't the running version's source.
        all_same &= read_code(image.start, image.length) == image.code(image.start, image.start + image.length)
        if all_same and frames:
            problem = None
            break
        problem = f"{label} gives other code than the running program has"
    is_certain = all_same and bool(frames)
    result = {"format": FORMAT, "element": mark["element"], "version": mark["program"]["version"], "source": label,
              "certain": [], "not_certain": [], "chain": []}
    if number and is_certain:
        result["not_certain"].append(f"{sources[0][0]} isn't what is running: it gives other code. This trace is of {label}.")
    if not is_certain:
        # Lines of other code would only mislead.
        result.update(source=None, refused=problem + ", so there is no map from its code to a line",
                      next="find the source and compiler that the running version was built with")
        return result
    result["certain"].append("all code of the running program has the same bytes as a new build of this source")
    mirs, where = {}, {} if number else homes
    place = mark["origin"]["place"]
    called = None

    def between(frame, name, found, address):
        """The nearest places in the code before and after an address."""
        inside = [p for p in macho.places(image, name) if found["first_line"] <= p[1] <= found["last_line"]]
        before = [p[1] for p in inside if p[0] < address]
        after = [p[1] for p in inside if p[0] >= address]
        frame["line_between"] = [before[-1] if before else found["first_line"], after[0] if after else found["last_line"]]
        frame["line_from"] = "the places in the code around the " + ("call" if mark["element"] else "address")

    for index, address, name, start, end, running, is_same in frames:
        crate = name.split("::")[0]
        if crate not in mirs:
            with tempfile.NamedTemporaryFile(dir=builder.folder) as out:
                mirs[crate] = Path(out.name).read_bytes() if builder.mir(folder, crate, out.name) else b""
        frame = {"function": name, "language": "rattle",
                 "code": {"function_start": start, "function_bytes": end - start, "returns_to": address,
                          "call": running[max(0, address - 24 - start):address - start].hex(), "same_bytes": is_same},
                 "mir": mir_item(mirs[crate], name)}
        found = text.find(folder, rows, name)
        if found:
            frame["definition"] = {k: found[k] for k in ("file", "first_line", "last_line", "header")}
            frame["definition"]["path"] = where.get(name.split("::")[0], str(Path(folder) / name.split("::")[0])) + "/" + found["file"].split("/", 1)[1]
        else:
            frame["definition"] = None
        frame["line"], frame["line_from"] = None, "no place recorded"
        if called is None:
            if place:
                frame["line"], frame["column"] = place["line"], place["column"]
                frame["line_from"] = "the compiler, in the running program"
            elif found and not mark["element"]:
                if address - 4 == start:
                    frame["line"], frame["line_from"] = found["line"], "the function's definition, found by scanning the source"
                else:
                    between(frame, name, found, address - 4)
        elif found:
            lines = text.called(folder, found, called)
            # The calls are in the code in the order of the source, so the nth is the nth.
            sites = [at for at, to in macho.calls(image, name) if to.split("::")[-1] == called]
            if len(lines) == len(sites) and address - 4 in sites:
                frame["line"] = lines[sites.index(address - 4)]
                frame["line_from"] = "the call's position among the calls of that function, found by scanning the source"
            else:
                between(frame, name, found, address)
        called = name.split("::")[-1]
        result["chain"].append(frame)
    if not place and mark["element"]:
        result["not_certain"].append("no place recorded for the element: its crate isn't unconfined, so the compiler "
                                     "gives none. The first function below made it; its definition is given, and no line.")
    result["not_certain"].append("definitions and callers' lines are found by scanning the source, not by the compiler")
    if mark["element"]:
        result["not_certain"].append("this says which code made the element, and not why its value is what it is")
    return result


def coverage(program, folder):
    """How much of the program's own code has a line today, for the proposal in the README."""
    image, rows = macho.Image(program), build.crates(Path(folder) / "program.crates")
    own, out = {n for n, _, _ in rows} - {OWN}, {"functions": 0, "with_definition": 0, "instructions": 0, "places": 0}
    for name, (start, end) in image.functions.items():
        if name.split("::")[0] in own:
            out["functions"] += 1
            out["with_definition"] += text.find(folder, rows, name) is not None
            out["instructions"] += (end - start) // 4
            out["places"] += len(macho.places(image, name))
    return out
