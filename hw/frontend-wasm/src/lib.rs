//! The T27 in a browser tab.
//!
//! Owed since E0: `ROADMAP.md` said the WASM build would stay green from the
//! first epoch and it was never built at all. This is that debt, paid in E5.
//!
//! Raw `extern "C"` exports rather than wasm-bindgen, so building it is
//! `cargo build --target wasm32-unknown-unknown` and nothing else — no
//! generator, no npm, no second toolchain to keep working. The host writes
//! bytes into memory this module allocates and calls in; there is no magic on
//! either side, which also means the same interface runs under Node, and the
//! test suite uses that rather than trusting that it compiled.

use t27_core::isa;
use t27_emu::screen::{self, Framebuffer, Keyboard, Mouse};
use t27_emu::{Block, BufferConsole, Machine};

/// Everything one emulated machine needs on this side of the boundary.
pub struct Instance {
    machine: Machine,
    console: BufferConsole,
    /// Three bytes a pixel, refilled by `t27_frame`.
    frame: Vec<u8>,
    /// UTF-8 the guest has printed, waiting to be collected.
    pending: Vec<u8>,
}

impl Instance {
    fn new(ram_trytes: usize) -> Self {
        let console = BufferConsole::new();
        let machine = Machine::standard(ram_trytes, Box::new(console.clone()), Block::empty());
        Self {
            machine,
            console,
            frame: Vec::new(),
            pending: Vec::new(),
        }
    }
}

fn trytes_from(bytes: &[u8]) -> Vec<i16> {
    bytes
        .chunks_exact(2)
        .map(|pair| i16::from_le_bytes([pair[0], pair[1]]))
        .collect()
}

/// # Safety
/// `pointer` must be one this module returned from `t27_create`.
unsafe fn instance<'a>(pointer: *mut Instance) -> &'a mut Instance {
    unsafe { &mut *pointer }
}

// ─── memory the host writes into ───────────────────────────────────────────

#[unsafe(no_mangle)]
pub extern "C" fn t27_alloc(length: usize) -> *mut u8 {
    let mut buffer = Vec::<u8>::with_capacity(length);
    let pointer = buffer.as_mut_ptr();
    std::mem::forget(buffer);
    pointer
}

/// # Safety
/// `pointer` and `length` must come from a matching `t27_alloc`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_free(pointer: *mut u8, length: usize) {
    if !pointer.is_null() {
        drop(unsafe { Vec::from_raw_parts(pointer, 0, length) });
    }
}

// ─── the machine ───────────────────────────────────────────────────────────

#[unsafe(no_mangle)]
pub extern "C" fn t27_create(ram_trytes: usize) -> *mut Instance {
    Box::into_raw(Box::new(Instance::new(ram_trytes)))
}

/// # Safety
/// `pointer` must come from `t27_create`, and is invalid afterwards.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_destroy(pointer: *mut Instance) {
    if !pointer.is_null() {
        drop(unsafe { Box::from_raw(pointer) });
    }
}

/// # Safety
/// `data` must point at `length` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_load_rom(
    pointer: *mut Instance,
    data: *const u8,
    length: usize,
) -> i32 {
    let instance = unsafe { instance(pointer) };
    let image = trytes_from(unsafe { std::slice::from_raw_parts(data, length) });
    match instance.machine.load(&image, isa::format::ROM_BASE as usize) {
        Ok(()) => {
            instance.machine.pc = isa::format::ROM_BASE;
            0
        }
        Err(_) => -1,
    }
}

/// # Safety
/// `data` must point at `length` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_attach_disk(pointer: *mut Instance, data: *const u8, length: usize) {
    let instance = unsafe { instance(pointer) };
    let image = trytes_from(unsafe { std::slice::from_raw_parts(data, length) });
    instance
        .machine
        .attach(Box::new(Block::new(image, isa::format::SECTOR_TRYTES)));
}

/// Run up to `steps` more instructions.
///
/// 0 still running, 1 halted, -1 faulted. A step limit is not a fault — it is
/// this call's budget running out, which is how a browser keeps its frame.
///
/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_run(pointer: *mut Instance, steps: u64) -> i32 {
    let instance = unsafe { instance(pointer) };
    let budget = instance.machine.steps + steps;
    let outcome = instance.machine.run(budget);
    let text = instance.console.take();
    instance.pending.extend_from_slice(text.as_bytes());

    match outcome {
        Ok(()) => 1,
        Err(t27_emu::Fault::StepLimit { .. }) => 0,
        Err(_) => -1,
    }
}

