//! T27 in a window.
//!
//! The guest paints into its own RAM and writes FLUSH; this reads what is
//! there and puts it on screen. Nothing here draws anything — if the window is
//! blank, the guest painted nothing, which is the honest answer and the one
//! `CLAUDE.md` insists on.
//!
//! `--screenshot` writes what was presented to a PPM, so what the window shows
//! can be checked by something other than a person looking at it.

use std::num::NonZeroU32;
use std::rc::Rc;

use t27_core::isa;
use t27_emu::screen::{self, Framebuffer, Keyboard, Mouse};
use t27_emu::{Block, DEFAULT_RAM_TRYTES, Machine, NullConsole};
use winit::application::ApplicationHandler;
use winit::event::{ElementState, MouseButton, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::keyboard::{Key, NamedKey};
use winit::window::{Window, WindowId};

const USAGE: &str = "\
usage: t27-gui [options]

    --rom <file>          boot ROM, loaded at address 0 and started there
    --disk <file>         .timg attached to the block device
    --load <file>         load a flat image at 0 and start there, no ROM
    --ram <trytes>        RAM size (default 3^16 = 43046721)
    --steps <n>           instructions to run between frames (default 2000000)
    --frames <n>          quit after this many presented frames
    --screenshot <file>   write the last presented frame as a PPM and quit
    --restore <file>      start from a snapshot taken by any front end
";

#[derive(Default)]
struct Options {
    rom: Option<String>,
    disk: Option<String>,
    load: Option<String>,
    ram: Option<usize>,
    steps: Option<u64>,
    frames: Option<u64>,
    screenshot: Option<String>,
    restore: Option<String>,
}

fn parse_options() -> Result<Options, String> {
    let mut options = Options::default();
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let mut value = |flag: &str| -> Result<String, String> {
            args.next().ok_or_else(|| format!("{flag} needs a value"))
        };
        match arg.as_str() {
            "-h" | "--help" => {
                print!("{USAGE}");
                std::process::exit(0);
            }
            "--rom" => options.rom = Some(value("--rom")?),
            "--disk" => options.disk = Some(value("--disk")?),
            "--load" => options.load = Some(value("--load")?),
            "--screenshot" => options.screenshot = Some(value("--screenshot")?),
            "--restore" => options.restore = Some(value("--restore")?),
            "--ram" => options.ram = Some(parse(value("--ram")?, "--ram")?),
            "--steps" => options.steps = Some(parse(value("--steps")?, "--steps")?),
            "--frames" => options.frames = Some(parse(value("--frames")?, "--frames")?),
            other => return Err(format!("unknown option {other}")),
        }
    }
    Ok(options)
}

fn parse<T: std::str::FromStr>(text: String, flag: &str) -> Result<T, String> {
    text.parse().map_err(|_| format!("{flag} needs a number"))
}

fn read_trytes(path: &str) -> Result<Vec<i16>, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))?;
    if bytes.len() % 2 != 0 {
        return Err(format!("{path} has an odd byte count, so it is not trytes"));
    }
    Ok(bytes
        .chunks_exact(2)
        .map(|pair| i16::from_le_bytes([pair[0], pair[1]]))
        .collect())
}

struct App {
    machine: Machine,
    window: Option<Rc<Window>>,
    surface: Option<softbuffer::Surface<Rc<Window>, Rc<Window>>>,
    pixels: Vec<u32>,
    width: u32,
    height: u32,
    steps_per_frame: u64,
    frames: u64,
    frame_limit: Option<u64>,
    screenshot: Option<String>,
    stopped: bool,
}

