// SPDX-License-Identifier: Apache-2.0
//! The rRETL pair from the version before this one. While the state keeps its shape, nothing changes.
use crate::Order;

pub type Old = Order;
pub type Rest = ();

pub fn forward(old: Old) -> Order {
    old
}

pub fn rex(_old: &Old) -> Rest {}

pub fn inverse(order: Order, _rest: Rest) -> Result<Old, String> {
    Ok(order)
}

pub fn rest_of_new(_order: &Order) -> Rest {}
