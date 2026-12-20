//! Memory-mapped devices.
//!
//! Every device occupies one slot and answers to register numbers within it;
//! the bus does the slot arithmetic, so no device knows its own address. Slot
//! numbers and register numbers both come from `spec/devices.toml` through the
//! generated tables, so nothing here spells out an address.
//!
//! A device asserts an interrupt by returning `true` from `asserting()`. The
//! machine gathers those into `IP`, one trit per slot.

use t27_core::isa::dev;

/// What a device can do when the guest touches one of its registers.
pub trait Device: std::any::Any {
    /// Which slot this device answers on.
    fn slot(&self) -> i64;

    /// So a front end can reach the concrete device it has to feed events to
    /// or read pixels from, without the bus knowing which is which.
    fn as_any_mut(&mut self) -> &mut dyn std::any::Any;

    /// Read register `index`. `None` means the register does not exist.
    fn read(&mut self, index: i64) -> Option<i64>;

    /// Write register `index`. `None` means the register does not exist.
    fn write(&mut self, index: i64, value: i64) -> Option<()>;

    /// Whether this device is currently asserting its interrupt.
    fn asserting(&self) -> bool {
        false
    }

    /// Called once per instruction, so time-based devices can advance.
    ///
    /// Returns whether this tick may have changed what the device is
    /// asserting. The machine takes `false` as permission not to ask again:
    /// asking every device on every instruction, in case one of them had
    /// quietly raised a line, was costing a third of the emulator's speed.
    fn tick(&mut self, _now_ns: i128) -> bool {
        false
    }

    /// Whether this device wants `tick`. Asked once, when it is attached: the
    /// step loop is run once per instruction and cannot afford to ask nine
    /// devices anything.
    fn keeps_time(&self) -> bool {
        false
    }

    /// When this device next needs a tick, in machine nanoseconds, or `None`
    /// if it does not need one at all until something happens to it.
    ///
    /// Ticking three devices on every instruction -- three calls through a
    /// trait object to be told that nothing was due -- cost more than a third
    /// of the emulator's speed. A device that knows when it wants attention
    /// says so, and until then it is left alone. It is also ticked whenever
    /// the guest reads or writes one of its registers, so a device that keeps
    /// a clock for its own answers is current whenever anybody asks.
    fn next_tick_ns(&self) -> Option<i128> {
        None
    }

    /// A device may ask the machine to stop, with an exit status.
    fn exit_request(&self) -> Option<i64> {
        None
    }

    /// A transfer the machine must carry out. Devices cannot reach RAM
    /// themselves — only the machine owns it — so a device that wants a block
    /// moved leaves the request here and the machine performs it.
    fn take_transfer(&mut self) -> Option<Transfer> {
        None
    }

    /// Whether this device has asked the machine to stop and let the host
    /// have a turn. Only the host bridge does.
    fn take_idle(&mut self) -> bool {
        false
    }

    /// The trytes the machine read out of RAM for an outbound transfer.
    fn deliver(&mut self, _sector: i64, _data: &[i16]) {}

    /// A rectangle the machine must fill or copy. Same reason as
    /// `take_transfer`: only the machine owns memory.
    fn take_blit(&mut self) -> Option<crate::screen::BlitRequest> {
        None
    }

    /// Whatever this device would need to be itself again after a snapshot.
    /// A device with no state of its own says nothing, and means it.
    fn save(&self) -> Vec<i64> {
        Vec::new()
    }

    fn load(&mut self, _state: &[i64]) {}
}

/// One block move between a device and RAM.
pub struct Transfer {
    pub address: i64,
    pub sector: i64,
    pub trytes: i64,
    /// `Some` to copy these trytes into RAM; `None` to read RAM and hand the
    /// result back through [`Device::deliver`].
    pub into_ram: Option<Vec<i16>>,
}

/// Split an address into (slot, register). Only valid for negative addresses.
pub fn decode_address(addr: i64) -> (i64, i64) {
    let offset = -addr - 1; // address -1 is slot 0, register 0
    (offset / dev::TRYTES_PER_SLOT, offset % dev::TRYTES_PER_SLOT)
}

// ─── serial ────────────────────────────────────────────────────────────────

