// SPDX-License-Identifier: Apache-2.0
// A Rust program with the archive of one library and the dylib of another.
include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

unsafe extern "C" {
    fn second_add(x: u64) -> u64;
}

fn main() {
    let sums = unsafe { (first::first_add(1), second_add(1)) };
    assert_eq!(sums, (2, 101));
    println!("ok");
}
