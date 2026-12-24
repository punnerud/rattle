# `runtime_words`

What each word of the macOS runtime does, by the model in [`../model`](../model). The words come from the functions in
[`../../runtime/words`](../../runtime/words), which are proved to give the numbers in its `specs`. Each function
in `src` here calls the one of the same name, and ensures what the word that it gets is decoded to. So the claim is
about that function's own result, for all registers and offsets that it takes.

`fields.py` writes what the lemmas say about a word's fields, from the tests in the model's decoder. Run it after a change to
`../model/src/Richer.antt` or to a `-- fields:` line. `prove.py` and `quick.py` stop if its output is out of date.

The runtime writes each of its words by one of these functions, for the default encoder and for the proved one. Which words a routine
has isn't specified, so nothing here says what a routine does.

`any_word` is about the type instead of one function: whatever a `Word` is, the model decodes it, or it is `brk #0` or `udf #0`. The runtime
promises that its finished routines are made of such words (`IsMade` in `../../runtime/specs/Made.antt`).

## The words that aren't pairs

`src/others.rt` has the functions for the 32 forms of the runtime's encoder that aren't pairs: sums and masks, moves, loads and stores of one
register, jumps, calls, addresses, a barrier and traps. For a function that takes an offset, `leads` also says that the model reads that same offset out
of the word, for every offset that fits.

- `lemmas/Others.antt` has the decoding. `is_page` is `ADRP` with any number of pages, as a linker fills it in. It is also about the first word
  of a linker's stub, as `is_load_ahead` and `is_jump_to` are about the other two.
- `ranges.py` writes the facts about fields there.
- `wrong.py` makes a wrong change to each lemma, and sees that it's refused at that lemma. It takes some minutes.

What the instructions do to registers and memory is in the model. That it does what this Mac does is tried by
[`../model/tests`](../model/tests), not proved.
