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

/// A picture, which the page draws as it is. It fills the page.
#[cfg_attr(feature = "dev", track_caller)]
pub fn canvas(id: &str, drawing: Drawing) -> Element {
    element("canvas", id, &drawing.finish(), "", Vec::new())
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

/// Shapes for a canvas, the first one at the back. The picture is 1920 x 1080, and all lengths are in
/// sixteenths of its pixels, from the top left corner. A colour is 0xRRGGBB, and strength goes from 0 to 255.
pub struct Drawing {
    text: Vec<u8>,
    /// What isn't in `text` yet. An array is quick to write to, and a picture has 20,000 numbers.
    block: [u8; 512],
    used: usize,
}

impl Drawing {
    pub fn new() -> Drawing {
        Drawing { text: Vec::new(), block: [0; 512], used: 0 }
    }

    fn finish(mut self) -> String {
        self.flush();
        String::from_utf8(self.text).unwrap_or_default()
    }

    fn flush(&mut self) {
        self.text.extend_from_slice(&self.block[..self.used]);
        self.used = 0;
    }

    fn byte(&mut self, byte: u8) {
        if self.used == 512 {
            self.flush();
        }
        self.block[self.used] = byte;
        self.used += 1;
    }

    fn number(&mut self, value: i32) {
        if self.used > 500 {
            self.flush();
        }
        let mut left = value as i64;
        if left < 0 {
            self.block[self.used] = b'-';
            self.used += 1;
            left = -left;
        }
        let (mut end, mut above) = (self.used + 1, 10);
        while above <= left {
            above *= 10;
            end += 1;
        }
        self.block[end] = b' ';
        self.used = end + 1;
        while end > 0 {
            end -= 1;
            self.block[end] = b'0' + (left % 10) as u8;
            left /= 10;
            if left == 0 {
                break;
            }
        }
    }

    fn begin(&mut self, kind: char, colour: u32, strength: i32) {
        self.byte(kind as u8);
        self.number(colour as i32);
        self.number(strength);
    }

    fn places(&mut self, points: &[(i32, i32)]) {
        for (x, y) in points.iter() {
            self.number(*x);
            self.number(*y);
        }
        self.byte(b';');
    }

    /// The whole width from `top` to `bottom`, going evenly through the colours.
    pub fn band(&mut self, top: i32, bottom: i32, colours: &[u32]) {
        self.byte(b'B');
        self.number(top);
        self.number(bottom);
        for colour in colours.iter() {
            self.number(*colour as i32);
        }
        self.byte(b';');
    }

    /// A filled shape with these corners.
    pub fn shape(&mut self, points: &[(i32, i32)], colour: u32, strength: i32) {
        self.begin('S', colour, strength);
        self.places(points);
    }

    /// A soft light that is added to what is behind it, `wide` and `high` from its middle to where it ends.
    pub fn glow(&mut self, at: (i32, i32), wide: i32, high: i32, colour: u32, strength: i32) {
        self.begin('G', colour, strength);
        self.places(&[at, (wide, high)]);
    }

    /// A line of light. It's strongest and `wide` at the first point, and nothing at the last.
    pub fn streak(&mut self, points: &[(i32, i32)], wide: i32, colour: u32, strength: i32) {
        self.begin('L', colour, strength);
        self.number(wide);
        self.places(points);
    }

    /// Words that start at a point, on a line with that height of letters.
    pub fn words(&mut self, at: (i32, i32), high: i32, words: &str, colour: u32, strength: i32) {
        self.begin('W', colour, strength);
        self.number(high);
        self.number(at.0);
        self.number(at.1);
        self.flush();
        self.text.extend_from_slice(words.as_bytes());
        self.byte(b';');
    }
}
