// SPDX-License-Identifier: Apache-2.0
//! What is left when `is_member` was added in the change before: its old state has another shape than the one that runs.
use crate::{Line, Order};
use traceable::Keep;
use traceable::keep::Private;

#[derive(Keep)]
pub struct Old {
    pub name: Private<String>,
    pub lines: Vec<Line>,
    pub paid_at: Option<u64>,
}

pub type Rest = ();

pub fn forward(old: Old) -> Order {
    Order { name: old.name, lines: old.lines, is_member: false, paid_at: old.paid_at }
}

pub fn rex(_old: &Old) -> Rest {}

pub fn inverse(order: Order, _rest: Rest) -> Result<Old, String> {
    if order.is_member {
        return Err(String::from("a member can't be told from others there"));
    }
    Ok(Old { name: order.name, lines: order.lines, paid_at: order.paid_at })
}

pub fn rest_of_new(_order: &Order) -> Rest {}