impl App {
    /// Copy what the guest painted into the host's buffer.
    ///
    /// Returns false if the guest has not turned the screen on, so a blank
    /// window is distinguishable from a broken one.
    fn capture(&mut self) -> bool {
        let (base, format) = match self.machine.device_as::<Framebuffer>(5) {
            Some(fb) => {
                fb.dirty = false;
                (fb.base, fb.format)
            }
            None => return false,
        };
        if format != 1 || base == 0 {
            return false;
        }
        let per_pixel = isa::pixel::TRYTES_PER_PIXEL;
        for y in 0..self.height as i64 {
            for x in 0..self.width as i64 {
                let at = base + (y * self.width as i64 + x) * per_pixel;
                let low = self.machine.read_tryte(at).unwrap_or(0) as i16;
                let high = self.machine.read_tryte(at + 1).unwrap_or(0) as i16;
                let (r, g, b) = screen::to_rgb(screen::pixel_value(low, high));
                self.pixels[(y * self.width as i64 + x) as usize] =
                    ((r as u32) << 16) | ((g as u32) << 8) | b as u32;
            }
        }
        true
    }

    fn present(&mut self) {
        if let Some(surface) = &mut self.surface
            && let Ok(mut buffer) = surface.buffer_mut()
        {
            buffer.copy_from_slice(&self.pixels);
            let _ = buffer.present();
        }
        self.frames += 1;
    }

    fn write_screenshot(&self, path: &str) -> std::io::Result<()> {
        use std::io::Write;
        let mut out = std::io::BufWriter::new(std::fs::File::create(path)?);
        write!(out, "P6\n{} {}\n255\n", self.width, self.height)?;
        for value in &self.pixels {
            out.write_all(&[(value >> 16) as u8, (value >> 8) as u8, *value as u8])?;
        }
        Ok(())
    }

    fn finish(&mut self, event_loop: &ActiveEventLoop) {
        if let Some(path) = self.screenshot.clone()
            && let Err(error) = self.write_screenshot(&path)
        {
            eprintln!("t27-gui: cannot write {path}: {error}");
        }
        event_loop.exit();
    }
}

impl ApplicationHandler for App {
    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        let attributes = Window::default_attributes()
            .with_title(format!("T27 {}", isa::ISA_VERSION))
            .with_inner_size(winit::dpi::LogicalSize::new(self.width, self.height));
        let window = Rc::new(
            event_loop
                .create_window(attributes)
                .expect("a window is the whole point"),
        );
        let context = softbuffer::Context::new(window.clone()).expect("softbuffer context");
        let mut surface =
            softbuffer::Surface::new(&context, window.clone()).expect("softbuffer surface");
        let _ = surface.resize(
            NonZeroU32::new(self.width).unwrap(),
            NonZeroU32::new(self.height).unwrap(),
        );
        self.surface = Some(surface);
        self.window = Some(window);
    }

    fn window_event(&mut self, event_loop: &ActiveEventLoop, _id: WindowId, event: WindowEvent) {
        match event {
            WindowEvent::CloseRequested => self.finish(event_loop),

            WindowEvent::KeyboardInput { event, .. } => {
                if event.state != ElementState::Pressed {
                    return;
                }
                let Some(keyboard) = self.machine.device_as::<Keyboard>(7) else {
                    return;
                };
                match &event.logical_key {
                    Key::Character(text) => {
                        for c in text.chars() {
                            keyboard.push_char(c);
                        }
                    }
                    Key::Named(named) => {
                        // Keys with a character of their own arrive as that
                        // character; the rest as negative codes from spec/.
                        let code = match named {
                            NamedKey::Enter => Some('\n' as i64),
                            NamedKey::Tab => Some('\t' as i64),
                            NamedKey::Space => Some(' ' as i64),
                            NamedKey::Backspace => Some(8),
                            NamedKey::Escape => Some(isa::key::ESCAPE),
                            NamedKey::ArrowUp => Some(isa::key::UP),
                            NamedKey::ArrowDown => Some(isa::key::DOWN),
                            NamedKey::ArrowLeft => Some(isa::key::LEFT),
                            NamedKey::ArrowRight => Some(isa::key::RIGHT),
                            NamedKey::Home => Some(isa::key::HOME),
                            NamedKey::End => Some(isa::key::END),
                            NamedKey::PageUp => Some(isa::key::PAGE_UP),
                            NamedKey::PageDown => Some(isa::key::PAGE_DOWN),
                            NamedKey::Delete => Some(isa::key::DELETE),
                            NamedKey::Insert => Some(isa::key::INSERT),
                            _ => None,
                        };
                        if let Some(code) = code {
                            keyboard.push_key(code);
                        }
                    }
                    _ => {}
                }
            }

            WindowEvent::ModifiersChanged(state) => {
                if let Some(keyboard) = self.machine.device_as::<Keyboard>(7) {
                    let held = state.state();
                    keyboard.set_modifier(screen::SHIFT, held.shift_key());
                    keyboard.set_modifier(screen::CONTROL, held.control_key());
                    keyboard.set_modifier(screen::ALT, held.alt_key());
                }
            }

            WindowEvent::CursorMoved { position, .. } => {
                if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
                    mouse.move_to(position.x as i64, position.y as i64);
                }
            }

            WindowEvent::MouseInput { state, button, .. } => {
                if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
                    let trit = match button {
                        MouseButton::Left => 0,
                        MouseButton::Middle => 1,
                        MouseButton::Right => 2,
                        _ => return,
                    };
                    mouse.set_button(trit, state == ElementState::Pressed);
                }
            }

            WindowEvent::RedrawRequested => self.present(),
            _ => {}
        }
    }

    fn about_to_wait(&mut self, event_loop: &ActiveEventLoop) {
        if !self.stopped {
            let budget = self.machine.steps + self.steps_per_frame;
            if let Err(fault) = self.machine.run(budget) {
                // A step limit is just the end of this frame's slice.
                if !matches!(fault, t27_emu::Fault::StepLimit { .. }) {
                    eprintln!("t27-gui: {fault}");
                    self.stopped = true;
                }
            }
            if self.machine.halted {
                self.stopped = true;
            }
        }

        if self.capture() {
            self.present();
        }
        if let Some(limit) = self.frame_limit
            && (self.frames >= limit || (self.stopped && self.frames > 0))
        {
            self.finish(event_loop);
            return;
        }
        if self.stopped && self.frame_limit.is_none() && self.screenshot.is_some() {
            self.finish(event_loop);
        }
    }
}

