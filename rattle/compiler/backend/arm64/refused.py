# SPDX-License-Identifier: Apache-2.0
"""Judges why a wrong variant was refused, for each `prove.py --wrong` here.

A refusal counts only where it shows that the change is wrong: at the changed function's postcondition, at a claim that is
false now, or where the word is decoded as another instruction. Where a lemma only spells the old word, a right word in another form
would be refused as well, so that shows nothing. No text says whether the claim is the one that the change was made for. A
variant may name it, and then the refusal has to stand in that lemma or function."""
import os, re
from typing import NamedTuple

NO_NAME = r"in scope|has no field|missing field|unused|not used|syntax|parse|token|is not a function|applied to an argument"
NOT_PROVED = r"the goal does(?:n't| not) follow|the goal fails|the part `|the fact that is missing|list a hypothesis|`cc` proves"
# An equation whose sides are words, or lists of them.
OF_WORDS = r"(?:three_registers|some|cond [^≡]*(?:∷|none|_words)|\w+_words?|\w+\.before \+\+|\(?own \+\+|\[) ?.* ≡ |.* ≡ (?:some )?(?:own|code|words)$"


class Refusal(NamedTuple):
    shown: bool
    place: str  # file:line, or empty
    claim: str  # the lemma or function that the place is in, if its text is given
    reason: str


def last_part(text):
    """The last argument of a call."""
    depth = 0
    for i in range(len(text) - 1, -1, -1):
        depth += (text[i] in ")]}") - (text[i] in "([{")
        if text[i] == " " and not depth: return text[i + 1:]
    return text


def another_instruction(flat, want, got):
    """Whether two types `decode W ≡ I` that spell the same word in two ways differ only in the instruction. The text has to
    say that they differ nowhere else once computed, and what differs may not be found in either word."""
    only = re.search(r"computed as far as they go, the two types differ only where one has `([^`]*)` \(expected\) and the other has `([^`]*)` \(found\)", flat)
    if not only or only[1] == only[2]: return False
    (word, _), (other, found) = (it.split(" ≡ ", 1) for it in (want, got))
    has = lambda text, it: re.search(rf"(?<![\w.]){re.escape(it)}(?![\w.])", text)
    parts = [it[1:-1] if it.startswith("(") and it.endswith(")") else it for it in only.groups()]
    return bool(has(found, parts[1])) and not any("decode" in it or "three_registers" in it or has(word, it) or has(other, it) for it in parts)


def only_form(want, got):
    """Whether what is asked for and what was given differ in form alone, so that neither says anything false. Such an error often
    comes along with one that counts, or with none."""
    word = r"\w+_word .* < 2 \^ 32$"
    return (got == "𝕀"  # a proof with an argument too many or too few
            or bool(re.search(r"→ AreWords \w+$", want))  # how a lemma spells the words
            or bool(re.match(word, want) and re.match(word, got))  # that a word fits in 32 bits, of two spellings
            or bool((it := re.fullmatch(r"\d+( < \d+)", want)) and re.fullmatch(r"\d+" + it[1], got)))  # a register's number is small enough, of two numbers


