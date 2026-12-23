# `processor`

The model as a processor of the original's (`specs/Chip.antt`), how it takes a step (`lemmas/Steps.antt`) and how it reads and
writes operands (`lemmas/Operands.antt`). The crates above that only name the processor rest on this one, so a lemma
of `theory` doesn't make them run again.

From [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64/theory`, commit
`da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. [`../README.md`](../README.md) says what we changed.
