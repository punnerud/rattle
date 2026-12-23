// SPDX-License-Identifier: Apache-2.0
//! A shop with an order for each customer: a list with prices, a discount, a total and a button.
mod change;

use traceable::keep::Private;
use traceable::serve::{Event, Program, serve};
use traceable::ui::{self, Element};
use traceable::Keep;

#[derive(Keep)]
pub struct Line {
    item: String,
    price: u64,
    count: u64,
}

#[derive(Keep)]
pub struct Order {
    name: Private<String>,
    lines: Vec<Line>,
    is_member: bool,
    paid_at: Option<u64>,
}

struct Shop;

fn line(item: &str, price: u64, count: u64) -> Line {
    Line { item: String::from(item), price, count }
}

fn order(name: &str, is_member: bool) -> Order {
    let lines = vec![line("Coffee", 4500, 2), line("Bun", 3200, 1), line("Tea", 3800, 0)];
    Order { name: Private(String::from(name)), lines, is_member, paid_at: None }
}

fn money(amount: u64) -> String {
    format!("{}.{:02}", amount / 100, amount % 100)
}

fn sum(order: &Order) -> u64 {
    let mut sum = 0;
    for line in order.lines.iter() {
        sum += line.price * line.count;
    }
    sum
}

fn total(order: &Order) -> u64 {
    if order.is_member { prices::member_price(sum(order)) } else { sum(order) }
}

fn line_row(index: usize, line: &Line) -> Element {
    let id = format!("line-{}", index);
    let price = money(line.price * line.count);
    ui::row(&id, vec![
        ui::text(&format!("{}-item", id), &format!("{} x {}", line.count, line.item)),
        ui::text(&format!("{}-price", id), &price),
        ui::button(&format!("{}-add", id), "+", &format!("add-{}", index)),
    ])
}

fn amount_row(id: &str, label: &str, amount: u64) -> Element {
    ui::row(id, vec![
        ui::text(&format!("{}-label", id), label),
        ui::text(&format!("{}-amount", id), &money(amount)),
    ])
}

fn customer(order: &Order) -> Element {
    ui::input("name", &order.name.0, "rename")
}

fn view(order: &Order) -> Element {
    let mut rows = vec![ui::title("title", "Order"), customer(order)];
    for (index, line) in order.lines.iter().enumerate() {
        rows.push(line_row(index, line));
    }
    rows.push(amount_row("discount", "Discount", sum(order) - total(order)));
    rows.push(amount_row("total", "Total", total(order)));
    rows.push(match order.paid_at {
        Some(_) => ui::text("paid", "Paid"),
        None => ui::button("pay", "Pay", "pay"),
    });
    ui::column("order", rows)
}

fn act(order: &mut Order, event: &Event<'_>, outside: &mut Vec<String>) -> Result<(), String> {
    if event.action == "pay" {
        if order.paid_at.is_some() {
            return Err(String::from("already paid"));
        }
        outside.push(format!("pay {} {}", event.unit, total(order)));
        order.paid_at = Some(event.clock);
        return Ok(());
    }
    if order.paid_at.is_some() {
        return Err(String::from("a paid order can't change"));
    }
    if event.action == "rename" {
        order.name = Private(String::from(event.argument));
        return Ok(());
    }
    let index = event.action.strip_prefix("add-").and_then(|index| index.parse::<usize>().ok());
    match index.and_then(|index| order.lines.get_mut(index)) {
        Some(line) if line.count < 1000 => {
            line.count += 1;
            Ok(())
        }
        _ => Err(String::from("no such action")),
    }
}

impl Program for Shop {
    type Unit = Order;
    type Old = change::Old;
    type Rest = change::Rest;

    fn start() -> Vec<(String, Order)> {
        vec![
            (String::from("ada"), order("Ada Lovelace", true)),
            (String::from("grace"), order("Grace", false)),
        ]
    }

    fn event(unit: &mut Order, event: &Event<'_>, outside: &mut Vec<String>) -> Result<(), String> {
        act(unit, event, outside)
    }

    fn view(_key: &str, unit: &Order) -> Element {
        view(unit)
    }

    fn create(event: &Event<'_>) -> Result<Order, String> {
        if event.argument.is_empty() {
            return Err(String::from("a customer needs a name"));
        }
        Ok(order(event.argument, false))
    }

    fn remove(unit: &Order, _event: &Event<'_>, _outside: &mut Vec<String>) -> Result<(), String> {
        if unit.paid_at.is_some() { Err(String::from("a paid order stays")) } else { Ok(()) }
    }

    fn forward(old: change::Old) -> Order {
        change::forward(old)
    }

    fn rex(old: &change::Old) -> change::Rest {
        change::rex(old)
    }

    fn inverse(unit: Order, rest: change::Rest) -> Result<change::Old, String> {
        change::inverse(unit, rest)
    }

    fn rest_of_new(unit: &Order) -> change::Rest {
        change::rest_of_new(unit)
    }
}

fn main() -> u8 {
    serve::<Shop>()
}
