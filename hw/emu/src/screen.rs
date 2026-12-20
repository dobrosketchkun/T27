//! The screen and the things that point at it: framebuffer, blitter,
//! keyboard, mouse.
//!
//! The guest paints into its own RAM and the framebuffer only says *where*, so
//! nothing here owns pixels. That keeps the ownership rule the rest of the
//! device layer already follows — the machine owns memory, devices ask.
//!
//! The blitter is not a convenience. Filling 1280×720 in guest code is about
//! 4.6M instructions a frame, roughly four frames a second on a plain
//! interpreter: not a slow screen but an unusable one. Every rectangle the
//! system ever fills or copies goes through here and costs nothing.

use crate::devices::Device;
use t27_core::isa::{self, pixel};
use t27_core::{field, wrap};

pub const DEFAULT_WIDTH: i64 = 1280;
pub const DEFAULT_HEIGHT: i64 = 720;

/// A pixel as the host wants it: three bytes, 0..255 each.
///
/// A channel is balanced, so it runs −364..+364 and black is the most negative
/// value rather than zero. Shifting by half the range is the whole conversion.
pub fn to_rgb(value: i64) -> (u8, u8, u8) {
    // Rounded, not truncated. 729 levels map onto 256 and back, and
    // truncating in both directions compounds into a visible off-by-one.
    let span = pixel::WHITE - pixel::BLACK;
    let channel = |lo: u32| {
        let level = field(value, lo, pixel::TRITS_PER_CHANNEL) - pixel::BLACK;
        ((level * 255 + span / 2) / span).clamp(0, 255) as u8
    };
    (
        channel(pixel::RED_LO),
        channel(pixel::GREEN_LO),
        channel(pixel::BLUE_LO),
    )
}

/// The same conversion, for a front end doing it a million times a frame.
///
/// `to_rgb` asks `field` for each channel, and `field` divides by a power of
/// three it is handed at run time -- a real division, ten of them a pixel, and
/// on a 1280x720 screen that was most of what the host did with its time. Here
/// every divisor is a literal, so the compiler turns each one into a multiply,
/// and the level-to-byte step is a table of 729 entries rather than a divide.
///
/// Packed as the front ends want it: `0x00RRGGBB`.
pub struct Palette {
    byte_of_level: [u8; 729],
}

impl Default for Palette {
    fn default() -> Self {
        Self::new()
    }
}

impl Palette {
    pub fn new() -> Self {
        let span = pixel::WHITE - pixel::BLACK;
        let mut byte_of_level = [0u8; 729];
        for (i, slot) in byte_of_level.iter_mut().enumerate() {
            let level = i as i64;
            *slot = ((level * 255 + span / 2) / span).clamp(0, 255) as u8;
        }
        Self { byte_of_level }
    }

    /// One pixel, from the two trytes the guest stored it as.
    #[inline]
    pub fn pack(&self, low: i16, high: i16) -> u32 {
        const CHANNEL: i32 = 729; // 3^6, one channel
        const HALF: i32 = (CHANNEL - 1) / 2;
        const TRYTE: i32 = 19_683; // 3^9

        // The trits of the pair are the trits of the two trytes side by side,
        // so no wrap is needed: nothing here can leave the 18-trit range.
        let value = low as i32 + high as i32 * TRYTE;

        // The low six trits of a balanced number are its centred remainder
        // modulo 3^6, and taking them away leaves an exact division.
        let mut blue = value % CHANNEL;
        if blue > HALF {
            blue -= CHANNEL;
        } else if blue < -HALF {
            blue += CHANNEL;
        }
        let rest = (value - blue) / CHANNEL;
        let mut green = rest % CHANNEL;
        if green > HALF {
            green -= CHANNEL;
        } else if green < -HALF {
            green += CHANNEL;
        }
        let red = (rest - green) / CHANNEL;

        let byte = |level: i32| {
            let at = (level + HALF).clamp(0, 728) as usize;
            self.byte_of_level[at] as u32
        };
        (byte(red) << 16) | (byte(green) << 8) | byte(blue)
    }
}

/// The inverse, for a host that wants to hand the guest a colour.
pub fn from_rgb(red: u8, green: u8, blue: u8) -> i64 {
    let span = pixel::WHITE - pixel::BLACK;
    let level = |v: u8| (v as i64 * span + 127) / 255 + pixel::BLACK;
    let mut word = 0;
    word = t27_core::with_field(word, pixel::RED_LO, pixel::TRITS_PER_CHANNEL, level(red));
    word = t27_core::with_field(word, pixel::GREEN_LO, pixel::TRITS_PER_CHANNEL, level(green));
    t27_core::with_field(word, pixel::BLUE_LO, pixel::TRITS_PER_CHANNEL, level(blue))
}

