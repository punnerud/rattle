// SPDX-License-Identifier: Apache-2.0
//! Where each creature wants to go. `flight` has the last word on where it can.
use crate::maths::{length, wave};
use crate::{Creature, World};

/// How a creature's speed changes in one tick, in sixteenths of a pixel. Each one is alone: it turns a little,
/// now this way and now that.
fn wish(me: &Creature, _world: &World) -> (i32, i32) {
    let turn = wave(me.age as i32 * 5 + me.name as i32 * 173) / 700;
    (-me.dy * turn / 100, me.dx * turn / 100)
}

/// The new speed: the wish, a turn before the edges, and never too slow or too fast.
pub fn steer(me: &Creature, world: &World) -> (i32, i32) {
    let (push_x, push_y) = wish(me, world);
    let (mut dx, mut dy) = (me.dx + push_x, me.dy + push_y);
    let edge = 130 * 16;
    let (right, bottom) = (flight::WIDTH as i32, flight::HEIGHT as i32);
    dx += ((edge - me.x as i32).max(0) - (me.x as i32 - right + edge).max(0)) / 200;
    dy += ((edge - me.y as i32).max(0) - (me.y as i32 - bottom + edge).max(0)) / 200;
    let speed = length(dx, dy).max(1);
    let wanted = speed.clamp(40, 104 - me.size as i32);
    (dx * wanted / speed, dy * wanted / speed)
}
