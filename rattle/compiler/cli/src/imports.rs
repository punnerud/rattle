// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! Which imports of a Mac program libSystem lacks. Only a compiler that runs on a Mac can say, as macOS
//! has no such library on disk. This is a `.rs` file only so that it can say `cfg(target_os)`, which a
//! `.rt` file can't.

#[cfg(target_os = "macos")]
mod host;
#[cfg(target_os = "macos")]
pub(crate) use host::missing;

#[cfg(not(target_os = "macos"))]
pub(crate) fn missing(_imports: &[macho::MachImport]) -> Result<Option<Vec<usize>>, String> {
    Ok(None)
}