/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_halted(pointer: *mut Instance) -> i32 {
    unsafe { instance(pointer) }.machine.halted as i32
}

/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_steps(pointer: *mut Instance) -> u64 {
    unsafe { instance(pointer) }.machine.steps
}

// ─── the screen ────────────────────────────────────────────────────────────

/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_width(pointer: *mut Instance) -> u32 {
    unsafe { instance(pointer) }
        .machine
        .device_as::<Framebuffer>(5)
        .map_or(0, |fb| fb.width as u32)
}

/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_height(pointer: *mut Instance) -> u32 {
    unsafe { instance(pointer) }
        .machine
        .device_as::<Framebuffer>(5)
        .map_or(0, |fb| fb.height as u32)
}

/// Fill the frame buffer from what the guest painted, and return a pointer to
/// it. Three bytes a pixel. Null if the guest has not turned the screen on, so
/// a blank canvas is distinguishable from a broken one.
///
/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_frame(pointer: *mut Instance) -> *const u8 {
    let instance = unsafe { instance(pointer) };
    let (base, format, width, height) = match instance.machine.device_as::<Framebuffer>(5) {
        Some(fb) => {
            fb.dirty = false;
            (fb.base, fb.format, fb.width, fb.height)
        }
        None => return std::ptr::null(),
    };
    if format != 1 || base == 0 {
        return std::ptr::null();
    }

    instance.frame.resize((width * height * 3) as usize, 0);
    let per_pixel = isa::pixel::TRYTES_PER_PIXEL;
    for y in 0..height {
        for x in 0..width {
            let at = base + (y * width + x) * per_pixel;
            let low = instance.machine.read_tryte(at).unwrap_or(0) as i16;
            let high = instance.machine.read_tryte(at + 1).unwrap_or(0) as i16;
            let (r, g, b) = screen::to_rgb(screen::pixel_value(low, high));
            let out = ((y * width + x) * 3) as usize;
            instance.frame[out] = r;
            instance.frame[out + 1] = g;
            instance.frame[out + 2] = b;
        }
    }
    instance.frame.as_ptr()
}

/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_dirty(pointer: *mut Instance) -> i32 {
    unsafe { instance(pointer) }
        .machine
        .device_as::<Framebuffer>(5)
        .is_some_and(|fb| fb.dirty) as i32
}

// ─── input and output ──────────────────────────────────────────────────────

/// A key with a character of its own, or a negative code from `spec/` for one
/// without.
///
/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_key(pointer: *mut Instance, code: i64, action: i64) {
    if let Some(keyboard) = unsafe { instance(pointer) }.machine.device_as::<Keyboard>(7) {
        keyboard.push_input(code, action);
    }
}

/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_mouse(pointer: *mut Instance, x: i64, y: i64, buttons: i64) {
    if let Some(mouse) = unsafe { instance(pointer) }.machine.device_as::<Mouse>(8) {
        mouse.move_to(x, y);
        for trit in 0..3u32 {
            mouse.set_button(trit, t27_core::field(buttons, trit, 1) == 1);
        }
    }
}

/// How many bytes of console output are waiting.
///
/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_console_len(pointer: *mut Instance) -> usize {
    unsafe { instance(pointer) }.pending.len()
}

/// Copy the waiting console output out, and clear it. Returns how much was
/// written.
///
/// # Safety
/// `pointer` must come from `t27_create`; `out` must accept `max` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_console_take(
    pointer: *mut Instance,
    out: *mut u8,
    max: usize,
) -> usize {
    let instance = unsafe { instance(pointer) };
    let length = instance.pending.len().min(max);
    unsafe { std::ptr::copy_nonoverlapping(instance.pending.as_ptr(), out, length) };
    instance.pending.drain(..length);
    length
}

/// Feed a character to the guest's serial console, for a page with no screen.
///
/// # Safety
/// `pointer` must come from `t27_create`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn t27_console_feed(pointer: *mut Instance, scalar: u32) {
    if let Some(c) = char::from_u32(scalar) {
        unsafe { instance(pointer) }.console.feed(&c.to_string());
    }
}
