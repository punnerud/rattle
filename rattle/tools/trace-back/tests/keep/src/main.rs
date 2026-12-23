// SPDX-License-Identifier: Apache-2.0
//! The derived walk: each type comes back equal, also with shared parts and a cycle.
use traceable::Keep;
use traceable::keep::{Private, load, save};
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::{Rc, Weak};

#[derive(Keep)]
enum Kind {
    Plain,
    Tagged(String),
}

/// A graph. A node's `next` may lead back to it, and `parent` doesn't own.
#[derive(Keep, Default)]
struct Node {
    name: String,
    next: Vec<Rc<RefCell<Node>>>,
    parent: Weak<RefCell<Node>>,
}

#[derive(Keep)]
struct All {
    kinds: Vec<Kind>,
    numbers: (i64, u8),
    float: f64,
    maybe: Option<Option<u32>>,
    boxed: Box<bool>,
    map: BTreeMap<String, Private<String>>,
    cell: Cell<i16>,
    left: Rc<String>,
    right: Rc<String>,
    ring: Rc<RefCell<Node>>,
}

fn node(name: &str) -> Rc<RefCell<Node>> {
    Rc::new(RefCell::new(Node { name: String::from(name), next: Vec::new(), parent: Weak::new() }))
}

fn made() -> All {
    let mut map = BTreeMap::new();
    map.insert(String::from("a\"\\\n\t"), Private(String::from("æ🙂")));
    let shared = Rc::new(String::from("one string"));
    let (first, second) = (node("first"), node("second"));
    second.borrow_mut().next.push(first.clone());
    second.borrow_mut().parent = Rc::downgrade(&first);
    first.borrow_mut().next.push(second);
    All {
        kinds: vec![Kind::Plain, Kind::Tagged(String::from("x"))],
        numbers: (i64::MIN, 255),
        float: -0.0,
        maybe: Some(None),
        boxed: Box::new(true),
        map,
        cell: Cell::new(-7),
        left: shared.clone(),
        right: shared,
        ring: first,
    }
}

fn check(is_right: bool, what: &str) {
    if !is_right {
        println!("FAILED {}", what);
        std::process::exit(1);
    }
}

fn main() -> u8 {
    let text = save(&made()).unwrap();
    let back = load::<All>(&text).unwrap();
    check(save(&back).unwrap() == text, "a second walk writes the same");
    check(Rc::ptr_eq(&back.left, &back.right), "a shared string is still one");
    let second = back.ring.borrow().next[0].clone();
    let first = second.borrow().next[0].clone();
    check(Rc::ptr_eq(&first, &back.ring), "the ring closes on itself");
    check(Rc::ptr_eq(&second.borrow().parent.upgrade().unwrap(), &first), "the weak pointer leads back");
    check(back.float.to_bits() == (-0.0f64).to_bits(), "a negative zero");
    check(back.numbers.0 == i64::MIN && back.maybe.is_some(), "the numbers");
    drop(first);
    drop(second);

    // An owner that the walk doesn't reach.
    let outside = back.left.clone();
    check(save(&back).unwrap_err().contains("has 3 owners"), "an owner outside the state is refused");
    drop(outside);
    let borrowed = back.ring.borrow_mut();
    check(save(&back).unwrap_err().contains("safe point"), "a borrowed value is refused");
    drop(borrowed);

    // Any single damaged byte is refused, or gives a state that writes itself back as it was read.
    let mut damaged = 0;
    for i in 0..text.len() {
        let mut bytes = text.as_bytes().to_vec();
        bytes[i] ^= 1;
        if let Ok(wrong) = String::from_utf8(bytes) {
            match load::<All>(&wrong) {
                Err(_) => damaged += 1,
                Ok(value) => check(save(&value).unwrap_or(wrong.clone()) == wrong, "an accepted text"),
            }
        }
    }
    check(damaged > 100, "damage to the form is seen");
    check(load::<All>(&text[..text.len() - 1]).is_err(), "a cut text is refused");
    println!("ok");
    0
}
