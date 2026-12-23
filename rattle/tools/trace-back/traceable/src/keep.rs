// SPDX-License-Identifier: Apache-2.0
//! The walk of a program's state. Every value has one owner, so it reaches all of the state.
//!
//! `#[derive(Keep)]` writes it for a struct with named fields and for an enum. A type with no `Keep`
//! is refused by the compiler, by its name: references, raw pointers, files, sockets, threads,
//! locks, `Instant`, function pointers and closures. The text is JSON in one fixed form, so `load`
//! accepts only what `save` writes.
use std::any::Any;
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::{Rc, Weak};

/// A counted pointer that the walk has met.
struct Met {
    address: usize,
    /// How often the walk came to it, and how many owners it has.
    times: usize,
    owners: usize,
    is_open: bool,
}

pub struct Out {
    pub text: String,
    met: Vec<Met>,
    pub refused: Option<String>,
}

impl Out {
    pub fn new() -> Out {
        Out { text: String::new(), met: Vec::new(), refused: None }
    }

    fn refuse(&mut self, why: String) {
        if self.refused.is_none() {
            self.refused = Some(why);
        }
    }

    pub fn string(&mut self, value: &str) {
        self.text.push('"');
        let mut is_plain = true;
        for byte in value.as_bytes() {
            is_plain &= *byte >= 32 && *byte != b'"' && *byte != b'\\' && *byte != 127;
        }
        if is_plain {
            self.text.push_str(value);
        } else {
            self.escaped(value);
        }
        self.text.push('"');
    }

    fn escaped(&mut self, value: &str) {
        for c in value.chars() {
            match c {
                '"' => self.text.push_str("\\\""),
                '\\' => self.text.push_str("\\\\"),
                c if (c as u32) < 32 || c as u32 == 127 => {
                    self.text.push_str(&format!("\\u{:04x}", c as u32));
                }
                c => self.text.push(c),
            }
        }
    }

    /// The text, unless some pointer has an owner that the walk didn't reach.
    pub fn finish(mut self) -> Result<String, String> {
        for (id, met) in self.met.iter().enumerate() {
            if met.times != met.owners && self.refused.is_none() {
                self.refused = Some(format!(
                    "shared value {} has {} owners, and this walk reached {}",
                    id, met.owners, met.times
                ));
            }
        }
        match self.refused {
            Some(why) => Err(why),
            None => Ok(self.text),
        }
    }
}

pub struct In<'a> {
    text: &'a [u8],
    at: usize,
    shared: Vec<Box<dyn Any>>,
}

impl<'a> In<'a> {
    pub fn new(text: &'a str) -> In<'a> {
        In { text: text.as_bytes(), at: 0, shared: Vec::new() }
    }

    pub fn at(&self) -> usize {
        self.at
    }

    pub fn is_done(&self) -> bool {
        self.at == self.text.len()
    }

    pub fn has(&mut self, wanted: &str) -> bool {
        let wanted = wanted.as_bytes();
        if self.text.len() - self.at < wanted.len() {
            return false;
        }
        let mut i = 0;
        while i < wanted.len() {
            if self.text[self.at + i] != wanted[i] {
                return false;
            }
            i += 1;
        }
        self.at += wanted.len();
        true
    }

    pub fn expect(&mut self, wanted: &str) -> Option<()> {
        if self.has(wanted) { Some(()) } else { None }
    }

    fn digits(&mut self) -> Option<u64> {
        let start = self.at;
        let mut value = 0u64;
        while self.at < self.text.len() && self.text[self.at].is_ascii_digit() {
            value = value.checked_mul(10)?.checked_add((self.text[self.at] - b'0') as u64)?;
            self.at += 1;
        }
        let has_zero = self.at - start > 1 && self.text[start] == b'0';
        if self.at == start || has_zero { None } else { Some(value) }
    }

    pub fn string(&mut self) -> Option<String> {
        self.expect("\"")?;
        let mut bytes: Vec<u8> = Vec::new();
        loop {
            let c = *self.text.get(self.at)?;
            self.at += 1;
            if c == b'"' {
                return String::from_utf8(bytes).ok();
            }
            if c < 32 {
                return None;
            }
            if c != b'\\' {
                bytes.push(c);
                continue;
            }
            let kind = *self.text.get(self.at)?;
            self.at += 1;
            match kind {
                b'"' | b'\\' => bytes.push(kind),
                b'u' => {
                    self.expect("00")?;
                    let mut value = 0u32;
                    for _ in 0..2 {
                        value = value * 16 + (*self.text.get(self.at)? as char).to_digit(16)?;
                        self.at += 1;
                    }
                    if value > 127 {
                        return None;
                    }
                    bytes.push(value as u8);
                }
                _ => return None,
            }
        }
    }
}

/// The names of the types that a shape has already spelled out.
pub struct Shape {
    pub text: String,
    names: Vec<String>,
}

impl Shape {
    pub fn of<T: Keep>() -> String {
        let mut shape = Shape { text: String::new(), names: Vec::new() };
        T::shape(&mut shape);
        shape.text
    }

