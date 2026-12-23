# `runtime_words`

What each word of the macOS runtime does, by the model in [`../model`](../model). The words come from the functions in
[`../../runtime/words`](../../runtime/words), which are proved to give the numbers in its `specs/Forms.antt`. Each function
in `src/lib.rt` here calls the one of the same name, and ensures what the word that it gets is decoded to. So the claim is
about that function's own result, for all registers and offsets that it takes.

`fields.py` writes what the lemmas say about a word's fields, from the tests in the model's decoder. Run it after a change to
`../model/src/Richer.antt` or to a `-- fields:` line. `prove.py` and `quick.py` stop if its output is out of date.

The runtime doesn't use these functions yet. The forms done so far are those in `src/lib.rt`.
