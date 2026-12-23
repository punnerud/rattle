// SPDX-License-Identifier: Apache-2.0
//! The program's side of the host: a question is one line of tab-separated words, and so is its
//! answer, in JSON. `forward` gives its two states as text, which goes back byte for byte. A question is asked only between two events, so each one is at a safe point.
use crate::keep::{self, Keep, Out, Shape};
use crate::ui::{self, Element};
use std::collections::BTreeMap;
use std::io::Write;

/// What the user did, with the time that the host read. A program reads no clock itself.
pub struct Event<'a> {
    pub unit: &'a str,
    pub clock: u64,
    pub action: &'a str,
    pub argument: &'a str,
}

/// The state is a map of units, which refer to each other only by key.
pub trait Program {
    type Unit: Keep;
    /// The unit of the version before this one, and what `forward` loses of it.
    type Old: Keep;
    type Rest: Keep;

    fn start() -> Vec<(String, Self::Unit)>;
    /// Handles one event. What should happen outside goes to `outside`, and the host does it.
    fn event(unit: &mut Self::Unit, event: &Event<'_>, outside: &mut Vec<String>) -> Result<(), String>;
    fn view(key: &str, unit: &Self::Unit) -> Element;
    /// Makes a unit, or refuses to. The event has its key, and no unit has that key.
    fn create(event: &Event<'_>) -> Result<Self::Unit, String>;
    /// Whether the unit may go. It's removed after this.
    fn remove(unit: &Self::Unit, event: &Event<'_>, outside: &mut Vec<String>) -> Result<(), String>;

    fn forward(old: Self::Old) -> Self::Unit;
    fn rex(old: &Self::Old) -> Self::Rest;
    fn inverse(unit: Self::Unit, rest: Self::Rest) -> Result<Self::Old, String>;
    /// The rest for a unit that this version made, which has no old state to take it from.
    fn rest_of_new(unit: &Self::Unit) -> Self::Rest;
}

#[cfg(feature = "dev")]
mod code {
    unsafe extern "C" {
        safe fn trace_back_base() -> u64;
        safe fn trace_back_code(at: u64, out: &mut [u8; 4096], size: u64) -> u64;
    }

    /// Where the running image starts, and bytes of its own code.
    pub fn answer(words: &[&str]) -> Result<String, String> {
        if words.len() == 1 {
            return Ok(format!("{{\"base\":{}}}", trace_back_base()));
        }
        let at = words[1].parse::<u64>().map_err(|_| String::from("no address"))?;
        let mut bytes = [0u8; 4096];
        let size = trace_back_code(at, &mut bytes, 4096);
        let mut text = String::from("\"");
        for byte in bytes.iter().take(size as usize) {
            text.push_str(&format!("{:02x}", *byte));
        }
        text.push('"');
        Ok(text)
    }
}

#[cfg(not(feature = "dev"))]
mod code {
    pub fn answer(_words: &[&str]) -> Result<String, String> {
        Err(String::from("not a development build"))
    }
}

type Units<P> = BTreeMap<String, <P as Program>::Unit>;

fn pair(first: (&str, &str), second: (&str, &str)) -> String {
    format!("{{\"{}\":{},\"{}\":{}}}", first.0, first.1, second.0, second.1)
}

fn quoted(text: &str) -> String {
    let mut out = Out::new();
    out.string(text);
    out.text
}

fn answer<P: Program>(units: &mut Units<P>, words: &[&str]) -> Result<String, String> {
    let missing = || String::from("no such unit");
    match (words[0], words.len()) {
        ("shape", 1) => Ok(pair(
            ("shape", &quoted(&Shape::of::<P::Unit>())),
            ("old", &quoted(&Shape::of::<P::Old>())),
        )),
        ("units", 1) => {
            let mut keys = Vec::new();
            for key in units.keys() {
                keys.push(key.clone());
            }
            keep::save(&keys)
        }
        ("start", 1) => {
            for (key, unit) in P::start() {
                units.insert(key, unit);
            }
            Ok(String::from("{}"))
        }
        ("get", 2) => keep::save(units.get(&String::from(words[1])).ok_or_else(missing)?),
        ("put", 3) => {
            let unit = keep::load::<P::Unit>(words[2])?;
            units.insert(String::from(words[1]), unit);
            Ok(String::from("{}"))
        }
        ("remove", 2) => {
            units.remove(&String::from(words[1])).ok_or_else(missing)?;
            Ok(String::from("{}"))
        }
        ("dump", 1) => keep::save(units),
        ("load", 2) => {
            *units = keep::load::<Units<P>>(words[1])?;
            Ok(String::from("{}"))
        }
        ("event", 5) => {
            let clock = words[2].parse::<u64>().map_err(|_| String::from("no clock"))?;
            let argument = keep::load::<String>(words[4])?;
            let event = Event { unit: words[1], clock, action: words[3], argument: &argument };
            let mut outside = Vec::new();
            let unit = units.get_mut(&String::from(words[1])).ok_or_else(missing)?;
            P::event(unit, &event, &mut outside)?;
            Ok(format!("{{\"outside\":{}}}", keep::save(&outside)?))
        }
        ("create", 4) => {
            let key = String::from(words[1]);
            if units.contains_key(&key) {
                return Err(String::from("there is one with that name"));
            }
            let clock = words[2].parse::<u64>().map_err(|_| String::from("no clock"))?;
            let argument = keep::load::<String>(words[3])?;
            let unit = P::create(&Event { unit: words[1], clock, action: "create", argument: &argument })?;
            units.insert(key, unit);
            Ok(String::from("{\"outside\":[]}"))
        }
        ("close", 4) => {
            let key = String::from(words[1]);
            let clock = words[2].parse::<u64>().map_err(|_| String::from("no clock"))?;
            let argument = keep::load::<String>(words[3])?;
            let event = Event { unit: words[1], clock, action: "remove", argument: &argument };
            let mut outside = Vec::new();
            P::remove(units.get(&key).ok_or_else(missing)?, &event, &mut outside)?;
            let text = format!("{{\"outside\":{}}}", keep::save(&outside)?);
            units.remove(&key);
            Ok(text)
        }
        ("view", 2) => {
            ui::restart();
            let mut out = Out::new();
            let unit = units.get(&String::from(words[1])).ok_or_else(missing)?;
            P::view(words[1], unit).write(&mut out);
            out.finish()
        }
        ("view_of", 3) => {
            ui::restart();
            let mut out = Out::new();
            P::view(words[1], &keep::load::<P::Unit>(words[2])?).write(&mut out);
            out.finish()
        }
        ("forward", 2) => {
            let old = keep::load::<P::Old>(words[1])?;
            let rest = keep::save(&P::rex(&old))?;
            let state = keep::save(&P::forward(old))?;
            Ok(pair(("state", &quoted(&state)), ("rest", &quoted(&rest))))
        }
        ("inverse", 3) => {
            let unit = keep::load::<P::Unit>(words[1])?;
            let old = P::inverse(unit, keep::load::<P::Rest>(words[2])?)?;
            keep::save(&old)
        }
        ("rest_of_new", 2) => keep::save(&P::rest_of_new(&keep::load::<P::Unit>(words[1])?)),
        ("code", _) => code::answer(words),
        _ => Err(String::from("unknown question")),
    }
}

/// Answers questions until the host closes the input.
pub fn serve<P: Program>() -> u8 {
    let mut units: Units<P> = BTreeMap::new();
    let mut line = String::new();
    loop {
        line.clear();
        match std::io::stdin().read_line(&mut line) {
            Ok(0) | Err(_) => return 0,
            Ok(_) => {}
        }
        let words: Vec<&str> = line.trim_end_matches('\n').split('\t').collect();
        let text = match answer::<P>(&mut units, &words) {
            Ok(value) => format!("{{\"ok\":{}}}\n", value),
            Err(why) => format!("{{\"error\":{}}}\n", quoted(&why)),
        };
        let mut output = std::io::stdout();
        if output.write_all(text.as_bytes()).is_err() || output.flush().is_err() {
            return 1;
        }
    }
}
