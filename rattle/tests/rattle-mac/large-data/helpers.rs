// SPDX-License-Identifier: Apache-2.0

//! A panic that Rust catches, which needs the unwind tables that `cc` keeps.

pub fn catches(value: u32) -> u32 {
    std::panic::catch_unwind(|| if value == 0 { panic!("caught on purpose") } else { value + 1 }).unwrap_or(77)
}
