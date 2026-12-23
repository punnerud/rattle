// SPDX-License-Identifier: Apache-2.0
//! What the world looks like. All colours and shapes come from here, and the page only draws them.
use crate::maths::{chance, length, mix, wave};
use crate::{Creature, World};
use traceable::ui::Drawing;

pub const PIXEL: i32 = 16;
/// Where the water begins.
pub const SHORE: i32 = 680 * PIXEL;
const RIGHT: i32 = 1920 * PIXEL;
const BOTTOM: i32 = 1080 * PIXEL;

pub struct Palette {
    /// From the top down to the horizon.
    pub sky: [u32; 6],
    /// The light that the sun left at the horizon.
    pub afterglow: u32,
    /// From the farthest to the nearest.
    pub hills: [u32; 3],
    /// From the shore down.
    pub water: [u32; 4],
    /// The creatures' five colours.
    pub lights: [u32; 5],
    pub words: u32,
    /// Behind the words, so that nothing in the water disturbs them.
    pub ground: u32,
}

pub fn palette() -> Palette {
    Palette {
        sky: [0x7f8386, 0x84888b, 0x8a8e90, 0x919495, 0x97999a, 0x9d9f9f],
        afterglow: 0x0a0a0a,
        hills: [0x808486, 0x6d7174, 0x595d60],
        water: [0x8b8f91, 0x7c8083, 0x6c7073, 0x5c6063],
        lights: [0x4a4a48, 0x454547, 0x4c4a4a, 0x505050, 0x464a4b],
        words: 0xf2f2f0,
        ground: 0x4b4f52,
    }
}

fn sky(to: &mut Drawing, _world: &World, colours: &Palette) {
    to.band(0, SHORE, &colours.sky);
    to.glow((1290 * PIXEL, SHORE), 900 * PIXEL, 330 * PIXEL, colours.afterglow, 150);
}

fn hills(to: &mut Drawing, colours: &Palette) {
    let layers = [(150, 46, 5, 90), (92, 40, 8, 400), (30, 30, 11, 700)];
    for (layer, (height, swing, pace, start)) in layers.iter().enumerate() {
        let mut points = vec![(RIGHT, SHORE), (0, SHORE)];
        for step in 0..161 {
            let bend = wave(step * pace * 3 / 5 + start) * swing / 4096 + wave(step * pace * 9 / 5 + start * 2) * swing / 9000;
            let ground = SHORE - (height + bend).max(2) * PIXEL;
            points.push((step * 12 * PIXEL, ground));
            // Trees stand on the nearest hill where it's dry.
            if layer == 2 && height + bend > 9 {
                let tree = (7 + chance(step as u32 * 3 + 5, 20)) * PIXEL;
                points.push(((step * 12 + 5) * PIXEL, ground - tree));
            }
        }
        to.shape(&points, colours.hills[layer], 255);
        to.glow((RIGHT / 2, SHORE - (height - 30) * PIXEL), 1500 * PIXEL, 70 * PIXEL, colours.sky[4], 34);
    }
}

fn water(to: &mut Drawing, world: &World, colours: &Palette) {
    to.band(SHORE, BOTTOM, &colours.water);
    to.glow((1290 * PIXEL, SHORE), 620 * PIXEL, 260 * PIXEL, colours.afterglow, 110);
    for ripple in 0..90u32 {
        let depth = chance(ripple * 5 + 1, 380);
        let sway = wave(world.ticks as i32 * 4 + chance(ripple, 1024)) / 128;
        let wide = 30 + depth / 3 + chance(ripple * 5 + 2, 90);
        let x = 1290 + (chance(ripple * 5 + 3, 1000) - 500) * (120 + depth) / 260 + sway;
        let y = SHORE + (4 + depth) * PIXEL;
        let strength = (70 + wave(world.ticks as i32 * 6 + ripple as i32 * 97) / 70).max(0) * (420 - depth) / 420;
        to.glow((x * PIXEL, y), wide * PIXEL, (2 + depth / 90) * PIXEL, colours.afterglow, strength);
    }
}

/// A creature: a light with two wings.
fn lantern(to: &mut Drawing, creature: &Creature, colours: &Palette) {
    let (x, y) = (creature.x as i32, creature.y as i32);
    let colour = colours.lights[creature.hue as usize];
    let size = creature.size as i32;
    let far = length(creature.dx, creature.dy).max(1);
    let (ax, ay) = (creature.dx * 256 / far, creature.dy * 256 / far);
    let wing = size;
    let at = |ahead: i32, aside: i32| (x + (ax * ahead - ay * aside) / 16, y + (ay * ahead + ax * aside) / 16);
    to.glow((x, y), size * 5 * PIXEL, size * 5 * PIXEL, colour, 34);
    let points = [
        at(size * 3 / 4, 0), at(size / 4, wing / 4), at(-size / 3, wing * 8 / 5), at(-size / 6, wing / 3), at(-size * 3 / 4, 0),
        at(-size / 6, -wing / 3), at(-size / 3, -wing * 8 / 5), at(size / 4, -wing / 4),
    ];
    to.shape(&points, mix(colour, 0xffffff, 110), 240);
    to.glow((x, y), size * PIXEL * 3 / 2, size * PIXEL * 3 / 2, mix(colour, 0xffffff, 120), 120);
}

fn grouped(mut number: u64) -> String {
    let mut groups = Vec::new();
    while number > 999 {
        groups.push(format!("{:03}", number % 1000));
        number /= 1000;
    }
    let mut text = format!("{}", number);
    for group in groups.iter().rev() {
        text.push(' ');
        text.push_str(group);
    }
    text
}

/// How long the world has lived. The ground behind it is many thin layers, so that it has no edge.
fn counter(to: &mut Drawing, world: &World, colours: &Palette) {
    for layer in 0..20 {
        let (wide, high) = (430 - layer * 10, 215 - layer * 5);
        let mut points = Vec::new();
        for corner in 0..64 {
            points.push(((1570 + wave(corner * 16 + 256) * wide / 4096) * PIXEL, (968 + wave(corner * 16) * high / 4096) * PIXEL));
        }
        to.shape(&points, colours.ground, 26);
    }
    to.words((1392 * PIXEL, 950 * PIXEL), 88 * PIXEL, &grouped(world.ticks), colours.words, 255);
    to.words((1396 * PIXEL, 998 * PIXEL), 36 * PIXEL, "ticks since the start", colours.words, 225);
    to.words((1396 * PIXEL, 1042 * PIXEL), 36 * PIXEL, &format!("{} creatures", world.creatures.len()), colours.words, 225);
}

pub fn picture(world: &World) -> Drawing {
    let (mut to, colours) = (Drawing::new(), palette());
    sky(&mut to, world, &colours);
    hills(&mut to, &colours);
    water(&mut to, world, &colours);
    for creature in world.creatures.iter() {
        lantern(&mut to, creature, &colours);
    }
    counter(&mut to, world, &colours);
    to
}
