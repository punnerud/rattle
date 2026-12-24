# `theorems`

The results: `arm64_implements` (`lemmas/Linking.antt`) and `linked_implements` (`lemmas/Loading.antt`). `a_host` and `add_checked_implements`, in
[`../darwin`](../darwin), show that the first isn't empty. Of the crates for these theorems, only this one names `arm64_follows`. The
others take a proof of `Follows` as an argument or don't need it, so a lemma of `theory` doesn't make them run again.

No theorem here may ask for that proof: `prove.py` looks for it in the text, and tries wrong variants.

From [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64`, commit
`da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. [`../README.md`](../README.md) says what we changed and what is proved.