// ─── framebuffer ───────────────────────────────────────────────────────────

pub struct Framebuffer {
    pub width: i64,
    pub height: i64,
    pub base: i64,
    pub format: i64,
    /// Raised when the guest writes FLUSH; a front end clears it once it has
    /// presented what the guest painted.
    pub dirty: bool,
    /// Whether anything is actually showing it. Every machine has the device;
    /// only a front end with a window has a monitor plugged into it, and the
    /// guest has to be able to tell -- that is what decides whether the system
    /// comes up on the screen or on the serial line.
    pub attached: bool,
}

impl Framebuffer {
    pub fn new(width: i64, height: i64) -> Self {
        Self {
            width,
            height,
            base: 0,
            format: 0,
            dirty: false,
            attached: false,
        }
    }

    pub fn trytes(&self) -> i64 {
        self.width * self.height * pixel::TRYTES_PER_PIXEL
    }
}

impl Device for Framebuffer {
    fn slot(&self) -> i64 {
        5
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.width),
            1 => Some(self.height),
            2 => Some(self.base),
            3 => Some(self.format),
            4 => Some(pixel::TRYTES_PER_PIXEL),
            6 => Some(self.attached as i64),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            2 => self.base = value,
            3 => self.format = value,
            5 => self.dirty = true,
            _ => return None,
        }
        Some(())
    }

    fn save(&self) -> Vec<i64> {
        vec![
            self.width,
            self.height,
            self.base,
            self.format,
            self.attached as i64,
        ]
    }

    fn load(&mut self, state: &[i64]) {
        if state.len() >= 4 {
            self.width = state[0];
            self.height = state[1];
            self.base = state[2];
            self.format = state[3];
            if state.len() >= 5 {
                self.attached = state[4] != 0;
            }
            self.dirty = true;
        }
    }
}

// ─── blitter ───────────────────────────────────────────────────────────────

/// What the blitter wants done, once the guest writes OP.
pub struct BlitRequest {
    pub destination: i64,
    pub source: i64,
    pub width: i64,
    pub height: i64,
    pub destination_stride: i64,
    pub source_stride: i64,
    pub value: i64,
    pub key: i64,
    pub keyed: bool,
    /// `true` fills with `value`, `false` copies from `source`.
    pub fill: bool,
    /// Source consists of VALUE word-sized pixels per row.
    pub upload: bool,
}

#[derive(Default)]
pub struct Blitter {
    destination: i64,
    source: i64,
    width: i64,
    height: i64,
    destination_stride: i64,
    source_stride: i64,
    value: i64,
    key: i64,
    keyed: bool,
    pending: Option<BlitRequest>,
}

impl Blitter {
    pub fn take_request(&mut self) -> Option<BlitRequest> {
        self.pending.take()
    }
}

impl Device for Blitter {
    fn slot(&self) -> i64 {
        6
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.destination),
            1 => Some(self.source),
            2 => Some(self.width),
            3 => Some(self.height),
            4 => Some(self.destination_stride),
            5 => Some(self.source_stride),
            6 => Some(self.value),
            7 => Some(self.key),
            8 => Some(self.keyed as i64),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            0 => self.destination = value,
            1 => self.source = value,
            2 => self.width = value,
            3 => self.height = value,
            4 => self.destination_stride = value,
            5 => self.source_stride = value,
            6 => self.value = value,
            7 => self.key = value,
            8 => self.keyed = value == 1,
            9 => {
                // The sign picks the operation, as it does for the block
                // device's COMMAND and for SHF's amount.
                if value != 0 && self.width > 0 && self.height > 0 && (value != 2 || self.value > 0) {
                    self.pending = Some(BlitRequest {
                        destination: self.destination,
                        source: self.source,
                        width: self.width,
                        height: self.height,
                        destination_stride: self.destination_stride,
                        source_stride: self.source_stride,
                        value: self.value,
                        key: self.key,
                        keyed: self.keyed && value != 2,
                        fill: value < 0,
                        upload: value == 2,
                    });
                }
            }
            _ => return None,
        }
        Some(())
    }

    fn take_blit(&mut self) -> Option<BlitRequest> {
        self.pending.take()
    }
}

// ─── keyboard ──────────────────────────────────────────────────────────────

/// Modifier trits, as the guest reads them.
pub const SHIFT: u32 = 0;
pub const CONTROL: u32 = 1;
pub const ALT: u32 = 2;

