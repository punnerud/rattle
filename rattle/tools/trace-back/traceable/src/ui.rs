// SPDX-License-Identifier: Apache-2.0
//! A user interface as a tree of elements.
//!
//! With the feature `dev`, each element has the place of the call that made it, from the compiler,
//! and the return addresses on the stack at that moment. Without it, no field, argument or
//! instruction of that is compiled.
use crate::keep::Out;

#[cfg(feature = "dev")]
mod mark {
    use std::panic::Location;
    use std::sync::atomic::{AtomicU64, Ordering};

    unsafe extern "C" {
        safe fn trace_back_frames(out: &mut [u64; 24]);
    }

    static MADE: AtomicU64 = AtomicU64::new(0);

    pub struct Mark {
        pub place: String,
        pub frames: [u64; 24],
        /// Its number among the elements that this view made.
        pub made: u64,
    }

    pub fn restart() {
        MADE.store(0, Ordering::SeqCst);
    }

    #[track_caller]
    pub fn mark() -> Mark {
        let mut frames = [0u64; 24];
        trace_back_frames(&mut frames);
        let made = MADE.fetch_add(1, Ordering::SeqCst);
        Mark { place: format!("{}", Location::caller()), frames, made }
    }
}

pub struct Element {
    kind: &'static str,
    id: String,
    text: String,
    action: String,
    children: Vec<Element>,
    #[cfg(feature = "dev")]
    mark: mark::Mark,
}

pub fn restart() {
    #[cfg(feature = "dev")]
    mark::restart();
}

#[cfg_attr(feature = "dev", track_caller)]
fn element(kind: &'static str, id: &str, text: &str, action: &str, children: Vec<Element>) -> Element {
    Element {
        kind,
        id: String::from(id),
        text: String::from(text),
        action: String::from(action),
        children,
        #[cfg(feature = "dev")]
        mark: mark::mark(),
    }
}

#[cfg_attr(feature = "dev", track_caller)]
pub fn text(id: &str, text: &str) -> Element {
    element("text", id, text, "", Vec::new())
}

#[cfg_attr(feature = "dev", track_caller)]
pub fn title(id: &str, text: &str) -> Element {
    element("title", id, text, "", Vec::new())
}

#[cfg_attr(feature = "dev", track_caller)]
pub fn button(id: &str, text: &str, action: &str) -> Element {
    element("button", id, text, action, Vec::new())
}

/// A field whose new text is the argument of `action`.
#[cfg_attr(feature = "dev", track_caller)]
pub fn input(id: &str, text: &str, action: &str) -> Element {
    element("input", id, text, action, Vec::new())
}

#[cfg_attr(feature = "dev", track_caller)]
pub fn row(id: &str, children: Vec<Element>) -> Element {
    element("row", id, "", "", children)
}

#[cfg_attr(feature = "dev", track_caller)]
pub fn column(id: &str, children: Vec<Element>) -> Element {
    element("column", id, "", "", children)
}

impl Element {
    pub fn write(&self, out: &mut Out) {
        out.text.push_str("{\"kind\":");
        out.string(self.kind);
        out.text.push_str(",\"id\":");
        out.string(self.id.as_str());
        out.text.push_str(",\"text\":");
        out.string(self.text.as_str());
        out.text.push_str(",\"action\":");
        out.string(self.action.as_str());
        #[cfg(feature = "dev")]
        {
            out.text.push_str(",\"place\":");
            out.string(self.mark.place.as_str());
            out.text.push_str(&format!(",\"made\":{},\"frames\":[", self.mark.made));
            let mut is_first = true;
            for frame in self.mark.frames.iter() {
                if *frame != 0 {
                    out.text.push_str(&format!("{}{}", if is_first { "" } else { "," }, *frame));
                    is_first = false;
                }
            }
            out.text.push(']');
        }
        out.text.push_str(",\"children\":[");
        let mut is_first = true;
        for child in self.children.iter() {
            if !is_first {
                out.text.push(',');
            }
            is_first = false;
            child.write(out);
        }
        out.text.push_str("]}");
    }
}
