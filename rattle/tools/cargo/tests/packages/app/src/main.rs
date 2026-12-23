// SPDX-License-Identifier: Apache-2.0
use std::thread;

fn main() {
    // Whichever starts first, and both at once.
    let threads: Vec<_> = (0..8u64).map(|i| thread::spawn(move || if i % 2 == 0 { one::add(i) + other::add(i) } else { other::add(i) + one::add(i) })).collect();
    let sums: Vec<_> = threads.into_iter().map(|t| t.join().unwrap()).collect();
    println!("{sums:?}");
}
