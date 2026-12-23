# SPDX-License-Identifier: Apache-2.0
"""Finds a function in Rattle source. It is a scanner, and no parser of ours or the compiler's: a trace says so."""
from pathlib import Path
import re

SKIP = re.compile(r"""//[^\n]*|/\*.*?\*/|b?r(\#*)".*?"\1|b?"(?:\\.|[^"\\])*"|b?'(?:\\[^\n]+?|[^'\\\n])'""", re.S)
ITEM = re.compile(r"\b(fn|impl|mod|trait|struct|enum)\b\s*([^{};]*)")


def blank(text):
    """The text with its comments and literals blanked, so that brackets and words can be counted."""
    return SKIP.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)


def close(text, at):
    depth = 0
    for i in range(at, len(text)):
        depth += (text[i] == "{") - (text[i] == "}")
        if depth == 0:
            return i + 1
    return len(text)


def functions(path):
    """Each function: its name, the path of modules and impls around it, and where it starts and ends."""
    text = Path(path).read_text()
    plain, out, stack = blank(text), [], []
    for m in ITEM.finditer(plain):
        while stack and stack[-1][1] <= m.start():
            stack.pop()
        kind, head = m[1], m[2]
        if kind == "fn" and not re.match(r"\w+", head):
            continue
        brace = m.end()
        # Clauses have braces of their own. The body is the last block before the next item.
        end = m.start() + 1
        while True:
            rest = re.match(r"\s*(?:requires|ensures|allows)?[^{};]*", plain[brace:])
            brace += rest.end()
            if brace >= len(plain) or plain[brace] != "{":
                end = min(brace + 1, len(plain))
                break
            end = close(plain, brace)
            if kind != "fn" or not re.search(r"\b(requires|ensures|allows)\b[^{}]*$", plain[m.start():brace]):
                break
            brace = end
        if kind == "fn":
            start = plain.rfind("\n", 0, m.start()) + 1
            while True:  # its attributes and comments
                before = text.rfind("\n", 0, max(start - 1, 0)) + 1
                if start == 0 or not re.match(r"\s*(///|#\[)", text[before:start]):
                    break
                start = before
            out.append({"name": re.match(r"\w+", head)[0], "around": [s[0] for s in stack], "start": start,
                        "at": m.start(), "brace": brace, "end": end})
        elif kind in ("impl", "mod", "trait") and brace < len(plain) and plain[brace] == "{":
            stack.append((f"{kind} {' '.join(head.split())}", end))
    return text, out


def line_of(text, at):
    return text.count("\n", 0, at) + 1


def module_file(root, parts):
    """The file of a crate's module, and how many names it used up."""
    file, folder, used = Path(root), Path(root).parent, 0
    for part in parts:
        found = next((p for p in (folder / f"{part}.rs", folder / f"{part}.rt", folder / part / "mod.rs") if p.is_file()), None)
        if not found:
            break
        file, folder, used = found, folder / part, used + 1
    return file, used


def find(source, crates, symbol):
    """The definition of a symbol such as `shop::change::forward`. None if nothing or several things match."""
    crate, *parts = symbol.split("::")
    root = next((r for n, r, _ in crates if n == crate), None)
    if root is None:
        return None
    parts = parts[:next((i for i, p in enumerate(parts) if p.startswith("closure-")), len(parts))]
    file, used = module_file(Path(source) / root, parts[:-1])
    if not parts:
        return None
    text, all = functions(file)
    found = [f for f in all if f["name"] == parts[-1]]
    if len(found) > 1:
        words = {w for p in parts[used:-1] for w in re.split(r"\W+", p.replace("-", " ")) if w not in ("impl", "for", "crate", "")}
        found = [f for f in found if words <= set(re.findall(r"\w+", " ".join(f["around"])))
                 and bool(words) == any(a.startswith("impl") for a in f["around"])]
    if len(found) != 1:
        return None
    f = found[0]
    return {"file": str(file.relative_to(source)), "first_line": line_of(text, f["start"]), "last_line": line_of(text, f["end"] - 1),
            "text": text[f["start"]:f["end"]], "header": " ".join(text[f["at"]:f["brace"]].split()), "inside": f["around"],
            "line": line_of(text, f["at"])}


def called(source, definition, name):
    """The lines in a definition that call a function of this name."""
    first = definition["first_line"]
    plain = blank(definition["text"])
    here = plain.index("fn ") + 3
    return [first + plain.count("\n", 0, m.start()) for m in re.finditer(r"\b%s\s*\(" % re.escape(name), plain) if m.start() > here]


def scalars(header):
    """How many of the first arguments are plain numbers, and whether the result is."""
    kinds = r"(?:[ui](?:8|16|32|64|size)|bool|char)"
    m = re.match(r"fn \w+\s*\((.*?)\)\s*(?:->\s*([^{]+?))?\s*(?:requires|ensures|where|$)", header)
    if not m:
        return 0, None
    count = 0
    for part in m[1].split(","):
        if not re.fullmatch(r"\s*(?:mut )?\w+\s*:\s*%s\s*" % kinds, part):
            break
        count += 1
    result = (m[2] or "").strip()
    return min(count, 4), result if re.fullmatch(kinds, result) else None
