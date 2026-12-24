// SPDX-License-Identifier: Apache-2.0
include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

pub fn add(x: u64) -> u64 {
    unsafe { one_part::one_add(x) }
}

pub fn nest(depth: u64) -> u64 {
    unsafe { one_part::one_nest(depth) }
}