def shows(error):
    """Whether one error is about a claim that the change made false."""
    first, flat = error.split("\n")[0], re.sub(r"\s+", " ", error)
    at = re.search(r"--> (\S+?):\d", error)
    if at and at[1].endswith(".rt"): return "has goals that its tactic doesn't prove" in first
    if re.search(NO_NAME, first): return False
    # What a signature leaves folded is no claim yet.
    if re.match(r"`rw`|this `and_word`", first): return False
    if first.startswith("expected type") and "does not unfold here" in flat: return False
    # Which free register the lemma names. The right value there would be refused as well.
    if re.search(r"`\d+` \(expected\), right after `Stands [^`]*\(put`, and the other has `\d+` ", flat): return False
    if "the two indices" in first: return "right after `record {registers = " in first
    if re.search(NOT_PROVED, first): return True
    want, got = re.search(r"expected type `(.*?)`(?: |,|\.|$)", flat), re.search(r"but this has type `(.*?)`(?: |\.|$)", flat)
    # Two values, as the solver compared them.
    sides = re.search(r"`([^`]*)` ≟ `([^`]*)`(?::| --> [^≟]*?)? does not hold", flat) or re.search(r"error: `([^`]*)` --> .*? ≟ `([^`]*)`:? does not hold", "error: " + flat)
    if sides and not (want and got) and any("decode" in it for it in sides.groups()):
        # As below: which instruction the word is has to be said, and not only that the two aren't the same.
        values = re.search(r"the two sides are `(.*?)` \(left\) and `(.*?)` \(right\)", flat)
        if values: return values[1] != values[2] and "decode" not in values[0]
        # Both sides decode the same word, and once computed they differ in one place. So that place is in the instruction.
        words = [re.match(r"decode (.*?) ≡ ", it) for it in sides.groups()]
        only = re.search(r"computed as far as they go, the two sides differ only where one has `([^`]*)` \(left\) and the other has `([^`]*)` \(right\)", flat)
        return bool(only) and all(words) and words[0][1] == words[1][1] and only[1] != only[2] and "decode" not in only[0]
    if sides and not (want and got): return not any(re.match(OF_WORDS + r"|decode\b|HasWords?\b|AreWords\b", it) for it in sides.groups())
    if not (want and got): return any(f"{it} `" in first for it in ("the two sides are", "the two types are", "one side reads"))
    want, got = want[1], got[1]
    if only_form(want, got): return False
    if re.match(r"HasWords?\b|AreWords\b|Site\b", want): return False
    # The words come last. If they are the same, the two differ in what the words do.
    if re.match(r"Sound\b|Synced\b|Acts\b|LaneRun\b", want): return last_part(want) == last_part(got)
    decoded = [re.search(r"\bdecode (.*?) ≡ ", it) for it in (want, got)]
    # `refl` where `decode` stays folded: no two values differ, so nothing says what the word is. Where it was computed, the
    # text names both.
    computed = re.search(r"the two types are `(.*?)` \(expected\) and `(.*?)` \(found\)", flat)
    named = computed and computed[1] != computed[2] and "decode" not in computed[0]
    if any(decoded) and first.startswith("expected type") and re.match(r"(.*) ≡ \1$", got) and not named: return False
    if any(decoded): return all(decoded) and (decoded[0][1] == decoded[1][1] or another_instruction(flat, want, got))
    return not re.match(OF_WORDS, want)


def named_at(text, line):
    """The lemma or function that a line is in. After a `where` with helpers, a later clause of the lemma is the lemma's again."""
    for it in reversed(text.split("\n")[:line]):
        if found := re.match(r"\s*(?:(?:pub(?:\(crate\))?|abbrev|const|unsafe) )*(?:fn (\w+)|([^\s:(){}=]+) :(?: |$))", it): return found[1] or found[2]
        if (found := re.match(r"([^\s:(){}=]+) .*=(?: |$)", it)) and re.search(rf"^(?:(?:pub|abbrev) )*{re.escape(found[1])} :(?: |$)", text, re.M): return found[1]
    return ""


def in_signature(text, line, name):
    """Whether a line is before the first clause of the lemma `name`, so that no claim has been tried."""
    for it in reversed(text.split("\n")[:line]):
        if found := re.match(rf"\s*(?:pub |abbrev )*{re.escape(name)}(?![^\s:])(?P<colon> :(?: |$))?", it): return bool(found["colon"]) and " = " not in it
    return False


def judge(said, text_of=lambda at: "", claim=None, examples=()):
    """What the refusal's whole text says. `text_of` gives a file's text as it was tried. With `claim`, the refusal shows something
    only in the lemma or function of that name. An example may be refused only since its text no longer fits, so an error in
    the files `examples` is read only if there's no other.
    The checker may print the errors of two modules in either order. So each is judged by itself, and the refusal shows something
    if one error alone does. That one is given back, or the first if none does."""
    errors = re.split(r"^.*?error: ", said, flags=re.M)[1:]
    if not errors: return Refusal(False, "", "", said.strip()[:300])
    place_of = lambda error: re.search(r"--> (\S+?):(\d+)", error)
    others = [e for e in errors if (at := place_of(e)) and not at[1].endswith(tuple(examples))]
    each = [judge_one(e, place_of(e), text_of, claim) for e in others or errors]
    return next((it for it in each if it.shown), each[0])


def judge_one(error, at, text_of, claim):
    """What one error says, whatever the others do."""
    reason = error.split("\n")[0][:300]
    if not at: return Refusal(False, "", "", reason)
    text = text_of(at[1]) or ""
    name = named_at(text, int(at[2]))
    shown = shows(error) and not (name and at[1].endswith(".antt") and in_signature(text, int(at[2]), name))
    if shown and claim and claim != name: shown, reason = False, f"it had to be refused in {claim}, not in {name}: {reason}"
    return Refusal(shown, f"{at[1]}:{at[2]}", name, reason)


def keep(folder, name, said):
    """Writes the whole text, also of a variant that was accepted, so that somebody can read it later."""
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}.txt", "w") as file: file.write(said or "ACCEPTED\n")
