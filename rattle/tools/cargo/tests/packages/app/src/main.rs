// SPDX-License-Identifier: Apache-2.0
use std::thread;

// Each package calls the other through these, so calls to both are open on one thread.
#[unsafe(no_mangle)]
extern "C" fn one_turn(depth: u64) -> u64 {
    other::nest(depth)
}

#[unsafe(no_mangle)]
extern "C" fn other_turn(depth: u64) -> u64 {
    one::nest(depth)
}

fn main() {
    // Whichever starts first, and both at once.
    let threads: Vec<_> = (0..8u64).map(|i| thread::spawn(move || if i % 2 == 0 { one::add(i) + other::add(i) } else { other::add(i) + one::add(i) })).collect();
    let sums: Vec<_> = threads.into_iter().map(|t| t.join().unwrap()).collect();
    println!("{sums:?}");

    let threads: Vec<_> = (0..4u64).map(|i| thread::spawn(move || if i % 2 == 0 { one::nest(99) } else { other::nest(99) + one::add(i) })).collect();
    let sums: Vec<_> = threads.into_iter().map(|t| t.join().unwrap()).collect();
    println!("{sums:?} {}", one::nest(99));
}
