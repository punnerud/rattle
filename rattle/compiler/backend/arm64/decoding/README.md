# `decoding`

Each word that the assembler writes is decoded to the instruction that it should be (`lemmas/Decoding.antt`).
It is a crate of its own because only the words and the decoder can change what it says, while checking it took most of
the time of `theory`.

From [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64/theory/lemmas/Decoding.antt`,
commit `da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. [`../README.md`](../README.md) says what we changed.