/// Anything the machine can talk to through the console.
pub trait Console {
    /// One Unicode scalar. PROJECT.md §2: text is one word per character, so
    /// there is no encoding layer between here and the guest.
    fn transmit(&mut self, scalar: i64);

    /// The next waiting scalar, or `None`.
    fn receive(&mut self) -> Option<i64> {
        None
    }

    /// Whether `receive` would return something, as a trit: `+1` a scalar is
    /// waiting, `0` none yet but the source is still open, `-1` the source has
    /// ended and never will again.
    ///
    /// A binary machine has to invent an in-band sentinel for that third state
    /// or a second register to hold it. Here the register is already three
    /// valued, so end-of-input is simply the value below "nothing".
    fn ready(&self) -> i64 {
        0
    }
}

/// Discards output. For tests that only care about final state.
pub struct NullConsole;

impl Console for NullConsole {
    fn transmit(&mut self, _scalar: i64) {}
}

/// Collects output. Clones share one buffer, so a caller can keep a handle
/// after giving the console away to the machine.
#[derive(Clone, Default)]
pub struct BufferConsole {
    buffer: std::rc::Rc<std::cell::RefCell<String>>,
    input: std::rc::Rc<std::cell::RefCell<std::collections::VecDeque<i64>>>,
}

impl BufferConsole {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn text(&self) -> String {
        self.buffer.borrow().clone()
    }

    /// Everything written since the last call, and clears it.
    pub fn take(&self) -> String {
        std::mem::take(&mut *self.buffer.borrow_mut())
    }

    /// Queue characters for the guest to read back.
    pub fn feed(&self, text: &str) {
        self.input.borrow_mut().extend(text.chars().map(|c| c as i64));
    }
}

impl Console for BufferConsole {
    fn transmit(&mut self, scalar: i64) {
        if let Some(c) = u32::try_from(scalar).ok().and_then(char::from_u32) {
            self.buffer.borrow_mut().push(c);
        }
    }

    fn receive(&mut self) -> Option<i64> {
        self.input.borrow_mut().pop_front()
    }

    fn ready(&self) -> i64 {
        // A buffer is never at an end: a test can always feed it more.
        !self.input.borrow().is_empty() as i64
    }
}

pub struct Serial {
    console: Box<dyn Console>,
    irq_enable: bool,
}

impl Serial {
    pub fn new(console: Box<dyn Console>) -> Self {
        Self {
            console,
            irq_enable: false,
        }
    }
}

impl Device for Serial {
    fn slot(&self) -> i64 {
        0
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            // Reading past the end gives -1 rather than a character that was
            // never sent, so a guest that ignores RX_READY still cannot mistake
            // the end of input for input.
            0 => Some(self.console.receive().unwrap_or_else(|| {
                self.console.ready().min(0)
            })),
            1 => Some(self.console.ready()),
            2 => Some(self.irq_enable as i64),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            0 => self.console.transmit(value),
            1 => return None, // read-only
            2 => self.irq_enable = value == 1,
            _ => return None,
        }
        Some(())
    }

    fn asserting(&self) -> bool {
        // End of input raises the line too: whoever is waiting to read wants to
        // be told there is nothing coming just as much as they want a character.
        self.irq_enable && self.console.ready() != 0
    }
}

// ─── timer ─────────────────────────────────────────────────────────────────

/// Nanoseconds, 54 trits wide, so it never wraps in any run anyone will have.
///
/// Time advances by a fixed amount per instruction rather than tracking the
/// host clock. Determinism matters more here than realism: the same program
/// must produce the same trace every run, or reverse execution and conformance
/// both become unreliable.
pub const NANOSECONDS_PER_STEP: i128 = 100;

#[derive(Default)]
pub struct Timer {
    now_ns: i128,
    latched_high: i64,
    period_ns: i64,
    next_deadline: i128,
    irq_enable: bool,
    pending: bool,
}

