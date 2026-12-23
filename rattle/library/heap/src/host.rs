// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! What depends on the target. This is a `.rs` file only so that it can say `cfg(target_os)`, which a `.rt` file
//! can't.

/// A mapping that is longer than whole units by this declines huge pages. New zeros may be touched here and there.
///
/// macOS has no such pages to decline. Its own pages are 16 KiB, and `unmap_pages` leaves one mapped that a mapping
/// only partly fills, so there every mapping of a large block is whole units.
#[cfg(target_os = "linux")]
pub const DECLINING: usize = 4096;
#[cfg(target_os = "macos")]
pub const DECLINING: usize = 0;
