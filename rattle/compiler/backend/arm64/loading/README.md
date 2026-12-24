# `loading`

A file from the linker, loaded and then started as `specs/Started.antt` says, is laid out as the original's `Mapped` asks (`runtime/theory`), and its memory holds all that MIR takes from the image (`holds_image`). [`../theorems`](../theorems) has `linked_implements`. `specs/Image.antt` is what a loader has to give, and it names no system. Of the branches it asks that each reaches its target (`are_near`), which the linker checks, and that the two are a multiple of 4 bytes apart (`are_whole`), which it doesn't: that is a premise of `linked_implements`, and of `../darwin`'s theorems by `SuitsLoader`. [`../darwin`](../darwin) has programs that meet `CanStart` and give an `Image`. No file for Linux is shown to.

From [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64/loading`, commit
`da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. [`../README.md`](../README.md) says what we changed and what is proved.