impl Device for Timer {
    fn slot(&self) -> i64 {
        1
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        let modulus = t27_core::POW3[t27_core::WORD_TRITS] as i128;
        match index {
            0 => {
                // Latch the high word so a two-register read cannot tear.
                let low = t27_core::wrap_word((self.now_ns % modulus) as i64);
                self.latched_high = ((self.now_ns - low as i128) / modulus) as i64;
                Some(low)
            }
            1 => Some(self.latched_high),
            2 => Some(self.period_ns),
            3 => Some(self.irq_enable as i64),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            2 => {
                self.period_ns = value.max(0);
                self.next_deadline = if self.period_ns > 0 {
                    self.now_ns + self.period_ns as i128
                } else {
                    0
                };
            }
            3 => self.irq_enable = value == 1,
            4 => {
                self.pending = false;
                if self.period_ns > 0 {
                    self.next_deadline = self.now_ns + self.period_ns as i128;
                }
            }
            _ => return None,
        }
        Some(())
    }

    fn keeps_time(&self) -> bool {
        true
    }

    fn tick(&mut self, now_ns: i128) -> bool {
        self.now_ns = now_ns;
        if self.period_ns > 0 && now_ns >= self.next_deadline && !self.pending {
            self.pending = true;
            return true;
        }
        false
    }

    fn next_tick_ns(&self) -> Option<i128> {
        // Nothing to wait for without a period, and nothing to do about a
        // deadline that has already fired and not been acknowledged.
        if self.period_ns > 0 && !self.pending {
            Some(self.next_deadline)
        } else {
            None
        }
    }

    fn save(&self) -> Vec<i64> {
        vec![
            (self.now_ns >> 64) as i64,
            self.now_ns as u64 as i64,
            self.latched_high,
            self.period_ns,
            (self.next_deadline >> 64) as i64,
            self.next_deadline as u64 as i64,
            self.irq_enable as i64,
            self.pending as i64,
        ]
    }

    fn load(&mut self, state: &[i64]) {
        if state.len() < 8 {
            return;
        }
        self.now_ns = ((state[0] as i128) << 64) | state[1] as u64 as i128;
        self.latched_high = state[2];
        self.period_ns = state[3];
        self.next_deadline = ((state[4] as i128) << 64) | state[5] as u64 as i128;
        self.irq_enable = state[6] != 0;
        self.pending = state[7] != 0;
    }

    fn asserting(&self) -> bool {
        self.irq_enable && self.pending
    }
}

// ─── block device ──────────────────────────────────────────────────────────

/// Host timestamps for one block barrier. Only incremental writes have
/// separate write and sync intervals. Mounts can replace the entire image.
pub struct FlushTiming {
    pub start: std::time::Instant,
    pub write_start: Option<std::time::Instant>,
    pub sync_start: Option<std::time::Instant>,
    pub sync_end: Option<std::time::Instant>,
}

/// A disk image, in sectors. Transfers happen instantly — there is no rotation
/// to wait for and no reason to pretend otherwise — but the busy/idle protocol
/// is real, so guest code written against it will still work if a later device
/// takes time.
pub struct Block {
    flush_observer: Option<Box<dyn Fn(FlushTiming, std::time::Instant, u64)>>,
    needs_full: [bool; 2],
    dirty: [std::collections::BTreeSet<i64>; 2],
    persisted_bytes: u64,
    fault_command: i64,
    fault_remaining: i64,
    fault_armed: bool,
    io_failed: bool,
    #[cfg(not(target_arch = "wasm32"))]
    backing: [Option<std::path::PathBuf>; 2],
    #[cfg(not(target_arch = "wasm32"))]
    in_place: bool,
    /// One per drive. A machine that makes a disk needs somewhere to put it,
    /// and a disk and a disk image are the same size, so the drive it runs
    /// from can never hold one.
    drives: Vec<Vec<i16>>,
    drive: i64,
    sector_trytes: i64,
    sector: i64,
    address: i64,
    status: i64,
    irq_enable: bool,
    pending: bool,
    transfer: Option<Transfer>,
}

impl Block {
    pub fn new(image: Vec<i16>, sector_trytes: i64) -> Self {
        Self {
            flush_observer: None,
            needs_full: [true; 2],
            dirty: Default::default(),
            persisted_bytes: 0,
            drives: vec![image, Vec::new()],
            fault_command: 0,
            fault_remaining: 0,
            fault_armed: false,
            io_failed: false,
            #[cfg(not(target_arch = "wasm32"))]
            backing: [None, None],
            #[cfg(not(target_arch = "wasm32"))]
            in_place: false,
            drive: 0,
            sector_trytes,
            sector: 0,
            address: 0,
            status: 0,
            irq_enable: false,
            pending: false,
            transfer: None,
        }
    }

