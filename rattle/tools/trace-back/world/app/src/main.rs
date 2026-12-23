// SPDX-License-Identifier: Apache-2.0
//! A few hundred lights that live over the water at dusk. The host gives it one `tick` after another.
mod change;
mod look;
mod maths;
mod steer;

use maths::{chance, wave};
use traceable::Keep;
use traceable::serve::{Event, Program, serve};
use traceable::ui::{self, Element};

/// Places and speeds are in sixteenths of a pixel.
#[derive(Keep)]
pub struct Creature {
    name: u32,
    x: u32,
    y: u32,
    dx: i32,
    dy: i32,
    // Which of the palette's colours.
    hue: u32,
    // How long its body is, in pixels.
    size: u32,
    // In ticks.
    age: u64,
}

#[derive(Keep)]
pub struct World {
    ticks: u64,
    creatures: Vec<Creature>,
}

struct Dusk;

fn hatch(name: u32) -> Creature {
    let turn = chance(name * 7 + 3, 1024);
    Creature {
        name,
        x: (60 + chance(name * 7 + 1, 1800)) as u32 * 16,
        y: (50 + chance(name * 7 + 2, 560)) as u32 * 16,
        dx: wave(turn) / 80,
        dy: wave(turn + 256) / 80,
        hue: name % 5,
        size: 9 + name * 9 / flight::COUNT as u32,
        age: chance(name * 7 + 4, 900) as u64,
    }
}

/// All speeds are found before anyone moves. Then `flight` moves them, and it's proved that they stay inside.
fn tick(world: &mut World) {
    let mut speeds = Vec::new();
    for creature in world.creatures.iter() {
        speeds.push(steer::steer(creature, world));
    }
    let all = &world.creatures;
    let flock = flight::Flock {
        names: std::array::from_fn(|i: usize| all[i].name),
        xs: std::array::from_fn(|i: usize| all[i].x),
        ys: std::array::from_fn(|i: usize| all[i].y),
    };
    let dx = std::array::from_fn(|i: usize| speeds[i].0 as i16);
    let dy = std::array::from_fn(|i: usize| speeds[i].1 as i16);
    let flight::Flock { names, xs, ys } = flight::fly(flock, &dx, &dy);
    for (i, creature) in world.creatures.iter_mut().enumerate() {
        (creature.dx, creature.dy) = speeds[i];
        (creature.name, creature.x, creature.y) = (names[i], xs[i], ys[i]);
        creature.age += 1;
    }
    world.ticks += 1;
}

impl Program for Dusk {
    type Unit = World;
    type Old = change::Old;
    type Rest = change::Rest;

    fn start() -> Vec<(String, World)> {
        let mut creatures = Vec::new();
        for name in 0..flight::COUNT as u32 {
            creatures.push(hatch(name));
        }
        vec![(String::from("world"), World { ticks: 0, creatures })]
    }

    fn event(unit: &mut World, event: &Event<'_>, _outside: &mut Vec<String>) -> Result<(), String> {
        if event.action != "tick" {
            return Err(String::from("no such action"));
        }
        tick(unit);
        Ok(())
    }

    fn view(_key: &str, unit: &World) -> Element {
        ui::canvas("world", look::picture(unit))
    }

    fn create(_event: &Event<'_>) -> Result<World, String> {
        Err(String::from("there is one world"))
    }

    fn remove(_unit: &World, _event: &Event<'_>, _outside: &mut Vec<String>) -> Result<(), String> {
        Err(String::from("the world stays"))
    }

    fn forward(old: change::Old) -> World {
        change::forward(old)
    }

    fn rex(old: &change::Old) -> change::Rest {
        change::rex(old)
    }

    fn inverse(unit: World, rest: change::Rest) -> Result<change::Old, String> {
        change::inverse(unit, rest)
    }

    fn rest_of_new(unit: &World) -> change::Rest {
        change::rest_of_new(unit)
    }
}

fn main() -> u8 {
    serve::<Dusk>()
}
