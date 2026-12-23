// SPDX-License-Identifier: Apache-2.0
//! The rRETL pair from `name` to `first` and `last`, as in hotswap/live/live.py.
//!
//! `forward` cuts at the first space. It loses whether a space was there when nothing follows it, and
//! `rex` keeps that.
use crate::Order;
use traceable::keep::Private;

/// The state before this version, by its old name, since that is a part of its shape.
mod old {
    use crate::Line;
    use traceable::Keep;
    use traceable::keep::Private;

    #[derive(Keep)]
    pub struct Order {
        pub name: Private<String>,
        pub lines: Vec<Line>,
        pub is_member: bool,
        pub paid_at: Option<u64>,
    }
}

pub type Old = old::Order;
pub type Rest = bool;

fn cut(name: &str) -> (&str, &str) {
    name.split_once(' ').unwrap_or((name, ""))
}

pub fn forward(old: Old) -> Order {
    let (first, last) = cut(&old.name.0);
    let (first, last) = (Private(String::from(first)), Private(String::from(last)));
    Order { first, last, lines: old.lines, is_member: old.is_member, paid_at: old.paid_at }
}

pub fn rex(old: &Old) -> Rest {
    old.name.0.contains(' ') && cut(&old.name.0).1.is_empty()
}

pub fn inverse(order: Order, rest: Rest) -> Result<Old, String> {
    if order.first.0.contains(' ') {
        return Err(String::from("a first name with a space can't be told from a last name"));
    }
    let space = if rest || !order.last.0.is_empty() { " " } else { "" };
    let name = Private(format!("{}{}{}", order.first.0, space, order.last.0));
    Ok(old::Order { name, lines: order.lines, is_member: order.is_member, paid_at: order.paid_at })
}

pub fn rest_of_new(_order: &Order) -> Rest {
    false
}