    pub fn empty() -> Self {
        Self::new(Vec::new(), t27_core::isa::format::SECTOR_TRYTES)
    }

    /// Test-only fault injection: fail the nth matching command after the
    /// first successful flush. The failed operation performs no transfer.
    pub fn inject_fault(&mut self, command: i64, nth: i64) {
        self.fault_command = command;
        self.fault_remaining = nth;
        self.fault_armed = false;
    }

    pub fn io_failed(&self) -> bool { self.io_failed }

    #[cfg(not(target_arch = "wasm32"))]
    pub fn set_backing(&mut self, drive: usize, path: impl Into<std::path::PathBuf>) {
        if drive == 0 { self.in_place = false; }
        self.backing[drive] = Some(path.into());
        self.needs_full[drive] = true;
    }

    /// Only an explicitly in-place boot may reuse the initial checkpoint.
    /// A distinct output must always start with its own atomic image.
    #[cfg(not(target_arch = "wasm32"))]
    pub fn set_primary_output(&mut self, input: Option<&str>, output: &str) {
        self.set_backing(0, output);
        self.in_place = input == Some(output);
    }

    pub fn persisted_bytes(&self) -> u64 { self.persisted_bytes }

    /// Observe native flush intervals without changing guest time or snapshots.
    #[cfg(not(target_arch = "wasm32"))]
    pub fn observe_flushes(&mut self, observer: impl Fn(FlushTiming, std::time::Instant, u64) + 'static) {
        self.flush_observer = Some(Box::new(observer));
    }
    pub fn backing_initialized(&self, drive: usize) -> bool {
        !self.needs_full[drive]
    }

    fn flush(&mut self) -> std::io::Result<()> {
        let before = self.persisted_bytes;
        let mut timing = self.flush_observer.as_ref().map(|_| FlushTiming {
            start: std::time::Instant::now(),
            write_start: None,
            sync_start: None,
            sync_end: None,
        });
        let result = self.flush_inner(&mut timing);
        if let (Some(observer), Some(timing)) = (&self.flush_observer, timing) {
            observer(timing, std::time::Instant::now(), self.persisted_bytes - before);
        }
        result
    }

    fn flush_inner(&mut self, _timing: &mut Option<FlushTiming>) -> std::io::Result<()> {
        let drive = self.drive as usize;
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(path) = self.backing.get(drive).and_then(|p| p.clone()) {
            if self.needs_full[drive] {
                let existing = drive == 0 && self.in_place && self.dirty[drive].is_empty()
                    && crate::storage::sync_matching_image(&path, self.current())?;
                if !existing {
                    let bytes: Vec<u8> = self.current().iter().flat_map(|v| v.to_le_bytes()).collect();
                    crate::storage::atomic_write(path, &bytes)?;
                    self.persisted_bytes += bytes.len() as u64;
                }
            } else {
                use std::io::{Seek, SeekFrom, Write};
                let mut file = std::fs::OpenOptions::new().write(true).open(path)?;
                if file.metadata()?.len() != self.current().len() as u64 * 2 {
                    return Err(std::io::Error::other("backing image size changed"));
                }
                // Dirty sectors are sorted. Combine adjacent writes within
                // this barrier, never across a gap or a guest flush. Keep
                // injected cuts at the exact requested sector boundary.
                let inject = drive == 0 && self.fault_armed && self.fault_command == 3;
                if let Some(t) = _timing { t.write_start = Some(std::time::Instant::now()); }
                let mut sectors = self.dirty[drive].iter().copied().peekable();
                let mut bytes = Vec::new();
                while let Some(sector) = sectors.next() {
                    if inject && self.fault_remaining > 0 {
                        self.fault_remaining -= 1;
                        if self.fault_remaining == 0 {
                            file.sync_data()?;
                            return Err(std::io::Error::other("injected sector persistence failure"));
                        }
                    }
                    let mut next = sector + 1;
                    while next - sector < 128 && sectors.peek() == Some(&next) {
                        if inject && self.fault_remaining == 1 { break; }
                        if inject && self.fault_remaining > 1 { self.fault_remaining -= 1; }
                        sectors.next();
                        next += 1;
                    }
                    let start = (sector * self.sector_trytes) as usize;
                    let end = (next * self.sector_trytes) as usize;
                    bytes.clear();
                    bytes.extend(self.drives[drive][start..end].iter().flat_map(|v| v.to_le_bytes()));
                    file.seek(SeekFrom::Start(start as u64 * 2))?;
                    file.write_all(&bytes)?;
                    self.persisted_bytes += bytes.len() as u64;
                }
                if let Some(t) = _timing { t.sync_start = Some(std::time::Instant::now()); }
                let result = file.sync_data();
                if let Some(t) = _timing { t.sync_end = Some(std::time::Instant::now()); }
                result?;
            }
        }
        self.needs_full[drive] = false;
        self.dirty[drive].clear();
        // No backing file means an explicitly volatile drive (including WASM).
        Ok(())
    }