fn main() -> Result<(), String> {
    let options = parse_options()?;
    let ram = options.ram.unwrap_or(DEFAULT_RAM_TRYTES);

    let disk = match &options.disk {
        Some(path) => Block::new(read_trytes(path)?, isa::format::SECTOR_TRYTES),
        None => Block::empty(),
    };
    let mut machine = Machine::standard(ram, Box::new(NullConsole), disk);

    match (&options.rom, &options.load, &options.restore) {
        // A snapshot is the whole machine, wherever it was taken — the point
        // of the format is that a front end is not part of the state.
        (_, _, Some(path)) => {
            let bytes = std::fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))?;
            machine.restore(&bytes)?;
        }
        (Some(rom), _, None) => {
            machine
                .load(&read_trytes(rom)?, isa::format::ROM_BASE as usize)
                .map_err(|e| format!("cannot load {rom}: {e}"))?;
            machine.pc = isa::format::ROM_BASE;
        }
        (None, Some(path), None) => machine
            .load(&read_trytes(path)?, 0)
            .map_err(|e| format!("cannot load {path}: {e}"))?,
        (None, None, None) => return Err(format!("nothing to run\n\n{USAGE}")),
    }

    let (width, height) = match machine.device_as::<Framebuffer>(5) {
        Some(fb) => (fb.width as u32, fb.height as u32),
        None => (screen::DEFAULT_WIDTH as u32, screen::DEFAULT_HEIGHT as u32),
    };

    let mut app = App {
        machine,
        window: None,
        surface: None,
        pixels: vec![0; (width * height) as usize],
        width,
        height,
        steps_per_frame: options.steps.unwrap_or(2_000_000),
        frames: 0,
        frame_limit: options.frames,
        screenshot: options.screenshot,
        stopped: false,
    };

    let event_loop = EventLoop::new().map_err(|e| format!("no event loop: {e}"))?;
    event_loop.set_control_flow(ControlFlow::Poll);
    event_loop
        .run_app(&mut app)
        .map_err(|e| format!("event loop: {e}"))
}
