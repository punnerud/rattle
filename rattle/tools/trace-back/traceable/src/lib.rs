// SPDX-License-Identifier: Apache-2.0
//! What a program needs so that trace-back can walk its state, mark its elements and swap it.
//!
//! - `keep` walks a value from its owner and writes it, or reads it back. Types derive it.
//! - `ui` is a tree of elements. With the feature `dev`, each one says where it was made.
//! - `serve` answers the host, one line for each question, between two events.
pub mod keep;
pub mod serve;
pub mod ui;
