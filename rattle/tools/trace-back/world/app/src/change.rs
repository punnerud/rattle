// SPDX-License-Identifier: Apache-2.0
//! The rRETL pair from the version before this one. While the state keeps its shape, nothing changes.
use crate::World;

pub type Old = World;
pub type Rest = ();

pub fn forward(old: Old) -> World {
    old
}

pub fn rex(_old: &Old) -> Rest {}

pub fn inverse(world: World, _rest: Rest) -> Result<Old, String> {
    Ok(world)
}

pub fn rest_of_new(_world: &World) -> Rest {}