    /// What is under the head now.
    fn current(&self) -> &[i16] {
        self.drives.get(self.drive as usize).map_or(&[], |d| d.as_slice())
    }

    pub fn sector_count(&self) -> i64 {
        self.current().len() as i64 / self.sector_trytes
    }

    pub fn image(&self) -> &[i16] {
        self.drives[0].as_slice()
    }

    /// The second drive: a blank disk to write, and what was written to it.
    pub fn load_second(&mut self, image: Vec<i16>) {
        self.drives[1] = image;
        self.needs_full[1] = true;
        self.dirty[1].clear();
    }

    pub fn second(&self) -> &[i16] {
        self.drives[1].as_slice()
    }
}

impl Device for Block {
    fn slot(&self) -> i64 {
        2
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.sector_count()),
            1 => Some(self.sector_trytes),
            2 => Some(self.sector),
            3 => Some(self.address),
            5 => Some(self.status),
            6 => Some(self.irq_enable as i64),
            8 => Some(self.drive),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            2 => self.sector = value,
            3 => self.address = value,
            4 => {
                self.transfer = None;
                if self.drive == 0 && self.fault_armed && self.fault_command != 3 && value == self.fault_command && self.fault_remaining > 0 {
                    self.fault_remaining -= 1;
                    if self.fault_remaining == 0 {
                        self.status = -1;
                        self.io_failed = true;
                        self.pending = true;
                        return Some(());
                    }
                }
                if value == 2 {
                    self.status = if self.flush().is_ok() { 0 } else { -1 };
                    if self.status < 0 { self.io_failed = true; }
                    if self.drive == 0 && self.status == 0 { self.fault_armed = true; }
                    self.pending = true;
                    return Some(());
                }
                // The sign of the command picks its direction, the way SHF's
                // amount picks its own: +1 reads in, -1 writes out, 0 idles.
                if value == 0 {
                    return Some(());
                }
                if value != 1 && value != -1 {
                    self.status = -1;
                    self.io_failed = true;
                    self.pending = true;
                    return Some(());
                }
                if self.sector < 0 || self.sector >= self.sector_count() {
                    self.status = -1;
                    self.io_failed = true;
                    self.pending = true;
                    return Some(());
                }
                let start = (self.sector * self.sector_trytes) as usize;
                let end = start + self.sector_trytes as usize;
                self.transfer = Some(Transfer {
                    address: self.address,
                    sector: self.sector,
                    trytes: self.sector_trytes,
                    into_ram: (value > 0).then(|| self.current()[start..end].to_vec()),
                });
                self.status = 0;
                self.pending = true;
            }
            6 => self.irq_enable = value == 1,
            7 => self.pending = false,
            8 => {
                if value >= 0 && (value as usize) < self.drives.len() {
                    self.drive = value;
                }
            }
            _ => return None,
        }
        Some(())
    }

    fn asserting(&self) -> bool {
        self.irq_enable && self.pending
    }

    fn take_transfer(&mut self) -> Option<Transfer> {
        self.transfer.take()
    }

    fn deliver(&mut self, sector: i64, data: &[i16]) {
        let start = (sector * self.sector_trytes) as usize;
        let drive = self.drive as usize;
        if start + data.len() <= self.drives[drive].len() {
            let target = &mut self.drives[drive][start..start + data.len()];
            // A duplicate can still be waiting for its first successful
            // barrier. Leave any existing dirty entry intact.
            if target != data {
                target.copy_from_slice(data);
                self.dirty[drive].insert(sector);
            }
        } else {
            self.status = -1;
            self.io_failed = true;
        }
    }

    fn save(&self) -> Vec<i64> {
        // The image goes too: a machine restored against a different disk is
        // a different machine, and would fail in ways nothing could explain.
        let mut state = vec![
            self.sector_trytes,
            self.sector,
            self.address,
            self.status,
            self.irq_enable as i64,
            self.pending as i64,
            self.drive,
            self.drives[0].len() as i64,
            self.fault_command,
            self.fault_remaining,
            self.fault_armed as i64,
            self.io_failed as i64,
            self.persisted_bytes as i64,
        ];
        state.extend(self.drives[0].iter().map(|&t| t as i64));
        state.extend(self.drives[1].iter().map(|&t| t as i64));
        state
    }

    fn load(&mut self, state: &[i64]) {
        if state.len() < 13 {
            return;
        }
        self.sector_trytes = state[0];
        self.sector = state[1];
        self.address = state[2];
        self.status = state[3];
        self.irq_enable = state[4] != 0;
        self.pending = state[5] != 0;
        self.drive = state[6];
        self.fault_command = state[8];
        self.fault_remaining = state[9];
        self.fault_armed = state[10] != 0;
        self.io_failed = state[11] != 0;
        self.persisted_bytes = state[12] as u64;
        let first = (state[7] as usize).min(state.len() - 13);
        self.drives[0] = state[13..13 + first].iter().map(|&v| v as i16).collect();
        self.drives[1] = state[13 + first..].iter().map(|&v| v as i16).collect();
        // A resumed snapshot starts with an atomic checkpoint of its complete
        // working image before incremental writes resume. Never lose dirty log
        // sectors by restoring against an unrelated or older backing file.
        self.needs_full = [true; 2];
        #[cfg(not(target_arch = "wasm32"))]
        { self.in_place = false; }
        self.dirty = Default::default();
    }
}

