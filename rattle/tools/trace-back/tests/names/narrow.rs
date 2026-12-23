// SPDX-License-Identifier: Apache-2.0
//! A wrong pair: a price doesn't fit in a byte, and `rex` doesn't keep what is lost.
use crate::Order;

mod old {
    use traceable::Keep;
    use traceable::keep::Private;

    #[derive(Keep)]
    pub struct Line {
        pub item: String,
        pub price: u64,
        pub count: u64,
    }

    #[derive(Keep)]
    pub struct Order {
        pub name: Private<String>,
        pub lines: Vec<Line>,
        pub is_member: bool,
        pub paid_at: Option<u64>,
    }
}

pub type Old = old::Order;
pub type Rest = ();

pub fn forward(old: Old) -> Order {
    let mut lines = Vec::new();
    for line in old.lines {
        lines.push(crate::Line { item: line.item, price: line.price as u8, count: line.count });
    }
    Order { name: old.name, lines, is_member: old.is_member, paid_at: old.paid_at }
}

pub fn rex(_old: &Old) -> Rest {}

pub fn inverse(order: Order, _rest: Rest) -> Result<Old, String> {
    let mut lines = Vec::new();
    for line in order.lines {
        lines.push(old::Line { item: line.item, price: line.price as u64, count: line.count });
    }
    Ok(old::Order { name: order.name, lines, is_member: order.is_member, paid_at: order.paid_at })
}

pub fn rest_of_new(_order: &Order) -> Rest {}
