#!/bin/bash
# SPDX-License-Identifier: Apache-2.0

# o3.sh: writes the program of prove.sh's case o3. `many` takes more words than O3 passes in a call, so Quick compiles it, and
# it is called through a pointer that the passes over MIR can't see through. Neither `big` nor `frame` may be inlined away.
cat <<'END'
#![dialect(Rust)]

fn harmonic(n: u32) -> f64 {
    let mut sum = 0.0;
    let mut i = 1;
    while i < n {
        sum += 1.0 / (i as f64);
        i = i.wrapping_add(1);
    }
    sum
}

fn escapes(cr: f64, ci: f64) -> u32 {
    let (mut x, mut y, mut k) = (0.0f64, 0.0f64, 0u32);
    while k < 50 && x * x + y * y < 4.0 {
        let next = x * x - y * y + cr;
        y = 2.0 * x * y + ci;
        x = next;
        k = k.wrapping_add(1);
    }
    k
}

fn picture() -> u32 {
    let mut total = 0u32;
    let mut row = 0u32;
    while row < 24 {
        let mut col = 0u32;
        while col < 32 {
            let cr = (col as f32 / 16.0 - 1.5) as f64;
            let ci = (row as f64) / 12.0 - 1.0;
            total = total.wrapping_add(escapes(cr, ci));
            col = col.wrapping_add(1);
        }
        row = row.wrapping_add(1);
    }
    total
}

fn mix<T: Copy>(a: T, b: T, first: bool) -> T {
    if first { a } else { b }
}

fn wide(seed: u128) -> u64 {
    let mut x = seed;
    let mut i = 0u32;
    while i < 100 {
        x = x.wrapping_mul(0x2545_F491_4F6C_DD1D).wrapping_add(1);
        i = i.wrapping_add(1);
    }
    (x >> 64) as u64
}

fn halves(x: u128, y: u128) -> u128 {
    let d = if y == 0 { 3 } else { y };
    (x / d) ^ (x % d)
}

fn turned(x: u128, by: u32) -> u64 {
    let y = x.rotate_left(by) ^ x.count_ones() as u128 ^ x.leading_zeros() as u128 ^ x.reverse_bits();
    (y ^ (y >> 64)) as u64
}

fn pinned(a: f64, b: f64) -> u64 {
    (a.min(b) * 100.0) as u64 ^ (a.max(b) * 7.0) as u64 ^ (a.mul_add(b, 1.0) * 3.0) as u64
}

fn mixed(n: u32) -> u64 {
    let mut acc = 0u64;
    let mut i = 0u32;
    while i < n {
        let x = (i as u128).wrapping_mul(0x9E37_79B9_7F4A_7C15_F39C_C060_5CED_C835);
        acc ^= turned(x, i) ^ (halves(x, (i as u128) << 70) as u64) ^ pinned(i as f64 / 3.0, 50.0 - i as f64 / 7.0);
        i = i.wrapping_add(1);
    }
    acc
}

END
echo '#[inline(never)]'
echo 'fn big(seed: u64) -> u64 {'
echo '    let v0 = seed;'
for i in $(seq 1 1499); do echo "    let v$i = seed.wrapping_mul($((2 * i + 3))).wrapping_add(v$((i - 1)));"; done
echo '    let mut out = 0u64;'
for i in $(seq 0 1499); do echo "    out = out.wrapping_add(v$i).rotate_left(1);"; done
printf '    out\n}\n\n'
printf '#[inline(never)]\nfn many('
for i in $(seq 1 300); do printf 'a%s: u64, ' "$i"; done
printf ') -> u64 {\n    let mut out = 0u64;\n'
for i in $(seq 1 300); do echo "    out = out.wrapping_add(a$i) ^ (out >> 7);"; done
printf '    out\n}\n\nfn call_many(s: u64) -> u64 {\n    let f: fn('
for i in $(seq 1 300); do printf 'u64, '; done
printf ') -> u64 = core::hint::black_box(many);\n    f('
for i in $(seq 1 300); do printf 's, '; done
printf ')\n}\n\n'
cat <<'END'
#[inline(never)]
fn frame(seed: u64) -> u64 {
    let mut a = [0u64; 3000];
    let mut i = 0;
    while i < 3000 {
        a[i] = seed.wrapping_mul(i as u64);
        i += 1;
    }
    let b = a;
    b[17] ^ b[2999]
}

fn h_seed() -> u64 {
    11
}

fn main() -> u8 {
    let h = (harmonic(100_000) * 1000.0) as u64;
    let p = picture() as u64;
    let w = wide(7);
    let m = mix(h, p, h > p) ^ mix(w, 3u64, true);
    let k = mixed(200) ^ big(h_seed()) ^ frame(5) ^ call_many(h_seed());
    let out = k.wrapping_add(h).wrapping_mul(31).wrapping_add(p).wrapping_mul(31).wrapping_add(m);
    ((out ^ (out >> 8) ^ (out >> 16) ^ (out >> 32)) & 0xff) as u8
}
END