    /// Whether the type still has to be spelled out. A recursive type is, only once.
    pub fn is_new(&mut self, name: &str) -> bool {
        self.text.push_str(name);
        for known in self.names.iter() {
            if known.as_str() == name {
                return false;
            }
        }
        self.names.push(String::from(name));
        true
    }
}

pub trait Keep: Sized {
    fn save(&self, out: &mut Out);
    fn load(from: &mut In<'_>) -> Option<Self>;
    fn shape(out: &mut Shape);

    /// A value to fill in later, which a cycle of counted pointers needs.
    fn empty() -> Option<Self> {
        None
    }

    fn fill(&self, _from: &mut In<'_>) -> Option<()> {
        None
    }
}

/// A value that no answer to an LLM may show unless the user allows it.
#[derive(Clone, PartialEq, Debug)]
pub struct Private<T>(pub T);

impl<T: Keep> Keep for Private<T> {
    fn save(&self, out: &mut Out) {
        out.text.push_str("{\"private\":");
        self.0.save(out);
        out.text.push('}');
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.expect("{\"private\":")?;
        let value = T::load(from)?;
        from.expect("}")?;
        Some(Private(value))
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("private ");
        T::shape(out);
    }
}

macro_rules! unsigned {
    ($($ty:ident)*) => {$(
        impl Keep for $ty {
            fn save(&self, out: &mut Out) {
                out.text.push_str(&format!("{}", *self));
            }
            fn load(from: &mut In<'_>) -> Option<Self> {
                $ty::try_from(from.digits()?).ok()
            }
            fn shape(out: &mut Shape) {
                out.text.push_str(stringify!($ty));
            }
        }
    )*};
}
unsigned! { u8 u16 u32 u64 }

macro_rules! signed {
    ($($ty:ident)*) => {$(
        impl Keep for $ty {
            fn save(&self, out: &mut Out) {
                out.text.push_str(&format!("{}", *self));
            }
            fn load(from: &mut In<'_>) -> Option<Self> {
                let is_negative = from.has("-");
                let size = from.digits()? as i128;
                if is_negative && size == 0 {
                    return None;
                }
                $ty::try_from(if is_negative { -size } else { size }).ok()
            }
            fn shape(out: &mut Shape) {
                out.text.push_str(stringify!($ty));
            }
        }
    )*};
}
signed! { i8 i16 i32 i64 }

/// By its bits, so that a NaN and a negative zero come back as they were.
impl Keep for f64 {
    fn save(&self, out: &mut Out) {
        self.to_bits().save(out);
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        Some(f64::from_bits(u64::load(from)?))
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("f64");
    }
}

impl Keep for bool {
    fn save(&self, out: &mut Out) {
        out.text.push_str(if *self { "true" } else { "false" });
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        if from.has("true") {
            Some(true)
        } else {
            from.expect("false")?;
            Some(false)
        }
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("bool");
    }
}

impl Keep for String {
    fn save(&self, out: &mut Out) {
        out.string(self.as_str());
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.string()
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("text");
    }
}

impl Keep for () {
    fn save(&self, out: &mut Out) {
        out.text.push_str("[]");
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.expect("[]")
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("()");
    }
}

impl<A: Keep, B: Keep> Keep for (A, B) {
    fn save(&self, out: &mut Out) {
        out.text.push('[');
        self.0.save(out);
        out.text.push(',');
        self.1.save(out);
        out.text.push(']');
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.expect("[")?;
        let first = A::load(from)?;
        from.expect(",")?;
        let second = B::load(from)?;
        from.expect("]")?;
        Some((first, second))
    }
    fn shape(out: &mut Shape) {
        out.text.push('(');
        A::shape(out);
        out.text.push(',');
        B::shape(out);
        out.text.push(')');
    }
}

impl<T: Keep> Keep for Vec<T> {
    fn save(&self, out: &mut Out) {
        out.text.push('[');
        let mut is_first = true;
        for value in self.iter() {
            if !is_first {
                out.text.push(',');
            }
            is_first = false;
            value.save(out);
        }
        out.text.push(']');
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.expect("[")?;
        let mut all = Vec::new();
        if from.has("]") {
            return Some(all);
        }
        loop {
            all.push(T::load(from)?);
            if from.has("]") {
                return Some(all);
            }
            from.expect(",")?;
        }
    }
    fn shape(out: &mut Shape) {
        out.text.push('[');
        T::shape(out);
        out.text.push(']');
    }
}

/// `[]` or `[value]`, so that an option in an option stays one.
impl<T: Keep> Keep for Option<T> {
    fn save(&self, out: &mut Out) {
        out.text.push('[');
        if let Some(value) = self {
            value.save(out);
        }
        out.text.push(']');
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.expect("[")?;
        if from.has("]") {
            return Some(None);
        }
        let value = T::load(from)?;
        from.expect("]")?;
        Some(Some(value))
    }
    fn shape(out: &mut Shape) {
        out.text.push('?');
        T::shape(out);
    }
}

impl<T: Keep> Keep for Box<T> {
    fn save(&self, out: &mut Out) {
        T::save(&**self, out);
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        Some(Box::new(T::load(from)?))
    }
    fn shape(out: &mut Shape) {
        T::shape(out);
    }
}

impl<K: Keep + Ord, V: Keep> Keep for BTreeMap<K, V> {
    fn save(&self, out: &mut Out) {
        out.text.push('[');
        let mut is_first = true;
        for (key, value) in self.iter() {
            out.text.push_str(if is_first { "[" } else { ",[" });
            is_first = false;
            key.save(out);
            out.text.push(',');
            value.save(out);
            out.text.push(']');
        }
        out.text.push(']');
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        let mut map = BTreeMap::new();
        for (key, value) in Vec::<(K, V)>::load(from)? {
            if map.insert(key, value).is_some() {
                return None;
            }
        }
        Some(map)
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("map ");
        <(K, V)>::shape(out);
    }
}

impl<T: Keep + Copy> Keep for Cell<T> {
    fn save(&self, out: &mut Out) {
        self.get().save(out);
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        Some(Cell::new(T::load(from)?))
    }
    fn shape(out: &mut Shape) {
        T::shape(out);
    }
}

/// It needs `Default` for the value that stands in while a cycle is read.
impl<T: Keep + Default> Keep for RefCell<T> {
    fn save(&self, out: &mut Out) {
        match self.try_borrow() {
            Ok(value) => value.save(out),
            Err(_) => out.refuse(String::from("a RefCell is borrowed, so this isn't a safe point")),
        }
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        Some(RefCell::new(T::load(from)?))
    }
    fn shape(out: &mut Shape) {
        T::shape(out);
    }
    fn empty() -> Option<Self> {
        Some(RefCell::new(T::default()))
    }
    fn fill(&self, from: &mut In<'_>) -> Option<()> {
        let value = T::load(from)?;
        *self.borrow_mut() = value;
        Some(())
    }
}

/// Written where the walk first meets it, and by its number after that.
impl<T: Keep + Any> Keep for Rc<T> {
    fn save(&self, out: &mut Out) {
        let address = Rc::as_ptr(self) as usize;
        let mut id = 0;
        while id < out.met.len() {
            if out.met[id].address == address {
                out.met[id].times += 1;
                if out.met[id].is_open && T::empty().is_none() {
                    out.refuse(format!("value {} is in a cycle, and is no Rc<RefCell<T>>", id));
                }
                out.text.push_str(&format!("{{\"same\":{}}}", id));
                return;
            }
            id += 1;
        }
        out.met.push(Met { address, times: 1, owners: Rc::strong_count(self), is_open: true });
        out.text.push_str(&format!("{{\"id\":{},\"is\":", id));
        T::save(&**self, out);
        out.met[id].is_open = false;
        out.text.push('}');
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        if from.has("{\"same\":") {
            let id = from.digits()? as usize;
            from.expect("}")?;
            return Some(from.shared.get(id)?.downcast_ref::<Rc<T>>()?.clone());
        }
        from.expect("{\"id\":")?;
        if from.digits()? as usize != from.shared.len() {
            return None;
        }
        from.expect(",\"is\":")?;
        let made = match T::empty() {
            Some(empty) => {
                let made = Rc::new(empty);
                from.shared.push(Box::new(made.clone()));
                T::fill(&*made, from)?;
                made
            }
            None => {
                let id = from.shared.len();
                from.shared.push(Box::new(()));
                let made = Rc::new(T::load(from)?);
                from.shared[id] = Box::new(made.clone());
                made
            }
        };
        from.expect("}")?;
        Some(made)
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("shared ");
        T::shape(out);
    }
}

/// It must come after an owner of its value in the walk, or have none left.
impl<T: Keep + Any> Keep for Weak<T> {
    fn save(&self, out: &mut Out) {
        let Some(owner) = self.upgrade() else {
            out.text.push_str("{\"weak\":[]}");
            return;
        };
        let address = Rc::as_ptr(&owner) as usize;
        for (id, met) in out.met.iter().enumerate() {
            if met.address == address {
                out.text.push_str(&format!("{{\"weak\":[{}]}}", id));
                return;
            }
        }
        out.refuse(String::from("a Weak comes before each owner of its value"));
    }
    fn load(from: &mut In<'_>) -> Option<Self> {
        from.expect("{\"weak\":[")?;
        if from.has("]}") {
            return Some(Weak::new());
        }
        let id = from.digits()? as usize;
        from.expect("]}")?;
        Some(Rc::downgrade(from.shared.get(id)?.downcast_ref::<Rc<T>>()?))
    }
    fn shape(out: &mut Shape) {
        out.text.push_str("weak ");
        T::shape(out);
    }
}

pub fn save<T: Keep>(value: &T) -> Result<String, String> {
    let mut out = Out::new();
    value.save(&mut out);
    out.finish()
}

pub fn load<T: Keep>(text: &str) -> Result<T, String> {
    let mut from = In::new(text);
    match T::load(&mut from) {
        Some(value) if from.is_done() => Ok(value),
        _ => Err(format!("the state doesn't have this shape at byte {}", from.at())),
    }
}

#[macro_export]
#[macro_derive(attributes(keep))]
macro_rules! Keep {
    derive() ($vis:vis struct $name:ident { $($seen:vis $field:ident: $ty:ty),* $(,)? }) => {
        impl $crate::keep::Keep for $name {
            fn save(&self, out: &mut $crate::keep::Out) {
                out.text.push('{');
                let mut is_first = true;
                $(
                    if !is_first { out.text.push(','); }
                    is_first = false;
                    out.string(stringify!($field));
                    out.text.push(':');
                    $crate::keep::Keep::save(&self.$field, out);
                )*
                let _ = is_first;
                out.text.push('}');
            }
            fn load(from: &mut $crate::keep::In<'_>) -> Option<Self> {
                let mut before = "{\"";
                $(
                    from.expect(before)?;
                    before = ",\"";
                    from.expect(stringify!($field))?;
                    from.expect("\":")?;
                    let $field = <$ty as $crate::keep::Keep>::load(from)?;
                )*
                let _ = before;
                from.expect("}")?;
                Some($name { $($field),* })
            }
            fn shape(out: &mut $crate::keep::Shape) {
                if !out.is_new(stringify!($name)) { return; }
                out.text.push('{');
                $(
                    out.text.push_str(concat!(stringify!($field), ":"));
                    <$ty as $crate::keep::Keep>::shape(out);
                    out.text.push(';');
                )*
                out.text.push('}');
            }
        }
    };
    derive() ($vis:vis enum $name:ident { $($variant:ident $(($ty:ty))?),* $(,)? }) => {
        impl $crate::keep::Keep for $name {
            fn save(&self, out: &mut $crate::keep::Out) {
                $( $crate::keep_variant!(save self out $name $variant $($ty)?); )*
            }
            fn load(from: &mut $crate::keep::In<'_>) -> Option<Self> {
                $( $crate::keep_variant!(load from $name $variant $($ty)?); )*
                None
            }
            fn shape(out: &mut $crate::keep::Shape) {
                if !out.is_new(stringify!($name)) { return; }
                out.text.push('<');
                $(
                    out.text.push_str(stringify!($variant));
                    $( out.text.push(' '); <$ty as $crate::keep::Keep>::shape(out); )?
                    out.text.push('|');
                )*
                out.text.push('>');
            }
        }
    };
}

#[macro_export]
macro_rules! keep_variant {
    (save $self:ident $out:ident $name:ident $variant:ident) => {
        if let $name::$variant = $self {
            $out.text.push_str(concat!("{\"", stringify!($variant), "\":[]}"));
        }
    };
    (save $self:ident $out:ident $name:ident $variant:ident $ty:ty) => {
        if let $name::$variant(value) = $self {
            $out.text.push_str(concat!("{\"", stringify!($variant), "\":["));
            $crate::keep::Keep::save(value, $out);
            $out.text.push_str("]}");
        }
    };
    (load $from:ident $name:ident $variant:ident) => {
        if $from.has(concat!("{\"", stringify!($variant), "\":[]}")) {
            return Some($name::$variant);
        }
    };
    (load $from:ident $name:ident $variant:ident $ty:ty) => {
        if $from.has(concat!("{\"", stringify!($variant), "\":[")) {
            let value = <$ty as $crate::keep::Keep>::load($from)?;
            $from.expect("]}")?;
            return Some($name::$variant(value));
        }
    };
}
