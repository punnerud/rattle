# `over`

Files that stand in for the compiler's at the same path, in the tree that `../prove.py` lays out. No build reads them. Some are the original's own, in place of files that our compiler has changed. `../README.md` lists those.

From [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64/over`, commit
`da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. [`../README.md`](../README.md) says what we changed and what is proved.

`compiler/backend/codegen` is from there too: `Theorem.antt`, `Program.antt` and `Copies.antt` say `HasCodeOf` where the original says what a
process of x86's Linux does. `HasCodeOf` has a condition that theirs didn't need: an image of at most `MAX_OFFSET`.