// ─── machine description ────────────────────────────────────

/// Answers the one question an OS cannot answer for itself: how big is this
/// machine. Probing memory to find its end means writing somewhere to see
/// whether it answers, and if it does, something has just been destroyed.
pub struct MachineInfo {
    ram_trytes: i64,
    rescue: bool,
}

// ─── entropy ───────────────────────────────────────────────────────────────

/// A word nobody can predict.
///
/// Not something a program can work out for itself: same ROM, same disk, same
/// instructions, same answers, which is what makes this machine testable and
/// exactly why it cannot generate a secret. So the hardware provides one, as
/// every machine that has ever done cryptography has.
///
/// Native machines use the operating system's random source. Explicit seeds
/// select a reproducible test sequence and must not be used for real secrets.
/// The raw WASM interface has no system entropy source and fails closed.
pub struct Entropy {
    state: u64,
    deterministic: bool,
}

impl Entropy {
    /// 3^27, the number of values a word can hold.
    const VALUES: i64 = 7_625_597_484_987;

    pub fn new(seed: u64) -> Self {
        // Zero is a fixed point of the mixer below, and a front end that was
        // given `--seed 0` means "the first seed", not "no randomness".
        Self { state: seed ^ 0x9E37_79B9_7F4A_7C15, deterministic: true }
    }

    pub fn system() -> Self { Self { state: 0, deterministic: false } }

    /// splitmix64: a counter and a strong mixer. Small, well studied, and it
    /// needs no state beyond the counter -- which matters because this device
    /// is part of a snapshot.
    fn next(&mut self) -> Option<u64> {
        if !self.deterministic {
            #[cfg(not(target_arch = "wasm32"))]
            {
                let mut bytes = [0; 8];
                getrandom::fill(&mut bytes).ok()?;
                return Some(u64::from_le_bytes(bytes));
            }
            #[cfg(target_arch = "wasm32")]
            return None; // no OS source wired into the raw WASM interface
        }
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        Some(z ^ (z >> 31))
    }