#[derive(Default)]
pub struct Keyboard {
    events: std::collections::VecDeque<(i64, i64, i64)>,
    modifiers: i64,
    event_modifiers: i64,
    event_action: i64,
    irq_enable: bool,
}

impl Keyboard {
    /// A key with a character of its own.
    pub fn push_char(&mut self, c: char) {
        self.push_input(c as i64, 0);
    }

    /// A key without one — arrows, function keys. Codes are negative, so the
    /// sign trit separates the two kinds and no character has to be stolen.
    pub fn push_key(&mut self, code: i64) {
        self.push_input(code, 0);
    }

    /// Presses are lossless; auto-repeat represents a held state, not a backlog.
    pub fn push_input(&mut self, code: i64, action: i64) {
        if !(-1..=1).contains(&action) || code == 0 { return; }
        if action < 0 {
            self.events.retain(|event| event.2 != 1);
        } else if action == 1 && self.events.iter().any(|event| event.2 == 1) {
            return;
        }
        self.events.push_back((code, self.modifiers, action));
    }

    pub fn cancel_repeats(&mut self) {
        self.push_input(t27_core::isa::key::ESCAPE, -1);
    }

    pub fn set_modifier(&mut self, trit: u32, held: bool) {
        self.modifiers = t27_core::with_field(self.modifiers, trit, 1, held as i64);
    }

    pub fn pending(&self) -> usize {
        self.events.len()
    }
}

impl Device for Keyboard {
    fn slot(&self) -> i64 {
        7
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(match self.events.pop_front() {
                Some((key, modifiers, action)) => { self.event_modifiers = modifiers; self.event_action = action; key }
                None => 0,
            }),
            1 => Some(!self.events.is_empty() as i64),
            2 => Some(self.event_modifiers),
            3 => Some(self.irq_enable as i64),
            5 => Some(self.event_action),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            3 => self.irq_enable = value == 1,
            4 => {}
            _ => return None,
        }
        Some(())
    }

    fn asserting(&self) -> bool {
        self.irq_enable && !self.events.is_empty()
    }
}

// ─── mouse ─────────────────────────────────────────────────────────────────

#[derive(Default)]
pub struct Mouse {
    origin: Option<(i64, i64)>,
    motion: (i64, i64),
    pub x: i64,
    pub y: i64,
    buttons: i64,
    /// What the guest has not looked at yet. A polled mouse says where it is
    /// *now*, which is fine until the guest is slow: a program redrawing for
    /// a tenth of a second missed the button coming up and going down again
    /// altogether, and its drag ran on after the hand had let go. So samples
    /// queue, as the keyboard's keys do, and the guest takes them in order.
    ///
    /// Motion merges into the newest sample when the buttons match, so a long
    /// drag is one entry however far behind the guest gets. A press or a
    /// release always starts a new one, and none is ever lost.
    waiting: std::collections::VecDeque<(i64, i64, i64, i64)>,
    /// Whether the newest waiting sample is motion, and what the buttons were
    /// when it was made.
    newest_is_motion: bool,
    sampled: i64,
    /// Notches turned and not yet read. Accumulated rather than latched: a
    /// wheel spun quickly produces several before anything looks, and losing
    /// all but the last would make a long list scroll like a short one.
    wheel: i64,
    moved: bool,
    irq_enable: bool,
}

/// How many samples are kept. Motion is compressed, so this only ever fills
/// with button transitions -- a hundred and twenty-eight of those is somebody
/// hammering a mouse at a program that has stopped listening.
const MOUSE_SAMPLES: usize = 128;

impl Mouse {
    pub fn relative(&self) -> bool { self.origin.is_some() }

    pub fn move_by(&mut self, dx: i64, dy: i64) {
        if self.relative() {
            self.motion.0 += dx;
            self.motion.1 += dy;
            self.move_to(self.motion.0, self.motion.1);
        }
    }

    fn set_relative(&mut self, enabled: bool) {
        if enabled == self.relative() { return; }
        // Never replay coordinates from the other coordinate system.
        self.waiting.clear();
        self.newest_is_motion = false;
        self.motion = (0, 0);
        if enabled {
            self.origin = Some((self.x, self.y));
            (self.x, self.y) = (0, 0);
        } else if let Some(pos) = self.origin.take() {
            (self.x, self.y) = pos;
        }
    }

