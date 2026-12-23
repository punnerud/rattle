// SPDX-License-Identifier: Apache-2.0
//! Whole numbers only, so that a run gives the same picture each time.

/// A sine: 1024 steps go around once, and the result is from -4096 to 4096.
pub fn wave(angle: i32) -> i32 {
    let half = angle.rem_euclid(512);
    let bow = half * (512 - half);
    let height = 16384 * bow / (327680 - bow);
    if angle.rem_euclid(1024) < 512 { height } else { -height }
}

/// How long the way from the origin to a point is.
pub fn length(x: i32, y: i32) -> i32 {
    let square = x as i64 * x as i64 + y as i64 * y as i64;
    if square == 0 {
        return 0;
    }
    let mut guess = (x.abs().max(y.abs()) as i64) + (x.abs().min(y.abs()) as i64) / 2 + 1;
    for _ in 0..2 {
        guess = (guess + square / guess) / 2;
    }
    guess.max(1) as i32
}

/// A number from 0 up to `below` that looks like chance and is the same each time.
pub fn chance(seed: u32, below: u32) -> i32 {
    let mut x = seed.wrapping_mul(2654435761) ^ 0x9e3779b9;
    x ^= x >> 15;
    x = x.wrapping_mul(2246822519);
    x ^= x >> 13;
    (x % below) as i32
}

/// Between two colours, by `part` of 256.
pub fn mix(a: u32, b: u32, part: i32) -> u32 {
    let one = |shift: u32| {
        let (a, b) = ((a >> shift & 255) as i32, (b >> shift & 255) as i32);
        ((a + (b - a) * part / 256) as u32) << shift
    };
    one(16) | one(8) | one(0)
}