    /// A word, uniform across every value one can hold. Rejection rather than
    /// a remainder: the remainder would favour the low end of the range by a
    /// part in ten million, which is not much and is not uniform either.
    fn word(&mut self) -> Option<i64> {
        let limit = u64::MAX - (u64::MAX % Self::VALUES as u64);
        loop {
            let drawn = self.next()?;
            if drawn < limit {
                return Some((drawn % Self::VALUES as u64) as i64 - (Self::VALUES - 1) / 2);
            }
        }
    }
}

impl Device for Entropy {
    fn slot(&self) -> i64 {
        dev::ENTROPY_SLOT
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => self.word(),
            _ => None,
        }
    }

    fn write(&mut self, _index: i64, _value: i64) -> Option<()> {
        None
    }

    fn save(&self) -> Vec<i64> {
        // Two halves, because a word does not hold sixty-four bits. A snapshot
        // that forgot this would hand the restored machine the same keys it
        // had already used.
        vec![(self.state >> 32) as i64, (self.state & 0xFFFF_FFFF) as i64, self.deterministic as i64]
    }

    fn load(&mut self, state: &[i64]) {
        if let [high, low, deterministic] = state {
            self.state = ((*high as u64) << 32) | (*low as u64 & 0xFFFF_FFFF);
            self.deterministic = *deterministic == 1;
        }
    }
}

impl MachineInfo {
    pub fn new(ram_trytes: i64) -> Self {
        Self { ram_trytes, rescue: false }
    }
    pub fn set_rescue(&mut self, rescue: bool) { self.rescue = rescue; }
}

impl Device for MachineInfo {
    fn slot(&self) -> i64 {
        9
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.ram_trytes),
            1 => Some(self.rescue as i64),
            _ => None,
        }
    }

    fn write(&mut self, _index: i64, _value: i64) -> Option<()> {
        None
    }

    fn save(&self) -> Vec<i64> { vec![self.ram_trytes, self.rescue as i64] }
    fn load(&mut self, state: &[i64]) {
        if state.len() == 2 { self.ram_trytes = state[0]; self.rescue = state[1] != 0; }
    }
}

// ─── real-time clock ───────────────────────────────────────────────────────

pub struct Rtc {
    wall: Option<std::time::Instant>,
    base: i128,
    elapsed_offset_ms: i128,
    now_ns: i128,
    latched_high: i64,
}

impl Rtc {
    /// Takes the time it starts at rather than reading the host clock, so a
    /// run stays reproducible, and then counts with the machine's own clock --
    /// which advances a fixed amount per instruction. Time passes, and it
    /// passes the same way every run.
    ///
    /// Interactive graphical sessions use `wall_clock` instead.
    pub fn new(unix_seconds: i128) -> Self {
        Self {
            wall: None,
            base: unix_seconds,
            elapsed_offset_ms: 0,
            now_ns: 0,
            latched_high: 0,
        }
    }

    /// Interactive hardware follows elapsed host time, independent of CPU speed.
    pub fn wall_clock(unix_seconds: i128) -> Self {
        let mut clock = Self::new(unix_seconds);
        clock.wall = Some(std::time::Instant::now());
        clock
    }

    fn elapsed_ms(&self) -> i128 {
        match self.wall {
            Some(start) => start.elapsed().as_millis() as i128,
            None => self.elapsed_offset_ms + self.now_ns / 1_000_000,
        }
    }

    fn seconds(&self) -> i128 {
        self.base + self.elapsed_ms() / 1000
    }
}

impl Device for Rtc {
    fn slot(&self) -> i64 {
        3
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        let modulus = t27_core::POW3[t27_core::WORD_TRITS] as i128;
        match index {
            0 => {
                let seconds = self.seconds();
                let low = t27_core::wrap_word((seconds % modulus) as i64);
                self.latched_high = ((seconds - low as i128) / modulus) as i64;
                Some(low)
            }
            1 => Some(self.latched_high),
            2 => Some(t27_core::wrap_word(self.elapsed_ms() as i64)),
            _ => None,
        }
    }

