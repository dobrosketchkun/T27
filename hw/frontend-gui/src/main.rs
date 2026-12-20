//! T27 in a window.
//!
//! The guest paints into its own RAM and writes FLUSH; this reads what is
//! there and puts it on screen. Nothing here draws anything — if the window is
//! blank, the guest painted nothing, which is the honest answer and the one
//! `CLAUDE.md` insists on.
//!
//! `--screenshot` writes what was presented to a PPM, so what the window shows
//! can be checked by something other than a person looking at it.

mod script;
mod viewport;

use std::num::NonZeroU32;
use std::rc::Rc;

use t27_core::isa;
use std::io::IsTerminal;

use t27_emu::screen::{self, Framebuffer, Keyboard, Mouse};
use t27_emu::{Block, DEFAULT_RAM_TRYTES, Machine, NullConsole, Rtc};
use winit::application::ApplicationHandler;
use winit::event::{ElementState, MouseButton, MouseScrollDelta, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::keyboard::{Key, NamedKey};
use winit::window::{CursorGrabMode, Window, WindowId};

/// How long to wait before looking again when the guest has nothing to do.
/// Short enough that a keypress feels immediate, long enough that an idle
/// machine costs nothing.
const FRAME: std::time::Duration = std::time::Duration::from_millis(8);

const USAGE: &str = "\
usage: t27-gui [options]

    --rom <file>          boot ROM, loaded at address 0 and started there
    --disk <file>         .timg attached to the block device
    --load <file>         load a flat image at 0 and start there, no ROM
    --ram <trytes>        RAM size (default 3^16 = 43046721)
    --steps <n>           instructions per turn (100000 live, 500000 scripted)
    --stats               instructions by opcode, frames and framebuffer work on exit
    --input-trace         report scripted keys, guest PCs and native disk flush intervals
    --trace-user-pc <pc>  report guest time whenever user mode reaches this address
    --trace-cells <grid>  hash a row of guest cells after each successful present
                          (x,y,cell_width,cell_height,count in guest pixels)
    --frames <n>          quit after this many turns of the loop
    --screenshot <file>   write the last presented frame as a PPM and quit
    --disk-out <file>     persist the disk on guest sync and on exit
    --rescue             request the original rescue system from the guest ROM
    --mouse <script>      x,y,buttons[,wheel];... one step a frame, for driving
                          it without a hand. buttons: l, m, r, or - for none
                          (what is typed on the standard input is played the
                          same way, one key a frame: control and a letter as
                          the byte a terminal sends, and a NUL to wait a frame)
    --time <seconds|now>  what the clock starts at (default now interactively;
                          scripted --frames runs default to epoch 0)
    --restore <file>      start from a snapshot taken by any front end
    --net <port>          put this machine on a segment, listening on this port
    --net-peer <where>    another machine on the segment: host:port, or a bare
                          port on this computer. May be repeated
    --net-address <n>     this link's own address (default: the listening port)
    --seed <n>            fix what the entropy device gives out, so a run that
                          uses randomness can be repeated exactly
";

#[derive(Default)]
struct Options {
    rescue: bool,
    rom: Option<String>,
    disk: Option<String>,
    disk_out: Option<String>,
    mouse: Option<String>,
    load: Option<String>,
    ram: Option<usize>,
    steps: Option<u64>,
    stats: bool,
    input_trace: bool,
    trace_user_pc: Option<i64>,
    trace_cells: Option<String>,
    frames: Option<u64>,
    screenshot: Option<String>,
    restore: Option<String>,
    time: Option<i64>,
    wall_clock: bool,
    net: Option<u16>,
    net_peers: Vec<String>,
    net_address: Option<i64>,
    seed: Option<u64>,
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
            "--disk-out" => options.disk_out = Some(value("--disk-out")?),
            "--rescue" => options.rescue = true,
            "--trace-user-pc" => options.trace_user_pc = Some(parse(value("--trace-user-pc")?, "--trace-user-pc")?),
            "--input-trace" => options.input_trace = true,
            "--trace-cells" => options.trace_cells = Some(value("--trace-cells")?),
            "--mouse" => options.mouse = Some(value("--mouse")?),
            "--load" => options.load = Some(value("--load")?),
            "--screenshot" => options.screenshot = Some(value("--screenshot")?),
            "--restore" => options.restore = Some(value("--restore")?),
            "--ram" => options.ram = Some(parse(value("--ram")?, "--ram")?),
            "--steps" => options.steps = Some(parse(value("--steps")?, "--steps")?),
            "--stats" => options.stats = true,
            "--frames" => options.frames = Some(parse(value("--frames")?, "--frames")?),
            "--time" => {
                // Numeric epochs are deterministic. `now` follows wall time.
                let text = value("--time")?;
                options.wall_clock = text == "now";
                options.time = Some(if text == "now" {
                    std::time::SystemTime::now()
                        .duration_since(std::time::UNIX_EPOCH)
                        .map_err(|_| "the host's clock is before the epoch")?
                        .as_secs() as i64
                } else {
                    parse(text, "--time")?
                });
            }
            "--net" => options.net = Some(parse(value("--net")?, "--net")?),
            "--net-peer" => options.net_peers.push(value("--net-peer")?),
            "--seed" => options.seed = Some(parse(value("--seed")?, "--seed")?),
            "--net-address" => {
                options.net_address = Some(parse(value("--net-address")?, "--net-address")?)
            }
            other => return Err(format!("unknown option {other}")),
        }
    }
    if options.time.is_none() && options.frames.is_none() && options.restore.is_none() {
        options.wall_clock = true;
        options.time = Some(
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| "the host's clock is before the epoch")?
                .as_secs() as i64,
        );
    }
    // Interactive desktop sessions have a local host-transfer link ready.
    // Scripted runs and explicitly configured segments keep their own setup.
    if options.frames.is_none() && options.net.is_none() && options.net_peers.is_empty() {
        options.net = Some(9001);
        options.net_peers.push("9002".into());
    }
    Ok(options)
}

