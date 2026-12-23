// SPDX-License-Identifier: Apache-2.0
//! The rRETL pair from the version before this one. While the state keeps its shape, nothing changes.
//!
//! To add a field `clicks` to `Counter`, put the old type here, with its old name, and say how to go both ways:
//!
//!     mod old {
//!         #[derive(traceable::Keep)]
//!         pub struct Counter {
//!             pub count: u64,
//!         }
//!     }
//!     pub type Old = old::Counter;
//!     pub fn forward(old: Old) -> Counter { Counter { count: old.count, clicks: 0 } }
//!     pub fn inverse(counter: Counter, _rest: Rest) -> Result<Old, String> { Ok(Old { count: counter.count }) }
use crate::Counter;

pub type Old = Counter;
pub type Rest = ();

pub fn forward(old: Old) -> Counter {
    old
}

pub fn rex(_old: &Old) -> Rest {}

pub fn inverse(counter: Counter, _rest: Rest) -> Result<Old, String> {
    Ok(counter)
}

pub fn rest_of_new(_counter: &Counter) -> Rest {}