    fn remember(&mut self, x: i64, y: i64, buttons: i64, wheel: i64) {
        // Motion may take the place of motion, because only the newest of it
        // matters. A press, a release or a notch replaces nothing and is
        // replaced by nothing: each is something that happened, and where it
        // happened is part of it -- a drop lands where the button came up, not
        // where the hand drifted to afterwards.
        let motion = wheel == 0 && buttons == self.sampled;
        if motion && self.newest_is_motion && !self.waiting.is_empty() {
            if let Some(last) = self.waiting.back_mut() {
                last.0 = x;
                last.1 = y;
                return;
            }
        }
        if self.waiting.len() >= MOUSE_SAMPLES {
            self.waiting.pop_front();
        }
        self.waiting.push_back((x, y, buttons, wheel));
        self.newest_is_motion = motion;
        self.sampled = buttons;
    }

    pub fn move_to(&mut self, x: i64, y: i64) {
        if (x, y) != (self.x, self.y) {
            self.x = x;
            self.y = y;
            self.moved = true;
            self.remember(x, y, self.buttons, 0);
        }
    }

    pub fn turn_wheel(&mut self, notches: i64) {
        if notches != 0 {
            self.wheel += notches;
            self.moved = true;
            let (x, y, buttons) = (self.x, self.y, self.buttons);
            self.remember(x, y, buttons, notches);
        }
    }

    pub fn set_button(&mut self, trit: u32, down: bool) {
        let now = t27_core::with_field(self.buttons, trit, 1, down as i64);
        if now != self.buttons {
            self.buttons = now;
            self.moved = true;
            let (x, y) = (self.x, self.y);
            self.remember(x, y, now, 0);
        }
    }

    /// The oldest sample, into the registers the guest reads. `false` once
    /// there are none left, with the registers holding the newest state --
    /// which is what a guest that only ever polls will see.
    fn take_sample(&mut self) -> bool {
        match self.waiting.pop_front() {
            Some((x, y, buttons, wheel)) => {
                self.x = x;
                self.y = y;
                self.buttons = buttons;
                self.wheel = wheel;
                true
            }
            None => false,
        }
    }
}

impl Device for Mouse {
    fn slot(&self) -> i64 {
        8
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.x),
            1 => Some(self.y),
            2 => Some(self.buttons),
            3 => {
                // Reading clears it, so a poll loop sees each change once.
                let moved = self.moved;
                self.moved = false;
                Some(moved as i64)
            }
            6 => {
                // Also cleared by reading, and for the same reason: a notch
                // reported twice would scroll twice.
                let turned = self.wheel;
                self.wheel = 0;
                Some(turned)
            }
            4 => Some(self.irq_enable as i64),
            7 => Some(self.take_sample() as i64),
            8 => Some(self.relative() as i64),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            4 => self.irq_enable = value == 1,
            5 => self.moved = false,
            8 => self.set_relative(value == 1),
            _ => return None,
        }
        Some(())
    }

    fn asserting(&self) -> bool {
        self.irq_enable && self.moved
    }
}

#[test]
fn relative_mouse_coalesces_motion_without_losing_clicks_or_desktop_position() {
    let mut mouse = Mouse::default();
    mouse.move_to(73, 96);
    mouse.set_relative(true);
    mouse.move_by(-10, 40);
    mouse.move_by(-900, -12);
    mouse.set_button(0, true);
    mouse.move_by(5, 0);
    assert!(mouse.take_sample());
    assert_eq!((mouse.x, mouse.y, mouse.buttons), (-910, 28, 0));
    assert!(mouse.take_sample());
    assert_eq!((mouse.x, mouse.y, mouse.buttons), (-910, 28, 1));
    assert!(mouse.take_sample());
    assert_eq!(mouse.x, -905);
    mouse.set_relative(false);
    assert_eq!((mouse.x, mouse.y), (73, 96));
    assert!(!mouse.take_sample());
}

/// One pixel's worth of trytes, packed the way memory holds them.
pub fn pixel_trytes(value: i64) -> [i16; 2] {
    // Arithmetic, not a trit vector: the blitter calls this once a pixel, and
    // filling the screen is nearly a million of them.
    let modulus = t27_core::POW3[isa::TRITS_PER_TRYTE as usize];
    let half = (modulus - 1) / 2;
    let mut rest = t27_core::wrap(value, isa::TRITS_PER_TRYTE as u32 * 2);
    let mut out = [0i16; 2];
    for slot in out.iter_mut() {
        let mut tryte = rest % modulus;
        if tryte > half {
            tryte -= modulus;
        } else if tryte < -half {
            tryte += modulus;
        }
        *slot = tryte as i16;
        rest = (rest - tryte) / modulus;
    }
    out
}

/// The value a pair of trytes represents.
pub fn pixel_value(low: i16, high: i16) -> i64 {
    wrap(
        low as i64 + high as i64 * t27_core::POW3[isa::TRITS_PER_TRYTE as usize],
        isa::TRITS_PER_TRYTE * 2,
    )
}