    fn write(&mut self, _index: i64, _value: i64) -> Option<()> {
        None
    }

    fn keeps_time(&self) -> bool {
        true
    }

    fn tick(&mut self, now_ns: i128) -> bool {
        self.now_ns = now_ns;
        false                          // a clock asserts nothing
    }

    fn save(&self) -> Vec<i64> {
        // Freeze the observed time into the snapshot's deterministic timeline.
        vec![
            self.base as i64,
            self.latched_high,
            (self.elapsed_ms() - self.now_ns / 1_000_000) as i64,
        ]
    }

    fn load(&mut self, state: &[i64]) {
        if state.len() >= 2 {
            self.wall = None;
            self.base = state[0] as i128;
            self.elapsed_offset_ms = state.get(2).copied().unwrap_or(0) as i128;
            self.latched_high = state[1];
        }
    }
}

// ─── host bridge ───────────────────────────────────────────────────────────

/// Debug only. Nothing a real machine would have, and nothing an OS may rely
/// on — it exists so tests can report a status and so guest code can drop into
/// the debugger.
#[derive(Default)]
pub struct HostBridge {
    pub exit: Option<i64>,
    pub log: String,
    pub breakpoint_requested: bool,
    /// The guest has nothing to run. Raised by a write to IDLE and taken by the
    /// machine, which stops the run so the front end gets a turn.
    pub idle: bool,
}

impl Device for HostBridge {
    fn slot(&self) -> i64 {
        4
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, _index: i64) -> Option<i64> {
        None
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            0 => self.exit = Some(value),
            1 => {
                if let Some(c) = u32::try_from(value).ok().and_then(char::from_u32) {
                    self.log.push(c);
                }
            }
            2 => self.breakpoint_requested = true,
            // Nothing to run. This used to sleep a millisecond here, inside
            // the machine's own step loop -- which meant a front end could not
            // look at the keyboard until the guest had spent its whole budget
            // of steps, and at a prompt the guest spends that budget entirely
            // on idling. A second of it, every frame.
            //
            // Idling is a yield, not a sleep. The machine stops, the front end
            // deals with whatever has arrived, and waiting is its business.
            3 => self.idle = true,
            _ => return None,
        }
        Some(())
    }

    fn exit_request(&self) -> Option<i64> {
        self.exit
    }

    fn take_idle(&mut self) -> bool {
        std::mem::take(&mut self.idle)
    }
}

#[cfg(test)]
mod rtc_wall_tests {
    use super::*;
    #[test]
    fn deterministic_elapsed_time_uses_full_machine_counter() {
        let mut clock = Rtc::new(123);
        clock.tick(3_600_000_999_999);
        assert_eq!(clock.read(2), Some(3_600_000));
        clock.tick(3_600_001_000_000);
        assert_eq!(clock.read(2), Some(3_600_001));
        assert_eq!(clock.read(0), Some(3723));
    }

    #[test]
    fn wall_clock_ignores_emulated_cpu_speed_and_snapshots_as_deterministic() {
        let mut clock = Rtc::wall_clock(1_800_000_000);
        clock.wall = Some(std::time::Instant::now() - std::time::Duration::from_secs(65));
        clock.tick(9_000_000_000_000);
        let elapsed = clock.read(2).unwrap();
        assert!((65_000..70_000).contains(&elapsed));
        let seconds = clock.read(0).unwrap();
        assert!((1_800_000_065..1_800_000_070).contains(&seconds));
        let state = clock.save();
        let mut restored = Rtc::new(0);
        restored.load(&state);
        restored.tick(9_000_000_000_000);
        let saved = restored.read(2).unwrap();
        assert!((elapsed..elapsed + 2000).contains(&saved));
        restored.tick(9_000_029_000_000);
        assert_eq!(restored.read(2), Some(saved + 29));
        assert!((seconds..seconds + 2).contains(&restored.read(0).unwrap()));
        restored.tick(9_001_000_000_000);
        assert!((seconds + 1..seconds + 3).contains(&restored.read(0).unwrap()));
    }
}