/// `x,y,buttons` a frame, and optionally a fourth field: wheel notches.
///
/// The wheel is here rather than only under a real hand because scrolling is
/// something a case has to be able to do -- a list nobody can test the scrolling
/// of is a list whose scrolling breaks quietly.
fn parse_mouse(script: Option<&str>) -> Result<Vec<(i64, i64, String, i64)>, String> {
    let Some(script) = script else {
        return Ok(Vec::new());
    };
    let mut out = Vec::new();
    for step in script.split(';').filter(|s| !s.is_empty()) {
        let parts: Vec<&str> = step.split(',').collect();
        if parts.len() != 3 && parts.len() != 4 {
            return Err(format!("--mouse step {step:?} is not x,y,buttons[,wheel]"));
        }
        let x = parts[0].trim().parse().map_err(|_| format!("{step:?}: bad x"))?;
        let y = parts[1].trim().parse().map_err(|_| format!("{step:?}: bad y"))?;
        let wheel = match parts.get(3) {
            Some(text) => text.trim().parse().map_err(|_| format!("{step:?}: bad wheel"))?,
            None => 0,
        };
        out.push((x, y, parts[2].trim().to_string(), wheel));
    }
    Ok(out)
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

struct CellTrace {
    x: usize,
    y: usize,
    w: usize,
    h: usize,
    count: usize,
}

impl CellTrace {
    fn parse(grid: &str, width: usize, height: usize) -> Result<Self, String> {
        let fields = grid.split(',').map(str::parse::<usize>).collect::<Result<Vec<_>, _>>()
            .map_err(|_| "invalid --trace-cells number")?;
        let [x, y, w, h, count] = fields[..] else {
            return Err("--trace-cells needs x,y,width,height,count".into());
        };
        if w == 0 || h == 0 || count == 0 || count > width.saturating_sub(x) / w
            || h > height.saturating_sub(y)
        {
            return Err("--trace-cells outside framebuffer".into());
        }
        Ok(Self { x, y, w, h, count })
    }

    fn record(&self, pixels: &[u32], stride: usize, us: u128, ns: i128) {
        use std::hash::{DefaultHasher, Hasher};
        use std::fmt::Write;
        let mut line = format!("present us={us} cells=");
        for column in 0..self.count {
            let mut hash = DefaultHasher::new();
            for row in self.y..self.y + self.h {
                let offset = row * stride + self.x + column * self.w;
                for pixel in &pixels[offset..offset + self.w] {
                    hash.write_u32(*pixel);
                }
            }
            write!(line, "{:016x}", hash.finish()).unwrap();
        }
        eprintln!("{line} ns={ns}");
    }
}

struct App {
    started: std::time::Instant,
    trace_cells: Option<CellTrace>,
    first_present: Option<std::time::Instant>,
    machine: Machine,
    window: Option<Rc<Window>>,
    capturing: bool,
    surface: Option<softbuffer::Surface<Rc<Window>, Rc<Window>>>,
    pixels: Vec<u32>,
    /// The guest's own pixels as they were when they were last converted, so
    /// that a frame only pays for what moved.
    previous: Vec<i16>,
    scanned: u64,
    available: u64,
    written: u64,
    changed_pixels: u64,
    palette: screen::Palette,
    width: u32,
    height: u32,
    steps_per_frame: u64,
    stats: bool,
    input_trace: bool,
    trace_user_pc: Option<i64>,
    frames: u64,
    frame_limit: Option<u64>,
    screenshot: Option<String>,
    disk_out: Option<String>,
    output_error: Option<String>,
    /// Mouse positions to play back, one a frame. The same idea as piping
    /// input at the keyboard: a way to drive the machine without a person, so
    /// that something as physical as dragging over text can be tested at all.
    mouse_script: Vec<(i64, i64, String, i64)>,
    mouse_step: usize,
    /// Keys still to be typed, one a frame. A person presses one key at a
    /// time, with the machine idling in between; handing the guest a whole
    /// line at once tests a path nobody uses, and hides the ones they do.
    /// Each key carries whatever was held with it: a terminal sends ctrl+z as
    /// a byte, and without this there is no way to press one in a script.
    typed_keys: std::collections::VecDeque<(i64, u8)>,
    /// Whether a script is driving the mouse. When one is, the real one is
    /// ignored: a test that moves depending on where somebody left the pointer
    /// is not a test.
    // A run driven by --frames is a script, and a script that a passing hand
    // can change is not a test. Real keys and a real pointer are ignored for
    // the whole of it: these windows open on somebody's actual desktop, and
    // until this was here, a keystroke meant for another window went into the
    // guest and the case that was running failed for reasons nobody could see.
    scripted: bool,
    mouse_scripted: bool,
    stopped: bool,
}

impl App {
    fn run_guest<const DISPLAY: bool>(&mut self, budget: u64) -> Result<(), t27_emu::Fault> {
        if let Some(pc) = self.trace_user_pc {
            self.machine.run_observed::<DISPLAY>(budget, |m| {
                if m.pc == pc && m.mode() == isa::mmu::USER {
                    let root = m.sys[isa::sysreg::PTROOT as usize];
                    eprintln!("user pc={pc} ns={} root={root}", m.now_ns());
                }
            })
        } else if DISPLAY {
            self.machine.run_until_display(budget)
        } else {
            self.machine.run(budget)
        }
    }

    /// Copy what the guest painted into the host's buffer.
    ///
    /// Returns false if the guest has not turned the screen on, so a blank
    /// window is distinguishable from a broken one.
    fn capture(&mut self) -> bool {
        let (base, format, dirty) = match self.machine.device_as::<Framebuffer>(5) {
            Some(fb) => {
                let dirty = fb.dirty;
                fb.dirty = false;
                (fb.base, fb.format, dirty)
            }
            None => return false,
        };
        if format != 1 || base == 0 {
            return false;
        }
        // Nearly a million pixels converted one at a time. Doing it when
        // nothing has changed is most of the cost of a screen that is sitting
        // still, which is what a screen mostly does.
        if !dirty {
            return false;
        }
        let per_pixel = isa::pixel::TRYTES_PER_PIXEL as usize;
        let count = (self.width as usize) * (self.height as usize);
        let len = count * per_pixel;
        if self.previous.len() != len {
            self.previous = vec![i16::MIN; len];
        }

        // A write can repaint identical pixels. Compare only the spans the
        // machine touched, then convert small blocks within changed spans.
        let mut touched = false;
        let mut scanned = 0;
        let measure = self.stats && self.available != 0;
        let written = self.machine.capture_display(base, len, |offset, data| {
            scanned += data.len();
            let previous = &mut self.previous[offset..offset + data.len()];
            if data == previous {
                return;
            }
            const BLOCK: usize = 64;
            for (block, (fresh, kept)) in data.chunks(BLOCK)
                .zip(previous.chunks_mut(BLOCK)).enumerate()
            {
                if fresh == kept {
                    continue;
                }
                if measure {
                    self.changed_pixels += fresh.chunks_exact(per_pixel)
                        .zip(kept.chunks_exact(per_pixel)).filter(|(a, b)| a != b).count() as u64;
                }
                kept.copy_from_slice(fresh);
                let first = (offset + block * BLOCK) / per_pixel;
                for (i, pixel) in fresh.chunks_exact(per_pixel).enumerate() {
                    self.pixels[first + i] = self.palette.pack(pixel[0], pixel[1]);
                }
                touched = true;
            }
        });
        if let Some(written) = written {
            self.written += written;
            self.scanned += scanned as u64;
            self.available += len as u64;
        }
        touched
    }

    fn present(&mut self) {
        let Some(window) = &self.window else { return; };
        let size = window.inner_size();
        let (Some(width), Some(height)) = (NonZeroU32::new(size.width), NonZeroU32::new(size.height)) else { return; };
        let Some(surface) = &mut self.surface else { return; };
        if surface.resize(width, height).is_err() { return; }
        if let Ok(mut buffer) = surface.buffer_mut() {
            if size.width == self.width && size.height == self.height {
                buffer.copy_from_slice(&self.pixels);
            } else {
                viewport::Viewport::fit(self.width, self.height, size.width, size.height)
                    .paint(&self.pixels, self.width, self.height, &mut buffer, size.width);
            }
            if buffer.present().is_ok() && !self.previous.is_empty() {
                if let Some(grid) = &self.trace_cells {
                    grid.record(&self.pixels, self.width as usize,
                                self.started.elapsed().as_micros(), self.machine.now_ns());
                }
                if let Some(started) = self.first_present.take() {
                    eprintln!("t27-gui: first guest frame in {} us", started.elapsed().as_micros());
                }
            }
        }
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

    fn play_keys(&mut self) {
        let Some((key, modifiers)) = self.typed_keys.pop_front() else {
            return;
        };
        if key == 0 {
            // A frame with nobody typing. The keys go one a frame and there
            // was no way to stop for a moment, so a script could not open a
            // menu and then click in it: the next key closed it first.
            return;
        }
        if self.input_trace {
            let mode = if self.machine.mode() == isa::mmu::USER { "user" } else { "kernel" };
            eprintln!("input key={key} frame={} ns={} us={} pc={} mode={mode}", self.frames,
                      self.machine.now_ns(), self.started.elapsed().as_micros(), self.machine.pc);
        }
        if let Some(keyboard) = self.machine.device_as::<Keyboard>(7) {
            // Held while this key is in flight and let go when the next one
            // arrives, which is what holding control down looks like from the
            // guest's side. It has to still be held when the kernel reads the
            // event, and the kernel reads it some time after this.
            keyboard.set_modifier(screen::CONTROL, modifiers & 4 != 0);
            keyboard.set_modifier(screen::SHIFT, modifiers & 1 != 0);
            keyboard.set_modifier(screen::ALT, modifiers & 2 != 0);
            if modifiers & 16 != 0 { keyboard.push_input(key, -1); }
            else { keyboard.push_input(key, i64::from(modifiers & 8 != 0)); }
        }
    }

    fn play_mouse(&mut self) {
        if self.mouse_step >= self.mouse_script.len() {
            return;
        }
        let (x, y, buttons, wheel) = self.mouse_script[self.mouse_step].clone();
        self.mouse_step += 1;
        if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
            mouse.move_to(x, y);
            for (trit, name) in [(0u32, 'l'), (1, 'm'), (2, 'r')] {
                mouse.set_button(trit, buttons.contains(name));
            }
            mouse.turn_wheel(wheel);
        }
    }

    fn finish(&mut self, event_loop: &ActiveEventLoop) {
        // How much work the guest actually did. A window that feels slow is a
        // window doing too much per event, and the only way to tell which is
        // to count.
        if self.stats {
            #[cfg(feature = "profile")]
            {
                // Keep page tables separate. Two user programs can execute
                // entirely different instructions at the same virtual PC.
                let profile = &self.machine.profile;
                eprintln!("profile fetches={} dropped={}", profile.fetches, profile.dropped);
                for (&(root, pc), count) in &profile.samples {
                    match root {
                        Some(table) => eprintln!("sample count={count} pc={pc} user root={table}"),
                        None => eprintln!("sample count={count} pc={pc} kernel"),
                    }
                }
            }
            let counts = isa::INSNS.iter()
                .map(|def| format!("{}={}", def.mnemonic, self.machine.executed[def.index]))
                .collect::<Vec<_>>();
            eprintln!("t27-gui: opcodes {}", counts.join(" "));
            eprintln!("t27-gui: inspected {} of {} framebuffer trytes", self.scanned, self.available);
            eprintln!("t27-gui: after first capture, wrote {} framebuffer trytes, {} pixels changed",
                self.written, self.changed_pixels);
            eprintln!(
                "t27-gui: {} instructions over {} frames, {} a frame",
                self.machine.steps,
                self.frames,
                self.machine.steps / self.frames.max(1),
            );
        }
        // Whatever the guest wrote to the host bridge's log. It is a debugging
        // channel and nothing but: it bypasses the console, so no program may
        // use it to say anything a person is meant to read.
        if let Some(bridge) = self.machine.device_as::<t27_emu::HostBridge>(4)
            && !bridge.log.is_empty()
        {
            let log = std::mem::take(&mut bridge.log);
            eprint!("{log}");
        }
        if let Some(path) = self.screenshot.clone()
            && let Err(error) = self.write_screenshot(&path)
        {
            eprintln!("t27-gui: cannot write {path}: {error}");
            self.output_error = Some(format!("cannot write {path}: {error}"));
        }
        // A session at the window keeps its files the same way a session at
        // the terminal does. Losing them because the machine was graphical
        // would be exactly the kind of second-class mode E8 exists to avoid.
        if let Some(path) = self.disk_out.clone()
            && let Some(block) = self.machine.device_as::<Block>(2)
        {
            if block.io_failed() {
                self.output_error = Some("disk I/O failed; preserving last committed backing image".into());
                event_loop.exit();
                return;
            }
            if !block.backing_initialized(0) {
            let mut bytes = Vec::with_capacity(block.image().len() * 2);
            for tryte in block.image() {
                bytes.extend_from_slice(&tryte.to_le_bytes());
            }
            if let Err(error) = t27_emu::storage::atomic_write(&path, &bytes) {
                eprintln!("t27-gui: cannot write {path}: {error}");
                self.output_error = Some(format!("cannot write {path}: {error}"));
            }
            }
        }
        event_loop.exit();
    }
}

impl ApplicationHandler for App {
    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        // Create the window hidden so it cannot flash or steal keyboard
        // focus before the first minimized show.
        let minimized = cfg!(windows)
            && std::env::var_os("T27_START_MINIMIZED").as_deref() == Some(std::ffi::OsStr::new("1"));
        let attributes = Window::default_attributes()
            .with_visible(!minimized)
            .with_active(!minimized)
            .with_title(format!("T27 {}", isa::ISA_VERSION))
            .with_inner_size(winit::dpi::LogicalSize::new(self.width, self.height));
        let window = Rc::new(
            event_loop
                .create_window(attributes)
                .expect("a window is the whole point"),
        );
        #[cfg(windows)]
        if minimized {
            use windows_sys::Win32::UI::WindowsAndMessaging::{SW_SHOWMINNOACTIVE, ShowWindow};
            use winit::raw_window_handle::{HasWindowHandle, RawWindowHandle};
            if let RawWindowHandle::Win32(handle) = window.window_handle().unwrap().as_raw() {
                // SAFETY: the live winit window owns this HWND on this thread.
                unsafe { ShowWindow(handle.hwnd.get(), SW_SHOWMINNOACTIVE) };
            }
        }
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

    fn device_event(&mut self, _: &ActiveEventLoop, _: winit::event::DeviceId, event: winit::event::DeviceEvent) {
        if !self.capturing { return; }
        if let winit::event::DeviceEvent::MouseMotion { delta } = event {
            if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
                mouse.move_by(delta.0.round() as i64, delta.1.round() as i64);
            }
        }
    }

    fn window_event(&mut self, event_loop: &ActiveEventLoop, _id: WindowId, event: WindowEvent) {
        match event {
            WindowEvent::CloseRequested => self.finish(event_loop),

            WindowEvent::KeyboardInput { event, .. } => {
                if self.scripted {
                    return;
                }
                let Some(keyboard) = self.machine.device_as::<Keyboard>(7) else {
                    return;
                };
                let action = if event.state == ElementState::Released { -1 } else { i64::from(event.repeat) };
                match &event.logical_key {
                    Key::Character(text) => {
                        for c in text.chars() {
                            keyboard.push_input(c as i64, action);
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
                            NamedKey::Control => Some(isa::key::CONTROL),
                            NamedKey::Pause => Some(isa::key::PAUSE),
                            NamedKey::F1 => Some(isa::key::F1),
                            NamedKey::F2 => Some(isa::key::F2),
                            NamedKey::F3 => Some(isa::key::F3),
                            NamedKey::F4 => Some(isa::key::F4),
                            NamedKey::F5 => Some(isa::key::F5),
                            NamedKey::F6 => Some(isa::key::F6),
                            NamedKey::F7 => Some(isa::key::F7),
                            NamedKey::F8 => Some(isa::key::F8),
                            NamedKey::F9 => Some(isa::key::F9),
                            NamedKey::F10 => Some(isa::key::F10),
                            NamedKey::F11 => Some(isa::key::F11),
                            NamedKey::F12 => Some(isa::key::F12),
                            _ => None,
                        };
                        if let Some(code) = code {
                            keyboard.push_input(code, action);
                        } else if action < 0 {
                            keyboard.cancel_repeats();
                        }
                    }
                    _ if action < 0 => keyboard.cancel_repeats(),
                    _ => {}
                }
            }

            WindowEvent::Focused(false) if !self.scripted => {
                if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
                    for trit in 0..3 { mouse.set_button(trit, false); }
                }
                if let Some(keyboard) = self.machine.device_as::<Keyboard>(7) {
                    for trit in 0..3 { keyboard.set_modifier(trit, false); }
                    // Clear held keys in clients even if the physical key-up
                    // arrives at a different host window.
                    for code in [isa::key::CONTROL, isa::key::UP, isa::key::DOWN,
                                 isa::key::LEFT, isa::key::RIGHT, 44, 46] {
                        keyboard.push_input(code, -1);
                    }
                }
            }

            WindowEvent::ModifiersChanged(state) if !self.scripted => {
                if let Some(keyboard) = self.machine.device_as::<Keyboard>(7) {
                    let held = state.state();
                    keyboard.set_modifier(screen::SHIFT, held.shift_key());
                    keyboard.set_modifier(screen::CONTROL, held.control_key());
                    keyboard.set_modifier(screen::ALT, held.alt_key());
                    keyboard.push_input(isa::key::MODIFIERS, 0);
                }
            }

            WindowEvent::CursorMoved { position, .. } => {
                if self.mouse_scripted {
                    return;
                }
                let Some(window) = &self.window else { return; };
                let size = window.inner_size();
                if size.width == 0 || size.height == 0 { return; }
                let (x, y) = viewport::Viewport::fit(self.width, self.height, size.width, size.height)
                    .point(position.x, position.y, self.width, self.height);
                if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
                    if !mouse.relative() { mouse.move_to(x, y); }
                }
            }

            WindowEvent::MouseInput { state, button, .. } => {
                if self.mouse_scripted {
                    return;
                }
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

            WindowEvent::MouseWheel { delta, .. } => {
                if self.mouse_scripted {
                    return;
                }
                if let Some(mouse) = self.machine.device_as::<Mouse>(8) {
                    // A notch either way. A touchpad reports pixels rather than
                    // notches, so it is divided down to something a list can
                    // scroll by -- the guest counts rows, not pixels.
                    let notches = match delta {
                        MouseScrollDelta::LineDelta(_, lines) => lines as i64,
                        MouseScrollDelta::PixelDelta(moved) => (moved.y / 40.0) as i64,
                    };
                    mouse.turn_wheel(notches);
                }
            }

            WindowEvent::Resized(_) => {
                if let Some(window) = &self.window { window.request_redraw(); }
            }
            WindowEvent::RedrawRequested => self.present(),
            _ => {}
        }
    }

    fn about_to_wait(&mut self, event_loop: &ActiveEventLoop) {
        if event_loop.exiting() {
            return;
        }
        if !self.mouse_scripted {
            if let Some(window) = &self.window {
                let grab = window.has_focus() && !self.stopped &&
                    self.machine.device_as::<Mouse>(8).is_some_and(|m| m.relative());
                if grab != self.capturing {
                    self.capturing = grab;
                    window.set_cursor_visible(!grab);
                    if grab {
                        let _ = window.set_cursor_grab(CursorGrabMode::Locked)
                            .or_else(|_| window.set_cursor_grab(CursorGrabMode::Confined));
                    } else {
                        let _ = window.set_cursor_grab(CursorGrabMode::None);
                    }
                }
            }
        }
        self.play_mouse();
        self.play_keys();
        self.frames += 1;
        let mut idle = false;
        if !self.stopped {
            let budget = self.machine.steps + self.steps_per_frame;
            // Present the first completed guest repaint before another job
            // can block on disk I/O. Coalesce later flushes until this turn
            // ends. Scripted input and time still advance once per turn.
            let mut result = self.run_guest::<true>(budget);
            if result.is_ok() && !self.machine.idle && !self.machine.halted {
                if self.capture() {
                    self.present();
                }
                if self.machine.steps < budget {
                    result = self.run_guest::<false>(budget);
                }
            }
            if let Err(fault) = result {
                // A step limit is just the end of this frame's slice.
                if !matches!(fault, t27_emu::Fault::StepLimit { .. }) {
                    eprintln!("t27-gui: {fault}");
                    self.stopped = true;
                }
            }
            idle = self.machine.idle;
            if self.machine.halted {
                self.stopped = true;
            }
        }

        if self.capture() {
            self.present();
        }

        // The guest is waiting for somebody to do something. Come back soon
        // enough to feel immediate and rarely enough not to spin a core: this
        // is the moment a keystroke arrives, and the machine gave it up on
        // purpose so that it could.
        if idle {
            // The guest gave up its slice to wait. Time passed while it did,
            // and the machine is told so -- otherwise a clock stops whenever
            // nobody is typing, which is exactly when a clock is being looked
            // at. A fixed amount per turn, so a scripted run is still the same
            // run every time.
            // Nothing to run, so this is exactly when to look at the wire:
            // a machine waiting at a prompt is not executing the instructions
            // that would otherwise poll it.
            self.machine.pump_wire();
            self.machine.waited(FRAME.as_nanos() as i128);
        }
        event_loop.set_control_flow(if idle {
            ControlFlow::WaitUntil(std::time::Instant::now() + FRAME)
        } else {
            ControlFlow::Poll
        });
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
    let started = std::time::Instant::now();
    let options = parse_options()?;
    let ram = options.ram.unwrap_or(DEFAULT_RAM_TRYTES);

    let mut disk = match &options.disk {
        Some(path) => Block::new(read_trytes(path)?, isa::format::SECTOR_TRYTES),
        None => Block::empty(),
    };
    if let Some(path) = &options.disk_out { disk.set_primary_output(options.disk.as_deref(), path); }
    if options.input_trace {
        disk.observe_flushes(move |timing, end, bytes| {
            let us = |t: std::time::Instant| t.duration_since(started).as_micros();
            let phases = match (timing.write_start, timing.sync_start, timing.sync_end) {
                (Some(write), Some(sync), Some(done)) => format!(
                    " write_start_us={} sync_start_us={} sync_end_us={}", us(write), us(sync), us(done)),
                _ => String::new(),
            };
            eprintln!("flush start_us={} end_us={} bytes={bytes}{phases}", us(timing.start), us(end));
        });
    }
    let mut machine = Machine::standard(ram, Box::new(NullConsole), disk);
    if options.rescue { machine.device_as::<t27_emu::MachineInfo>(9).unwrap().set_rescue(true); }
    if let Some(seconds) = options.time
        && let Some(rtc) = machine.device_as::<Rtc>(t27_core::isa::dev::RTC_SLOT as usize)
    {
        *rtc = if options.wall_clock {
            Rtc::wall_clock(seconds as i128)
        } else {
            Rtc::new(seconds as i128)
        };
    }
    // A modem with a socket behind it. The machine has the hardware whatever
    // happens; this is what makes it able to reach something.
    machine.attach_line(|| Box::new(t27_emu::TcpLine::new()));
    if let Some(seed) = options.seed {
        machine.seed_entropy(seed);
    }

    if let Some(port) = options.net {
        // The port doubles as the address unless one is given: two machines on
        // one host cannot share a port, so they cannot collide by accident.
        let address = options.net_address.unwrap_or(port as i64);
        machine
            .attach_wire(port, &options.net_peers, (address, 0))
            .map_err(|e| format!("cannot listen on port {port}: {e}"))?;
    }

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

    // Anything piped in is typed at the machine, exactly as it is for the
    // terminal front end -- the difference being that here it goes to the
    // keyboard, because that is what a person at a window would use. It makes
    // a graphical session scriptable without inventing a way to script it.
    let mut typed_keys: Vec<(i64, u8)> = Vec::new();
    if !std::io::stdin().is_terminal() {
        let mut typed = String::new();
        if std::io::Read::read_to_string(&mut std::io::stdin(), &mut typed).is_ok() {
            // What a terminal sends for the keys that have no character of
            // their own, turned back into the codes a keyboard reports. Typing
            // an arrow into a pipe is the only way to test one without a hand
            // on the keys, and it is the same idea as scripting the mouse.
            let bytes: Vec<char> = typed.chars().collect();
            let mut i = 0;
            while i < bytes.len() {
                let c = bytes[i];
                // What a terminal sends for ctrl and a letter: one byte from
                // 1 to 26. Backspace, tab and return are in that range and
                // mean themselves, so they are left alone.
                let code = c as u32;
                if code == 0 {
                    typed_keys.push((0, 0));    // a frame of nobody typing
                    i += 1;
                    continue;
                }
                if (1..=26).contains(&code) && !matches!(code, 8 | 9 | 10 | 13) {
                    typed_keys.push((code as i64 + 96, 4));
                    i += 1;
                    continue;
                }
                if c != '\u{1b}' {
                    // A terminal sends a carriage return when somebody presses
                    // enter, and the guest's line discipline expects one.
                    typed_keys.push((if c == '\n' { '\r' as i64 } else { c as i64 }, 0));
                    i += 1;
                    continue;
                }
                // Every key the keyboard device can report needs a way
                // in here, or a test cannot press it. Home, end and
                // delete were missing, so the editor's handling of all
                // three had never been run by anything but a person.
                let rest: String = bytes[i..].iter().take(32).collect();
                if let Some((key, modifiers, used)) = script::modified_key(&rest) {
                    typed_keys.push((key, modifiers));
                    i += used;
                    continue;
                }
                let (code, used) = if rest.starts_with("\u{1b}[A") {
                    (isa::key::UP, 3)
                } else if rest.starts_with("\u{1b}[B") {
                    (isa::key::DOWN, 3)
                } else if rest.starts_with("\u{1b}[C") {
                    (isa::key::RIGHT, 3)
                } else if rest.starts_with("\u{1b}[D") {
                    (isa::key::LEFT, 3)
                } else if rest.starts_with("\u{1b}[H") {
                    (isa::key::HOME, 3)
                } else if rest.starts_with("\u{1b}[F") {
                    (isa::key::END, 3)
                } else if rest.starts_with("\u{1b}[2~") {
                    (isa::key::INSERT, 4)
                } else if rest.starts_with("\u{1b}[3~") {
                    (isa::key::DELETE, 4)
                } else if rest.starts_with("\u{1b}[5~") {
                    (isa::key::PAGE_UP, 4)
                } else if rest.starts_with("\u{1b}[6~") {
                    (isa::key::PAGE_DOWN, 4)
                } else if rest.starts_with("\u{1b}OP") {
                    (isa::key::F1, 3)
                } else if rest.starts_with("\u{1b}OQ") {
                    (isa::key::F2, 3)
                } else if rest.starts_with("\u{1b}OR") {
                    (isa::key::F3, 3)
                } else if rest.starts_with("\u{1b}OS") {
                    (isa::key::F4, 3)
                } else if rest.starts_with("\u{1b}[15~") {
                    (isa::key::F5, 5)
                } else if rest.starts_with("\u{1b}[17~") {
                    (isa::key::F6, 5)
                } else if rest.starts_with("\u{1b}[18~") {
                    (isa::key::F7, 5)
                } else if rest.starts_with("\u{1b}[19~") {
                    (isa::key::F8, 5)
                } else {
                    (isa::key::ESCAPE, 1)
                };
                typed_keys.push((code, 0));
                i += used;
            }
        }
    }

    // There is a window, so there is a monitor. The guest reads this to decide
    // whether to come up on the screen or on the serial line -- every machine
    // has the device, and only this front end has somewhere to show it.
    let (width, height) = match machine.device_as::<Framebuffer>(5) {
        Some(fb) => {
            fb.attached = true;
            (fb.width as u32, fb.height as u32)
        }
        None => (screen::DEFAULT_WIDTH as u32, screen::DEFAULT_HEIGHT as u32),
    };

    let mut app = App {
        started,
        trace_cells: options.trace_cells.as_deref()
            .map(|grid| CellTrace::parse(grid, width as usize, height as usize)).transpose()?,
        first_present: options.stats.then_some(started),
        machine,
        window: None,
        capturing: false,
        surface: None,
        pixels: vec![0; (width * height) as usize],
        previous: Vec::new(),
        scanned: 0,
        available: 0,
        written: 0,
        changed_pixels: 0,
        palette: screen::Palette::new(),
        width,
        height,
        steps_per_frame: options.steps.unwrap_or(if options.frames.is_some() { 500_000 } else { 100_000 }),
        stats: options.stats,
        input_trace: options.input_trace,
        trace_user_pc: options.trace_user_pc,
        frames: 0,
        frame_limit: options.frames,
        screenshot: options.screenshot,
        disk_out: options.disk_out,
        output_error: None,
        mouse_script: parse_mouse(options.mouse.as_deref())?,
        mouse_step: 0,
        typed_keys: typed_keys.into_iter().collect(),
        scripted: options.frames.is_some(),
        mouse_scripted: options.mouse.is_some() || options.frames.is_some(),
        stopped: false,
    };

    let event_loop = EventLoop::new().map_err(|e| format!("no event loop: {e}"))?;
    event_loop.set_control_flow(ControlFlow::Poll);
    event_loop
        .run_app(&mut app)
        .map_err(|e| format!("event loop: {e}"))?;
    match app.output_error {
        Some(error) => Err(error),
        None => Ok(()),
    }
}
