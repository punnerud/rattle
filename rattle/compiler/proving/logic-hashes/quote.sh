#!/bin/sh
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# Prints a crate whose first constant is the standard input, which has no quotes or backslashes. With a name, prints
# one more constant of the crate, of that name, to add after it.

if [ $# = 0 ]; then
  echo '#![dialect(Rust)]'
  echo "// Linux's set, which a build that names Linux's calls is made with: //bazel:stated_logic."
  name=HASHES
else
  echo "// macOS's set, for a build that names macOS's calls: the same, with logic/macos/system as RattleSystem, and before"
  echo "// it the libraries of logic/macos that it is made of."
  name=$1
fi
printf 'pub const %s: &str = "' "$name"
cat
echo '";'
