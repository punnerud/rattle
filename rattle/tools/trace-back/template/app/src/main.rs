// SPDX-License-Identifier: Apache-2.0
//! A counter. Change STEP and save this file while it runs: the new code takes over, and the count is kept.
mod change;

use traceable::Keep;
use traceable::serve::{Event, Program, serve};
use traceable::ui::{self, Element};

const STEP: u64 = 1;

/// The state. If you add or change a field, change.rs has to say how the old state becomes the new one.
#[derive(Keep)]
pub struct Counter {
    count: u64,
}

struct App;

fn view(counter: &Counter) -> Element {
    ui::column("counter", vec![
        ui::title("title", "Counter"),
        ui::text("count", &format!("{}", counter.count)),
        ui::button("add", &format!("Add {}", STEP), "add"),
    ])
}

fn act(counter: &mut Counter, action: &str) -> Result<(), String> {
    if action != "add" {
        return Err(String::from("no such action"));
    }
    counter.count = counter.count.checked_add(STEP).ok_or_else(|| String::from("the count is full"))?;
    Ok(())
}

impl Program for App {
    type Unit = Counter;
    type Old = change::Old;
    type Rest = change::Rest;

    fn start() -> Vec<(String, Counter)> {
        vec![(String::from("first"), Counter { count: 0 })]
    }

    fn event(counter: &mut Counter, event: &Event<'_>, _outside: &mut Vec<String>) -> Result<(), String> {
        act(counter, event.action)
    }

    fn view(_key: &str, counter: &Counter) -> Element {
        view(counter)
    }

    fn create(_event: &Event<'_>) -> Result<Counter, String> {
        Ok(Counter { count: 0 })
    }

    fn remove(_counter: &Counter, _event: &Event<'_>, _outside: &mut Vec<String>) -> Result<(), String> {
        Ok(())
    }

    fn forward(old: change::Old) -> Counter {
        change::forward(old)
    }

    fn rex(old: &change::Old) -> change::Rest {
        change::rex(old)
    }

    fn inverse(counter: Counter, rest: change::Rest) -> Result<change::Old, String> {
        change::inverse(counter, rest)
    }

    fn rest_of_new(counter: &Counter) -> change::Rest {
        change::rest_of_new(counter)
    }
}

fn main() -> u8 {
    serve::<App>()
}
