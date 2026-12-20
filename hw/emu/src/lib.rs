//! The T27 machine.
//!
//! Instruction *semantics* live here and nowhere else — `t27-core` knows only
//! encodings, and `tools/` never sees this crate at all (LAYOUT.md §2).
//!
//! Plain interpretive dispatch, deliberately. No JIT, no threaded code, no
//! clever dispatch until a profile says otherwise (PROJECT.md §4).

pub mod alu;
pub mod devices;
pub mod history;
pub mod modem;
pub mod net;
pub mod paging;
#[cfg(feature = "profile")]
pub mod profile;
pub mod screen;
pub mod snapshot;
#[cfg(not(target_arch = "wasm32"))]
pub mod storage;

use devices::{Device, NANOSECONDS_PER_STEP};
use t27_core::isa::{self, cause, op, sysreg};
use t27_core::{Operands, decode, format_trits, register_index, sign, wrap_tryte};

pub use devices::{
    Block, BufferConsole, Console, Entropy, HostBridge, MachineInfo, NullConsole, Rtc, Serial,
    Timer,
};
pub use history::{Change, History};
pub use modem::{Line, Modem};
#[cfg(not(target_arch = "wasm32"))]
pub use modem::TcpLine;
pub use net::{Net, Wire};
#[cfg(not(target_arch = "wasm32"))]
pub use net::UdpWire;
pub use paging::{Access, Entry};
pub use screen::{Blitter, Framebuffer, Keyboard, Mouse};

pub const DEFAULT_RAM_TRYTES: usize = 43_046_721; // 3^16, ≈82 MiB of host memory

/// The page instructions are coming from, and where it sits in RAM.
///
/// `stamp` is what the translation depended on: the mode and the page table
/// root. A different address space is a different answer to the same address,
/// and this is how the cache knows it is looking at one.
#[derive(Clone, Copy)]
struct CodePage {
    /// Virtual address of offset zero, so hits need no page division.
    center: i64,
    stamp: (i64, i64),
    /// RAM index of offset zero. Offsets are centred, so this is the middle.
    base: i64,
}

/// How many decoded instructions to keep. A power of two so the index is a
/// mask; 4,096 is a few hundred kilobytes and more than any loop here needs.
const DECODE_SLOTS: usize = 4096;

#[derive(Clone, Copy)]
struct DecodeSlot {
    word: i64,
    def: Option<&'static isa::InsnDef>,
    ops: t27_core::Operands,
}

impl DecodeSlot {
    const EMPTY: Self = Self {
        // No instruction word can be this: it is outside the word range.
        word: i64::MIN,
        def: None,
        ops: t27_core::Operands {
            rd: 0,
            rs1: 0,
            rs2: 0,
            imm: 0,
            off_neg: 0,
            off_zero: 0,
            off_pos: 0,
        },
    };
}

/// Which slot a word belongs in. Multiplying by an odd constant and taking the
/// top bits spreads words that differ only in their low trits, which
/// consecutive instructions mostly do.
#[inline]
fn decode_slot_of(word: i64) -> usize {
    let mixed = (word as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15);
    (mixed >> (64 - DECODE_SLOTS.trailing_zeros())) as usize
}

/// 3^9, written where the compiler can see it is a constant.
const TRYTE_MODULUS: i64 = 19_683;
const TRYTE_HALF: i64 = (TRYTE_MODULUS - 1) / 2;

/// Three trytes in memory order into the word they spell.
#[inline]
fn word_from(trytes: &[i16]) -> i64 {
    trytes[0] as i64
        + trytes[1] as i64 * TRYTE_MODULUS
        + trytes[2] as i64 * TRYTE_MODULUS * TRYTE_MODULUS
}

/// The least significant tryte of a word, balanced.
#[inline]
fn centred_tryte(value: i64) -> i64 {
    let mut tryte = value % TRYTE_MODULUS;
    if tryte > TRYTE_HALF {
        tryte -= TRYTE_MODULUS;
    } else if tryte < -TRYTE_HALF {
        tryte += TRYTE_MODULUS;
    }
    tryte
}

/// A trap the guest may handle: a cause, a value, and where to resume.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Trap {
    pub cause: i64,
    pub tval: i64,
    pub resume: i64,
}

/// Something the *host* has to deal with, because the guest cannot.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Fault {
    /// A trap arrived with no handler installed (`TVEC` is zero).
    Unhandled { cause: i64, tval: i64, pc: i64 },
    StepLimit { steps: u64 },
}

impl std::fmt::Display for Fault {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Fault::Unhandled { cause, tval, pc } => write!(
                f,
                "{} at {pc} (TVAL {tval}), and no handler is installed",
                isa::cause_name(*cause)
            ),
            Fault::StepLimit { steps } => write!(f, "step limit reached after {steps} steps"),
        }
    }
}

impl std::error::Error for Fault {}

pub struct Machine {
    pub regs: [i64; isa::REGISTERS],
    pub sys: [i64; sysreg::COUNT],
    pub pc: i64,
    pub halted: bool,
    pub steps: u64,
    /// Set when the host bridge asks the machine to stop.
    pub exit_status: Option<i64>,
    /// The guest has nothing to run and has asked to be left until something
    /// arrives. `run` returns as soon as this is set; how long to wait then is
    /// the front end's business.
    pub idle: bool,
    display_flushed: bool,
    /// How many times each instruction has run, indexed by `InsnDef::index`.
    pub executed: [u64; isa::INSNS.len()],
    #[cfg(feature = "profile")]
    pub profile: profile::Profile,
    ram: Vec<i16>, // one tryte per slot; ±9,841 fits comfortably
    display: DisplayWrites,
    /// One entry per device slot. `IP` has exactly one trit per entry, which
    /// is why the slot count and the word width are the same number.
    slots: Vec<Option<Box<dyn Device>>>,
    /// Time is a fixed amount per instruction, so it is not kept -- it is
    /// worked out from the step count whenever anybody asks. Adding to an
    /// i128 on every instruction, to produce a number almost nothing reads,
    /// was costing more than some instructions cost to execute.
    ///
    /// This is what waiting adds: the guest gave up its slice and time passed
    /// while it did, and no instructions ran to account for it.
    waited_ns: i128,
    history: Option<History>,
    /// Which slots hold a device that keeps time, so the step loop does not
    /// have to ask the ones that do not.
    ticking: Vec<usize>,
    /// Where the last instruction was fetched from, so the next one -- three
    /// trytes along, and nearly always in the same page -- costs an array read
    /// instead of a walk of the TLB and a bounds check.
    code_page: Option<CodePage>,
    /// Instructions already taken apart, by the word they were taken from.
    ///
    /// Decoding pulls four or five fields out of a word, and each is two
    /// divisions; a loop decodes the same handful of words a million times
    /// over. The key is the word rather than the address, so the same
    /// instruction anywhere in any program is decoded once -- and because a
    /// hit is confirmed by comparing the word, code that rewrites itself
    /// simply misses. Nothing has to be invalidated, ever.
    decoded: Box<[DecodeSlot]>,
    /// The step at which some device wants a tick. Until then the step loop
    /// compares a counter and moves on.
    tick_due_steps: u64,
    tick_due_ns: i128,
    /// Which device is asserting, and whether that has to be worked out again.
    /// Anything that could change it says so; nothing else is asked.
    irq_stale: bool,
    irq_slot: Option<i64>,
    /// What the last walk found, one slot per virtual page modulo the size.
    /// Emptied whenever PTROOT is written, which is the only way the mappings
    /// in force can change while a process is running.
    tlb: Vec<Option<Cached>>,
}

/// How many translations to remember. Direct mapped: a process touches its
/// code, its stack and its data, and three pages is not many.
const TLB_SLOTS: usize = 81;

// Only the native display opts in. One flag covers 256 adjacent pixels.
// A span may start outside the display and still end inside it.
const DISPLAY_CHUNK: usize = 512;

#[derive(Default)]
struct DisplayWrites {
    start: usize,
    end: usize,
    changed: Vec<bool>,
    written: u64,
}

impl DisplayWrites {
    #[inline]
    fn mark(&mut self, start: usize, end: usize) {
        if start < self.end && end > self.start && start < end {
            self.written += (end.min(self.end) - start.max(self.start)) as u64;
            let first = start.saturating_sub(self.start) / DISPLAY_CHUNK;
            let last = (end.min(self.end) - self.start - 1) / DISPLAY_CHUNK;
            self.changed[first..=last].fill(true);
        }
    }
}

#[derive(Clone, Copy)]
struct Cached {
    page: i64,
    entry: Entry,
}

impl Machine {
    pub fn new(ram_trytes: usize) -> Self {
        Self {
            regs: [0; isa::REGISTERS],
            sys: {
                let mut sys = [0; sysreg::COUNT];
                // A machine starts in kernel mode. Zero is the reserved
                // middle level, so it cannot be the default.
                sys[sysreg::MODE as usize] = isa::mmu::KERNEL;
                sys
            },
            pc: 0,
            halted: false,
            steps: 0,
            idle: false,
            display_flushed: false,
            exit_status: None,
            executed: [0; isa::INSNS.len()],
            #[cfg(feature = "profile")]
            profile: profile::Profile::default(),
            ram: vec![0; ram_trytes],
            display: DisplayWrites::default(),
            slots: (0..t27_core::WORD_TRITS).map(|_| None).collect(),
            waited_ns: 0,
            ticking: Vec::new(),
            code_page: None,
            decoded: vec![DecodeSlot::EMPTY; DECODE_SLOTS].into_boxed_slice(),
            tick_due_steps: 0,
            tick_due_ns: 0,
            irq_stale: true,
            irq_slot: None,
            tlb: vec![None; TLB_SLOTS],
            history: None,
        }
    }

    /// The usual set: console, timer, disk, clock, host bridge.
    pub fn standard(ram_trytes: usize, console: Box<dyn Console>, disk: Block) -> Self {
        let mut machine = Self::new(ram_trytes);
        machine.attach(Box::new(Serial::new(console)));
        machine.attach(Box::new(Timer::default()));
        machine.attach(Box::new(disk));
        machine.attach(Box::new(Rtc::new(0)));
        let trytes = machine.ram.len() as i64;
        machine.attach(Box::new(MachineInfo::new(trytes)));
        machine.attach(Box::new(HostBridge::default()));
        machine.attach(Box::new(Framebuffer::new(
            screen::DEFAULT_WIDTH,
            screen::DEFAULT_HEIGHT,
        )));
        machine.attach(Box::new(Blitter::default()));
        machine.attach(Box::new(Keyboard::default()));
        machine.attach(Box::new(Mouse::default()));
        // The hardware is always there and the wire usually is not, so that a
        // guest can tell an unplugged machine from one whose kernel was built
        // before there was a network at all.
        machine.attach(Box::new(net::Net::unattached(isa::net::MTU_TRYTES)));
        // The modem is hardware too, and what it is plugged into is a front
        // end's business: a machine with nothing on the other end refuses to
        // dial, which is a state the guest has to handle anyway.
        machine.attach(Box::new(modem::Modem::new()));
        machine.attach(Box::new(Entropy::system()));
        machine
    }

    /// The seed the entropy device draws from. A test that replays a recorded
    /// conversation needs the client's ephemeral key to come out the same way
    /// twice; ordinary native runs use the operating system's random source.
    pub fn seed_entropy(&mut self, seed: u64) {
        if let Some(source) = self.device_as::<Entropy>(isa::dev::ENTROPY_SLOT as usize) {
            *source = Entropy::new(seed);
        }
    }

    /// Plug a line into the modem. Native front ends give it a real socket.
    pub fn attach_line(&mut self, factory: fn() -> Box<dyn modem::Line>) {
        if let Some(device) = self.device_as::<modem::Modem>(isa::dev::MODEM_SLOT as usize) {
            device.attach(factory);
        }
    }

    /// Put this machine on a segment: it listens on `port` and every frame it
    /// sends goes to each of `peers`.
    ///
    /// A front end's whole part in the network. What travels on the wire, and
    /// what any of it means, is decided by guest code.
    #[cfg(not(target_arch = "wasm32"))]
    pub fn attach_wire(
        &mut self,
        port: u16,
        peers: &[String],
        hardware: (i64, i64),
    ) -> std::io::Result<()> {
        let wire = net::UdpWire::bind(port, peers, isa::net::MTU_TRYTES)?;
        if let Some(link) = self.device_as::<net::Net>(isa::dev::NET_SLOT as usize) {
            link.attach(Box::new(wire), hardware);
        }
        Ok(())
    }

    /// Ask the wire for anything that has arrived. A front end about to wait
    /// calls this, so a machine idling at a prompt still hears the network.
    pub fn pump_wire(&mut self) {
        if let Some(link) = self.device_as::<net::Net>(isa::dev::NET_SLOT as usize) {
            link.pump();
        }
    }

    /// Borrow an attached device as its concrete type — for a front end that
    /// has to feed it events or read what the guest painted.
    pub fn device_as<T: 'static>(&mut self, slot: usize) -> Option<&mut T> {
        // Whatever the caller does with this, it may raise or drop a line.
        self.irq_stale = true;
        self.slots
            .get_mut(slot)?
            .as_mut()?
            .as_any_mut()
            .downcast_mut::<T>()
    }

    pub fn attach(&mut self, device: Box<dyn Device>) {
        self.irq_stale = true;
        self.tick_due_steps = self.steps;   // it may want ticking at once
        let slot = device.slot() as usize;
        if device.keeps_time() {
            self.ticking.push(slot);
        }
        self.slots[slot] = Some(device);
    }

    pub fn ram_trytes(&self) -> usize {
        self.ram.len()
    }

    pub fn now_ns(&self) -> i128 {
        self.waited_ns + self.steps as i128 * NANOSECONDS_PER_STEP
    }

    // ─── what a snapshot needs to reach ────────────────────────────────────

    pub(crate) fn ram_slice(&self) -> &[i16] {
        &self.ram
    }

    pub(crate) fn replace_ram(&mut self, ram: Vec<i16>) {
        self.ram = ram;
        self.display = DisplayWrites::default();
    }

    pub(crate) fn set_now_ns(&mut self, now_ns: i128) {
        self.waited_ns = now_ns - self.steps as i128 * NANOSECONDS_PER_STEP;
    }

    pub(crate) fn device_states(&self) -> Vec<(i64, Vec<i64>)> {
        self.slots
            .iter()
            .flatten()
            .map(|device| (device.slot(), device.save()))
            .filter(|(_, state)| !state.is_empty())
            .collect()
    }

    pub(crate) fn load_device_states(&mut self, states: &[(i64, Vec<i64>)]) {
        for (slot, state) in states {
            if let Ok(index) = usize::try_from(*slot)
                && let Some(Some(device)) = self.slots.get_mut(index)
            {
                device.load(state);
            }
        }
    }

    /// Start remembering what each instruction changes, so `step_back` works.
    /// Costs roughly 300 bytes per instruction retained.
    pub fn record_history(&mut self, depth: usize) {
        self.history = Some(History::new(depth));
    }

    pub fn history(&self) -> Option<&History> {
        self.history.as_ref()
    }

    /// Undo the last instruction. `None` if nothing is remembered.
    ///
    /// Restores registers, system registers and RAM. It does not un-print, or
    /// rewind a device — see the note in `history`.
    pub fn step_back(&mut self) -> Option<Change> {
        let change = self.history.as_mut()?.pop()?;
        if change.too_large {
            // One instruction changed more memory than the log will hold — a
            // full-screen blit, most likely. Everything older is unreliable
            // now that this one cannot be undone, so the log goes with it.
            if let Some(history) = &mut self.history {
                history.abandon();
            }
            return None;
        }
        // Memory is undone newest first, in case one instruction wrote the
        // same tryte twice.
        for (address, previous) in change.mem.iter().rev() {
            if let Ok(slot) = usize::try_from(*address)
                && slot < self.ram.len()
            {
                self.ram[slot] = *previous;
                self.display.mark(slot, slot + 1);
            }
        }
        self.regs = change.regs;
        self.sys = change.sys;
        self.pc = change.pc;
        self.steps = change.steps;
        self.halted = change.halted;
        self.set_now_ns(change.now_ns);
        Some(change)
    }

    /// Copy a flat image into RAM at `at`. A host-side error, not a guest trap.
    pub fn load(&mut self, image: &[i16], at: usize) -> Result<(), String> {
        let end = at + image.len();
        if end > self.ram.len() {
            return Err(format!(
                "image needs {end} trytes but RAM holds {}",
                self.ram.len()
            ));
        }
        self.ram[at..end].copy_from_slice(image);
        self.display.mark(at, end);
        Ok(())
    }

    // ─── memory ────────────────────────────────────────────────────────────
    //
    // Addresses are balanced, therefore signed, so the sign trit alone selects
    // between RAM and devices. No decoder, no hole in RAM (spec/devices.toml).

    fn trap(&self, cause: i64, tval: i64) -> Trap {
        // Faults resume at the faulting instruction, so a handler that fixes
        // the cause can simply return; one that cannot must advance EPC itself.
        Trap {
            cause,
            tval,
            resume: self.pc,
        }
    }

    fn ram_slot(&self, addr: i64) -> Result<usize, Trap> {
        usize::try_from(addr)
            .ok()
            .filter(|&i| i < self.ram.len())
            .ok_or_else(|| self.trap(cause::ADDRESS_FAULT, addr))
    }

    // ─── translation ───────────────────────────────────────────────────────

    pub fn mode(&self) -> i64 {
        self.sys[sysreg::MODE as usize]
    }

    fn in_user_mode(&self) -> bool {
        self.mode() == isa::mmu::USER
    }

    /// Virtual to physical. The kernel addresses memory directly: there is no
    /// reason for the code that manages page tables to be reached through
    /// them.
    pub fn flush_tlb(&mut self) {
        for slot in self.tlb.iter_mut() {
            *slot = None;
        }
        self.code_page = None;
    }

    /// What a translation depends on besides the address itself.
    #[inline]
    fn address_stamp(&self) -> (i64, i64) {
        (
            self.sys[sysreg::MODE as usize],
            self.sys[sysreg::PTROOT as usize],
        )
    }

    /// A write landing in the page instructions are coming from. Rare -- a
    /// program being loaded, and nothing else -- but it is the one thing that
    /// makes the remembered page wrong.
    #[inline]
    fn forget_code_page_if_written(&mut self, physical: i64) {
        const HIGHEST: i64 = (isa::mmu::PAGE_TRYTES - 1) / 2;
        if let Some(cached) = self.code_page
            && (physical - cached.base).abs() <= HIGHEST
        {
            self.code_page = None;
        }
    }

    pub fn translate(&mut self, address: i64, access: Access) -> Result<i64, Trap> {
        let root = self.sys[sysreg::PTROOT as usize];
        if !self.in_user_mode() || root == 0 {
            return Ok(address);
        }

        let (page, offset) = paging::split(address);

        // What the last walk of this page found. Without it every user-mode
        // access walks three levels, and each level is a word made of three
        // trytes -- about thirty memory operations to load one word, which is
        // most of what the emulator was doing.
        let line = page.rem_euclid(TLB_SLOTS as i64) as usize;
        if let Some(cached) = self.tlb[line]
            && cached.page == page
        {
            #[cfg(feature = "profile")]
            { self.profile.tlb_hits += 1; }
            if !cached.entry.user || !cached.entry.permits(access) {
                return Err(self.trap(cause::PAGE_FAULT, address));
            }
            return Ok(paging::join(cached.entry.ppn, offset));
        }

        #[cfg(feature = "profile")]
        { self.profile.tlb_misses += 1; }
        let mut table = root;
        for level in (0..isa::mmu::LEVELS).rev() {
            let slot = paging::entry_address(table, paging::index(page, level));
            let word = self.read_word_physical(slot)?;
            let entry = Entry::decode(word);
            match entry.kind {
                // -1 points at the next level down.
                -1 if level > 0 => table = entry.ppn * isa::mmu::PAGE_TRYTES,
                // +1 maps a page, but only at the last level: this machine has
                // no huge pages, and pretending otherwise would silently map
                // more than the kernel asked for.
                1 if level == 0 => {
                    self.tlb[line] = Some(Cached { page, entry });
                    if !entry.user || !entry.permits(access) {
                        return Err(self.trap(cause::PAGE_FAULT, address));
                    }
                    return Ok(paging::join(entry.ppn, offset));
                }
                _ => return Err(self.trap(cause::PAGE_FAULT, address)),
            }
        }
        Err(self.trap(cause::PAGE_FAULT, address))
    }

    /// Read a word without translating — for walking page tables, which are
    /// physical by definition.
    fn read_word_physical(&mut self, addr: i64) -> Result<i64, Trap> {
        let mut value = 0i64;
        for i in (0..isa::TRYTES_PER_WORD).rev() {
            let slot = self.ram_slot(addr + i)?;
            value = value * t27_core::POW3[isa::TRITS_PER_TRYTE as usize] + self.ram[slot] as i64;
        }
        Ok(value)
    }

    pub fn read_tryte(&mut self, addr: i64) -> Result<i64, Trap> {
        self.load_tryte(addr, Access::Read)
    }

    /// A run of physical memory, borrowed whole.
    ///
    /// For a front end presenting the screen: nearly two million trytes a
    /// frame, and reading them one at a time through the ordinary path -- with
    /// its translation, its bounds check and its Result -- cost a quarter of a
    /// second a frame and made the machine feel broken. Nothing else should
    /// use this; the guest's own accesses go through the MMU, which is the
    /// point of having one.
    pub fn physical_window(&self, start: i64, trytes: usize) -> Option<&[i16]> {
        let start = usize::try_from(start).ok()?;
        self.ram.get(start..start.checked_add(trytes)?)
    }

    /// Visit the physical framebuffer spans written since the previous flush.
    /// The first capture, a different range or a restore visits every span.
    /// The observer receives offsets in trytes relative to the frame start.
    /// Return the number of trytes written, including repeated writes.
    /// A new range starts tracking here, so has no prior writes to report.
    pub fn capture_display(
        &mut self, base: i64, len: usize, mut visit: impl FnMut(usize, &[i16]),
    ) -> Option<u64> {
        let start = usize::try_from(base).ok()?;
        let end = start.checked_add(len)?;
        let screen = self.ram.get(start..end)?;
        let display = &mut self.display;
        if display.start != start || display.end != end {
            display.start = start;
            display.end = end;
            display.changed = vec![true; len.div_ceil(DISPLAY_CHUNK)];
            display.written = 0;
        }
        for (index, changed) in display.changed.iter_mut().enumerate() {
            if *changed {
                let offset = index * DISPLAY_CHUNK;
                visit(offset, &screen[offset..len.min(offset + DISPLAY_CHUNK)]);
                *changed = false;
            }
        }
        Some(std::mem::take(&mut display.written))
    }

    fn load_tryte(&mut self, addr: i64, access: Access) -> Result<i64, Trap> {
        if addr < 0 {
            // Devices are the kernel's. A user program reaching for one is not
            // a page fault — there is no page — it is a privilege fault.
            if self.in_user_mode() {
                return Err(self.trap(cause::PRIVILEGE_FAULT, addr));
            }
            return self.device_read(addr);
        }
        let physical = self.translate(addr, access)?;
        Ok(self.ram[self.ram_slot(physical)?] as i64)
    }

    pub fn write_tryte(&mut self, addr: i64, value: i64) -> Result<(), Trap> {
        if addr < 0 {
            if self.in_user_mode() {
                return Err(self.trap(cause::PRIVILEGE_FAULT, addr));
            }
            return self.device_write(addr, value);
        }
        let physical = self.translate(addr, Access::Write)?;
        let slot = self.ram_slot(physical)?;
        if let Some(recorder) = &mut self.history {
            recorder.note_tryte(physical, self.ram[slot]);
        }
        self.ram[slot] = wrap_tryte(value) as i16;
        self.display.mark(slot, slot + 1);
        self.forget_code_page_if_written(physical);
        Ok(())
    }

    /// The three trytes of a word, when they are in one page and in RAM.
    ///
    /// A word is three trytes and the obvious loop translates each of them
    /// separately: three walks of the TLB, three bounds checks and three
    /// `Result`s to load one word, and an instruction loads at least one --
    /// its own. Pages are centred, so a word straddles a boundary exactly when
    /// its offset is within two of the top of the page, which is one word in
    /// every 6,561 and the one the kernel's page copy famously got wrong. That
    /// case falls through to the slow path rather than being assumed away.
    #[inline]
    fn contiguous(&mut self, addr: i64, access: Access) -> Result<Option<usize>, Trap> {
        const HIGHEST: i64 = (isa::mmu::PAGE_TRYTES - 1) / 2;
        let (_, offset) = paging::split(addr);
        if offset + (isa::TRYTES_PER_WORD - 1) > HIGHEST {
            return Ok(None);
        }
        let physical = self.translate(addr, access)?;
        let slot = self.ram_slot(physical)?;
        if slot + (isa::TRYTES_PER_WORD as usize) > self.ram.len() {
            return Ok(None);
        }
        Ok(Some(slot))
    }

    /// Little-endian by tryte: `word = m[a] + m[a+1]*3^9 + m[a+2]*3^18`.
    /// Each tryte is itself balanced, so the sum lands in word range exactly.
    pub fn read_word(&mut self, addr: i64) -> Result<i64, Trap> {
        if addr < 0 {
            if self.in_user_mode() {
                return Err(self.trap(cause::PRIVILEGE_FAULT, addr));
            }
            return self.device_read(addr);
        }
        if let Some(slot) = self.contiguous(addr, Access::Read)? {
            return Ok(word_from(&self.ram[slot..slot + isa::TRYTES_PER_WORD as usize]));
        }
        let mut value = 0i64;
        for i in (0..isa::TRYTES_PER_WORD).rev() {
            value =
                value * t27_core::POW3[isa::TRITS_PER_TRYTE as usize] + self.read_tryte(addr + i)?;
        }
        Ok(value)
    }

    pub fn write_word(&mut self, addr: i64, value: i64) -> Result<(), Trap> {
        if addr < 0 {
            if self.in_user_mode() {
                return Err(self.trap(cause::PRIVILEGE_FAULT, addr));
            }
            return self.device_write(addr, value);
        }
        // Split arithmetically rather than through a trit vector. `to_trits`
        // allocates, and this is the hot path of the whole emulator: a Vec per
        // word stored held the machine to about a million instructions a
        // second, which is twenty times slower than the number this project
        // used to justify building a blitter at all.
        if self.history.is_none()
            && let Some(slot) = self.contiguous(addr, Access::Write)?
        {
            let mut rest = t27_core::wrap_word(value);
            for i in 0..isa::TRYTES_PER_WORD as usize {
                let tryte = centred_tryte(rest);
                self.ram[slot + i] = tryte as i16;
                rest = (rest - tryte) / TRYTE_MODULUS;
            }
            self.display.mark(slot, slot + isa::TRYTES_PER_WORD as usize);
            self.forget_code_page_if_written(slot as i64);
            return Ok(());
        }
        let modulus = t27_core::POW3[isa::TRITS_PER_TRYTE as usize];
        let mut rest = t27_core::wrap_word(value);
        for i in 0..isa::TRYTES_PER_WORD {
            let mut tryte = rest % modulus;
            if tryte > (modulus - 1) / 2 {
                tryte -= modulus;
            } else if tryte < -((modulus - 1) / 2) {
                tryte += modulus;
            }
            self.write_tryte(addr + i, tryte)?;
            rest = (rest - tryte) / modulus;
        }
        Ok(())
    }

    // ─── devices ───────────────────────────────────────────────────────────

    /// Bring one device up to date, because the guest is about to ask it
    /// something. A device that keeps its own clock -- the timer, the RTC --
    /// answers from what it was last told the time was.
    fn touch_device(&mut self, slot: usize) {
        let now = self.now_ns();
        if let Some(device) = self.slots[slot].as_mut()
            && device.keeps_time()
            && device.tick(now)
        {
            self.irq_stale = true;
        }
        // Whatever the guest is about to do to it may move its deadline.
        self.tick_due_steps = self.steps;
    }

    fn device_at(&mut self, addr: i64) -> Result<(usize, i64), Trap> {
        let (slot, index) = devices::decode_address(addr);
        match usize::try_from(slot) {
            Ok(s) if s < self.slots.len() && self.slots[s].is_some() => Ok((s, index)),
            _ => Err(self.trap(cause::DEVICE_FAULT, addr)),
        }
    }

    /// Read an instruction. A page may permit reads and forbid execution.
    #[inline]
    fn fetch_word(&mut self, addr: i64) -> Result<i64, Trap> {
        if addr < 0 {
            return Err(self.trap(cause::PAGE_FAULT, addr));
        }
        const HIGHEST: i64 = (isa::mmu::PAGE_TRYTES - 1) / 2;
        if let Some(cached) = self.code_page {
            let offset = addr - cached.center;
            if (-HIGHEST..=HIGHEST - (isa::TRYTES_PER_WORD - 1)).contains(&offset)
                && cached.stamp == self.address_stamp() {
                let slot = (cached.base + offset) as usize;
                #[cfg(feature = "profile")]
                { self.profile.page_hits += 1; }
                return Ok(word_from(&self.ram[slot..slot + isa::TRYTES_PER_WORD as usize]));
            }
        }
        self.fetch_uncached(addr)
    }

    fn fetch_uncached(&mut self, addr: i64) -> Result<i64, Trap> {
        const HIGHEST: i64 = (isa::mmu::PAGE_TRYTES - 1) / 2;
        if let Some(slot) = self.contiguous(addr, Access::Fetch)? {
            let (_, offset) = paging::split(addr);
            let center = addr - offset;
            let base = slot as i64 - offset;
            // Only cache a span fully backed by RAM. Virtual page zero
            // starts at address zero since negative fetches always fault.
            if base >= center.min(HIGHEST) && base + HIGHEST < self.ram.len() as i64 {
                self.code_page = Some(CodePage { center, stamp: self.address_stamp(), base });
            }
            return Ok(word_from(&self.ram[slot..slot + isa::TRYTES_PER_WORD as usize]));
        }
        let mut value = 0i64;
        for i in (0..isa::TRYTES_PER_WORD).rev() {
            value = value * t27_core::POW3[isa::TRITS_PER_TRYTE as usize]
                + self.load_tryte(addr + i, Access::Fetch)?;
        }
        Ok(value)
    }

    fn device_read(&mut self, addr: i64) -> Result<i64, Trap> {
        self.irq_stale = true;         // reading a register can acknowledge one
        let (slot, index) = self.device_at(addr)?;
        self.touch_device(slot);
        match self.slots[slot].as_mut().expect("checked above").read(index) {
            Some(value) => Ok(value),
            None => Err(self.trap(cause::DEVICE_FAULT, addr)),
        }
    }

    fn device_write(&mut self, addr: i64, value: i64) -> Result<(), Trap> {
        self.irq_stale = true;
        let (slot, index) = self.device_at(addr)?;
        self.touch_device(slot);
        let accepted = self.slots[slot]
            .as_mut()
            .expect("checked above")
            .write(index, value);
        if accepted.is_none() {
            return Err(self.trap(cause::DEVICE_FAULT, addr));
        }
        if addr == isa::dev::FB_FLUSH {
            self.display_flushed = true;
        }
        {
            let device = self.slots[slot].as_mut().expect("checked above");
            if device.take_idle() {
                self.idle = true;
            }
            // A device can only ask to stop the machine as part of a write to
            // it, so this is the one place worth looking.
            if let Some(status) = device.exit_request() {
                self.exit_status = Some(status);
                self.halted = true;
            }
        }
        self.run_transfer(slot)?;
        self.run_blit(slot)
    }

    // Only bypass translation for complete, ordinary kernel RAM rows. The
    // scalar loop still handles partial faults, MMIO, tracing and colour keys.
    fn blit_ram_row(&mut self, blit: &screen::BlitRequest, to: i64, from: i64, backwards: bool) -> bool {
        if self.history.is_some() || self.in_user_mode() || (!blit.fill && blit.keyed) {
            return false;
        }
        let Some(len) = usize::try_from(blit.width).ok().and_then(|w| w.checked_mul(2)) else {
            return false;
        };
        if self.physical_window(to, len).is_none() {
            return false;
        }
        let dst = to as usize;
        if blit.upload {
            let Ok(width) = usize::try_from(blit.value) else { return false };
            let Some(bytes) = width.checked_mul(3) else { return false };
            if self.physical_window(from, bytes).is_none() { return false; }
            let src = from as usize;
            let columns = len / 2;
            // Advance the source by a rational step, keeping the remainder
            // across pixels so that fractional zoom never drifts.
            let mut index = src;
            let mut phase = 0;
            let step = width / columns * 3;
            let extra = width % columns;
            for at in (dst..dst + len).step_by(2) {
                self.ram[at] = self.ram[index];
                self.ram[at + 1] = self.ram[index + 1];
                index += step;
                phase += extra;
                if phase >= columns {
                    phase -= columns;
                    index += 3;
                }
            }
        } else if blit.fill {
            let pair = screen::pixel_trytes(blit.value);
            for pixel in self.ram[dst..dst + len].chunks_exact_mut(2) {
                pixel.copy_from_slice(&pair);
            }
        } else {
            if self.physical_window(from, len).is_none() {
                return false;
            }
            let src = from as usize;
            // Different strides can reverse the overlap direction mid-blit.
            if dst.abs_diff(src) < len && (dst > src) != backwards {
                return false;
            }
            self.ram.copy_within(src..src + len, dst);
        }
        self.display.mark(dst, dst + len);
        let half = (isa::mmu::PAGE_TRYTES - 1) / 2;
        if let Some(page) = self.code_page
            && to <= page.base + half && to + len as i64 > page.base - half
        {
            self.code_page = None;
        }
        true
    }

    /// Fill or copy a rectangle. Everything the system ever draws comes
    /// through here, which is why it exists: the same work in guest code is
    /// about four frames a second.
    fn run_blit(&mut self, slot: usize) -> Result<(), Trap> {
        let Some(blit) = self.slots[slot].as_mut().and_then(|d| d.take_blit()) else {
            return Ok(());
        };
        let per_pixel = t27_core::isa::pixel::TRYTES_PER_PIXEL;
        // A copy whose destination overlaps its source, and lies after it,
        // would read rows it had already written. Going backwards through both
        // makes the copy behave as though the whole source were taken first,
        // which is what scrolling a window's own contents needs: a picture
        // moved down is nine tenths of a picture already in the right place.
        // For a copy that does not overlap the direction makes no difference.
        let backwards = !blit.fill && blit.destination > blit.source;
        for step in 0..blit.height {
            let row = if backwards { blit.height - 1 - step } else { step };
            let to = blit.destination + row * blit.destination_stride;
            let from = blit.source + row * blit.source_stride;
            if self.blit_ram_row(&blit, to, from, backwards) {
                continue;
            }
            for across in 0..blit.width {
                let column = if backwards { blit.width - 1 - across } else { across };
                let at = to + column * per_pixel;
                if blit.fill {
                    self.write_pixel(at, blit.value)?;
                } else {
                    let offset = if blit.upload {
                        ((column as i128 * blit.value as i128) / blit.width as i128) as i64 * 3
                    } else {
                        column * per_pixel
                    };
                    let value = self.read_pixel(from + offset)?;
                    if !(blit.keyed && value == blit.key) {
                        self.write_pixel(at, value)?;
                    }
                }
            }
        }
        Ok(())
    }

    fn read_pixel(&mut self, at: i64) -> Result<i64, Trap> {
        let low = self.read_tryte(at)? as i16;
        let high = self.read_tryte(at + 1)? as i16;
        Ok(screen::pixel_value(low, high))
    }

    fn write_pixel(&mut self, at: i64, value: i64) -> Result<(), Trap> {
        let [low, high] = screen::pixel_trytes(value);
        self.write_tryte(at, low as i64)?;
        self.write_tryte(at + 1, high as i64)
    }

    /// Carry out a block move a device asked for. Devices cannot touch RAM —
    /// the machine owns it — so this is where a disk read actually lands.
    fn run_transfer(&mut self, slot: usize) -> Result<(), Trap> {
        let Some(transfer) = self.slots[slot].as_mut().and_then(|d| d.take_transfer()) else {
            return Ok(());
        };
        match transfer.into_ram {
            Some(data) => {
                for (i, tryte) in data.iter().enumerate() {
                    self.write_tryte(transfer.address + i as i64, *tryte as i64)?;
                }
            }
            None => {
                let mut data = Vec::with_capacity(transfer.trytes as usize);
                for i in 0..transfer.trytes {
                    data.push(self.read_tryte(transfer.address + i)? as i16);
                }
                if let Some(device) = self.slots[slot].as_mut() {
                    device.deliver(transfer.sector, &data);
                }
            }
        }
        Ok(())
    }

    /// One trit per slot, +1 where that slot is asserting.
    ///
    /// Summed rather than built as a trit vector: this is consulted on the way
    /// round every instruction, and a Vec here is an allocation per step.
    #[cfg(test)]
    pub fn pending_word_for_test(&self) -> i64 {
        self.pending_word()
    }

    fn pending_word(&self) -> i64 {
        (0..t27_core::WORD_TRITS)
            .filter(|&slot| {
                self.slots
                    .get(slot)
                    .and_then(|d| d.as_ref())
                    .is_some_and(|d| d.asserting())
            })
            .map(|slot| t27_core::POW3[slot])
            .sum()
    }

    /// The lowest slot with its line up, worked out again only when something
    /// that could have changed it says so: a tick that raised one, a register
    /// read or written, or the host reaching in to push a key.
    fn asserting_slot(&mut self) -> Option<i64> {
        #[cfg(feature = "profile")]
        { self.profile.irq_checks += 1; }
        if self.irq_stale {
            #[cfg(feature = "profile")]
            { self.profile.irq_scans += 1; }
            self.irq_slot = self.lowest_asserting();
            self.irq_stale = false;
        }
        self.irq_slot
    }

    /// Tick everything that keeps time, and work out when the next one is due.
    fn run_ticks(&mut self) {
        let now = self.now_ns();
        let mut soonest = i128::MAX;
        for i in 0..self.ticking.len() {
            let slot = self.ticking[i];
            if let Some(device) = self.slots[slot].as_mut() {
                if device.tick(now) {
                    self.irq_stale = true;
                }
                if let Some(next) = device.next_tick_ns() {
                    soonest = soonest.min(next);
                }
            }
        }
        self.tick_due_ns = soonest;
        self.set_tick_due();
    }

    /// The deadline as a step count, so the step loop compares two integers.
    fn set_tick_due(&mut self) {
        if self.tick_due_ns == i128::MAX {
            self.tick_due_steps = u64::MAX;
            return;
        }
        let ahead = self.tick_due_ns - self.now_ns();
        if ahead <= 0 {
            self.tick_due_steps = self.steps;
            return;
        }
        let steps = (ahead + NANOSECONDS_PER_STEP - 1) / NANOSECONDS_PER_STEP;
        self.tick_due_steps = self.steps.saturating_add(steps.max(1) as u64);
    }

    fn lowest_asserting(&self) -> Option<i64> {
        (0..self.slots.len())
            .find(|&slot| {
                self.slots[slot]
                    .as_ref()
                    .is_some_and(|device| device.asserting())
            })
            .map(|slot| slot as i64)
    }

    // ─── registers ─────────────────────────────────────────────────────────
    //
    // A register field is 3 trits and there are 27 registers, so every
    // encoding names a real one. There is no "illegal register" trap because
    // the machine cannot produce one.

    fn get(&self, encoded: i64) -> i64 {
        match register_index(encoded) {
            Some(0) | None => 0,
            Some(i) => self.regs[i],
        }
    }

    fn set(&mut self, encoded: i64, value: i64) {
        if let Some(i) = register_index(encoded)
            && i != 0
        {
            self.regs[i] = value;
        }
    }

    // ─── execution ─────────────────────────────────────────────────────────

    /// Keep the normal run loop free of trace snapshots. Both paths use
    /// exactly the same instruction, interrupt and trap handling.
    #[inline(always)]
    pub fn step(&mut self) -> Result<(), Fault> {
        if self.history.is_some() {
            return self.record_step();
        }
        self.step_inner()
    }

    #[inline(never)]
    fn record_step(&mut self) -> Result<(), Fault> {
        let now = self.now_ns();
        let recorder = self.history.as_mut().expect("recording is enabled");
        recorder.begin(self.pc, self.steps, self.halted, now, self.regs, self.sys);
        let outcome = self.step_inner();
        if let Some(recorder) = &mut self.history {
            recorder.commit();
        }
        outcome
    }

    #[inline(always)]
    fn step_inner(&mut self) -> Result<(), Fault> {
        // Time advances by a fixed amount per instruction rather than tracking
        // the host clock: determinism matters more than realism here, or the
        // same program would not produce the same trace twice. It is not added
        // up as it goes -- `now_ns()` multiplies when somebody asks.
        // Only the devices that keep time. This used to walk every slot and
        // make a virtual call into each, on every instruction, along with two
        // more sweeps below -- about thirty calls to run one instruction, and
        // most of what the emulator was actually doing.
        if self.steps >= self.tick_due_steps {
            self.run_ticks();
        }

        // An interrupt is taken *before* the instruction it interrupts, so
        // resuming means running that instruction, not skipping past it.
        //
        // Nothing asks the devices what they are asserting unless interrupts
        // are on. IP is worked out when somebody reads it instead.
        if self.sys[sysreg::IE as usize] == 1
            && let Some(slot) = self.asserting_slot()
        {
            self.sys[sysreg::IP as usize] = self.pending_word();
            let trap = Trap {
                cause: cause::INTERRUPT,
                tval: slot,
                resume: self.pc,
            };
            self.steps += 1;
            return self.take_trap(trap);
        }

        let single_step = self.mode() == isa::mmu::USER
            && self.sys[sysreg::USER_STEP as usize] == 1;
        let executed_pc = self.pc;
        let outcome = self.execute();
        self.steps += 1;

        match outcome {
            Ok(next) => {
                if single_step {
                    return self.take_trap(Trap {
                        cause: cause::DEBUG_STEP,
                        tval: executed_pc,
                        resume: next,
                    });
                }
                self.pc = next;
                Ok(())
            }
            Err(trap) => self.take_trap(trap),
        }
    }

    fn take_trap(&mut self, trap: Trap) -> Result<(), Fault> {
        self.sys[sysreg::USER_STEP as usize] = 0;
        let handler = self.sys[sysreg::TVEC as usize];
        if handler == 0 {
            return Err(Fault::Unhandled {
                cause: trap.cause,
                tval: trap.tval,
                pc: self.pc,
            });
        }
        self.sys[sysreg::EPC as usize] = trap.resume;
        self.sys[sysreg::CAUSE as usize] = trap.cause;
        self.sys[sysreg::TVAL as usize] = trap.tval;
        // Clearing IE is what stops a handler being interrupted by the very
        // device it is servicing. PIE remembers what to put back.
        self.sys[sysreg::PIE as usize] = self.sys[sysreg::IE as usize];
        self.sys[sysreg::IE as usize] = 0;
        // The handler runs in kernel mode whatever it interrupted, and PMODE
        // remembers where to go back to.
        self.sys[sysreg::PMODE as usize] = self.sys[sysreg::MODE as usize];
        self.sys[sysreg::MODE as usize] = isa::mmu::KERNEL;
        self.pc = handler;
        Ok(())
    }

    /// Execute one instruction, returning the next PC.
    #[inline(always)]
    fn execute(&mut self) -> Result<i64, Trap> {
        let word = self.fetch_word(self.pc)?;
        #[cfg(feature = "profile")]
        self.profile.fetched(self.address_stamp(), self.pc);
        let at = decode_slot_of(word);
        if self.decoded[at].word != word {
            #[cfg(feature = "profile")]
            { self.profile.decode_misses += 1; }
            let (def, ops) = match t27_core::decode_fast(word) {
                Some(pair) => pair,
                None => return Err(self.trap(cause::ILLEGAL_INSTRUCTION, word)),
            };
            self.decoded[at] = DecodeSlot { word, def: Some(def), ops };
        }
        let slot = self.decoded[at];
        let Some(def) = slot.def else {
            return Err(self.trap(cause::ILLEGAL_INSTRUCTION, word));
        };
        let o = slot.ops;
        self.executed[def.index] += 1;
        let next = self.pc + isa::TRYTES_PER_WORD;

        macro_rules! binary {
            ($f:expr) => {{
                let value = $f(self.get(o.rs1), self.get(o.rs2));
                self.set(o.rd, value);
            }};
        }

        match def.opcode {
            op::NOP => {}
            op::HALT => {
                // Stopping the machine is not a user program's decision.
                self.require_kernel(word)?;
                self.halted = true;
            }

            // arithmetic
            op::LDI => self.set(o.rd, o.imm),
            op::ADD => binary!(alu::add),
            op::SUB => binary!(alu::sub),
            op::ADDI => {
                let value = alu::add(self.get(o.rs1), o.imm);
                self.set(o.rd, value);
            }
            op::NEG => {
                let value = alu::neg(self.get(o.rs1));
                self.set(o.rd, value);
            }
            op::MUL => binary!(|a, b| alu::mul(a, b).0),
            op::MULH => binary!(|a, b| alu::mul(a, b).1),
            op::DIV | op::REM => {
                let (a, b) = (self.get(o.rs1), self.get(o.rs2));
                let Some((quotient, remainder)) = alu::div_rem(a, b) else {
                    return Err(self.trap(cause::DIVIDE_BY_ZERO, a));
                };
                self.set(
                    o.rd,
                    if def.opcode == op::DIV { quotient } else { remainder },
                );
            }
            op::CMP => binary!(alu::compare),
            op::SIGN => {
                let value = sign(self.get(o.rs1)) as i64;
                self.set(o.rd, value);
            }

            // tritwise and shifts
            op::TMIN => binary!(alu::trit_min),
            op::TMAX => binary!(alu::trit_max),
            op::TCONS => binary!(alu::trit_consensus),
            op::TANY => binary!(alu::trit_any),
            op::TMUL => binary!(alu::trit_mul),
            op::SHF => binary!(alu::shift),
            op::SHFI => {
                let value = alu::shift(self.get(o.rs1), o.imm);
                self.set(o.rd, value);
            }
            op::ROT => binary!(alu::rotate),
            op::ROTI => {
                let value = alu::rotate(self.get(o.rs1), o.imm);
                self.set(o.rd, value);
            }

            // memory
            op::LDW => {
                let value = self.read_word(self.get(o.rs1) + o.imm)?;
                self.set(o.rd, value);
            }
            op::STW => {
                let address = self.get(o.rs1) + o.imm;
                let value = self.get(o.rs2);
                self.write_word(address, value)?;
            }
            op::LDT => {
                // No sign extension: a balanced tryte is already signed, and
                // widening it to a word changes nothing.
                let value = self.read_tryte(self.get(o.rs1) + o.imm)?;
                self.set(o.rd, value);
            }
            op::STT => {
                let address = self.get(o.rs1) + o.imm;
                let value = self.get(o.rs2);
                self.write_tryte(address, value)?;
            }

            // control
            op::JMP => return Ok(o.imm),
            op::JAL => {
                self.set(o.rd, next);
                return Ok(o.imm);
            }
            op::JR => return Ok(self.get(o.rs1) + o.imm),
            op::JALR => {
                let target = self.get(o.rs1) + o.imm;
                self.set(o.rd, next);
                return Ok(target);
            }
            op::BR3 => {
                // The whole reason there is no flags register: the sign of a
                // balanced word picks one of three targets directly.
                let offset = match sign(self.get(o.rs1)) {
                    -1 => o.off_neg,
                    0 => o.off_zero,
                    _ => o.off_pos,
                };
                return Ok(next + offset * isa::TRYTES_PER_WORD);
            }

            // system
            op::TRAP => {
                return Err(Trap {
                    cause: cause::SYSCALL,
                    tval: o.imm,
                    resume: next, // a syscall resumes *after* the TRAP
                });
            }
            op::TRET => {
                self.require_kernel(word)?;
                self.sys[sysreg::IE as usize] = self.sys[sysreg::PIE as usize];
                self.sys[sysreg::MODE as usize] = self.sys[sysreg::PMODE as usize];
                return Ok(self.sys[sysreg::EPC as usize]);
            }
            op::RDSYS => {
                self.require_kernel(word)?;
                let index = self.sysreg_index(o.imm, word)?;
                // What the devices are asserting is worked out when somebody
                // asks, rather than on the way round every instruction.
                if index == sysreg::IP as usize {
                    self.sys[index] = self.pending_word();
                }
                let value = self.sys[index];
                self.set(o.rd, value);
            }
            op::WRSYS => {
                self.require_kernel(word)?;
                let index = self.sysreg_index(o.imm, word)?;
                // IP is the machine's own account of what the devices are
                // asserting; letting the guest write it could only ever be a
                // lie, so the write is accepted and discarded.
                if index != sysreg::IP as usize {
                    self.sys[index] = self.get(o.rs2);
                    // Changing which tables are in force retires what was
                    // remembered about the old ones. spec/mmu.toml: writing
                    // PTROOT is the flush, and it is the only one.
                    if index == sysreg::PTROOT as usize {
                        self.flush_tlb();
                    }
                }
            }

            _ => return Err(self.trap(cause::ILLEGAL_INSTRUCTION, word)),
        }

        Ok(next)
    }

    fn require_kernel(&self, word: i64) -> Result<(), Trap> {
        if self.in_user_mode() {
            return Err(self.trap(cause::PRIVILEGE_FAULT, word));
        }
        Ok(())
    }

    fn sysreg_index(&self, number: i64, word: i64) -> Result<usize, Trap> {
        usize::try_from(number)
            .ok()
            .filter(|&i| i < sysreg::COUNT)
            .ok_or_else(|| self.trap(cause::ILLEGAL_INSTRUCTION, word))
    }

    /// Run until HALT, an unhandled trap, or `max_steps`.
    /// Run until it halts, faults, spends `max_steps`, or has nothing to do.
    ///
    /// The last of those returns `Ok(())` with `idle` still set: the guest has
    /// asked to be left alone until something arrives, and how long to wait is
    /// the front end's decision, not the machine's.
    pub fn run(&mut self, max_steps: u64) -> Result<(), Fault> {
        self.run_observed::<false>(max_steps, |_| {})
    }

    /// Yield immediately after a guest display flush. The caller can present
    /// before subsequent work (such as disk sync) and resume the same budget.
    pub fn run_until_display(&mut self, max_steps: u64) -> Result<(), Fault> {
        self.run_observed::<true>(max_steps, |_| {})
    }

    /// Observe the machine after each successful step, including the step
    /// that yields for display or idle. An empty observer compiles away.
    pub fn run_observed<const DISPLAY: bool>(
        &mut self, max_steps: u64, mut observe: impl FnMut(&Self),
    ) -> Result<(), Fault> {
        self.idle = false;
        self.display_flushed = false;
        while !self.halted {
            if self.steps >= max_steps {
                return Err(Fault::StepLimit { steps: self.steps });
            }
            self.step()?;
            observe(self);
            if self.idle || (DISPLAY && self.display_flushed) {
                return Ok(());
            }
        }
        Ok(())
    }

    /// Charge the guest for waiting.
    ///
    /// Time here advances a fixed amount per instruction, which is what makes
    /// a run reproducible -- but it means that a guest which asks to be left
    /// alone stops time while it waits. A clock on a panel then never moves,
    /// and a program that asked to be woken in a quarter second waits for as
    /// many instructions as a quarter second would have taken, which on an idle
    /// machine is a very long time.
    ///
    /// So a front end that waits says how long it waited. Determinism survives
    /// because what is charged is a fixed amount per idle turn, and a scripted
    /// run has a fixed number of turns -- not because the host clock is read,
    /// which it is not.
    pub fn waited(&mut self, nanoseconds: i128) {
        self.waited_ns += nanoseconds;
        self.run_ticks();
    }

    /// Instructions this machine has never executed.
    pub fn unexecuted(&self) -> Vec<&'static str> {
        isa::INSNS
            .iter()
            .filter(|d| self.executed[d.index] == 0)
            .map(|d| d.mnemonic)
            .collect()
    }

    /// One decoded instruction, rendered for a trace or a disassembly line.
    pub fn disassemble(&mut self, addr: i64) -> String {
        let Ok(word) = self.read_word(addr) else {
            return format!("{addr}: <unreadable>");
        };
        match decode(word) {
            None => format!("{addr}: <{}>", format_trits(word, 27)),
            Some((def, o)) => {
                let args: Vec<String> = def
                    .operands
                    .iter()
                    .map(|name| render_operand(name, &o))
                    .collect();
                format!("{addr}: {} {}", def.mnemonic.to_lowercase(), args.join(", "))
            }
        }
    }
}

fn render_operand(name: &str, o: &Operands) -> String {
    let encoded = match name {
        "rd" => o.rd,
        "rs1" => o.rs1,
        "rs2" => o.rs2,
        "imm" => return o.imm.to_string(),
        "off_neg" => return format!("{:+}", o.off_neg),
        "off_zero" => return format!("{:+}", o.off_zero),
        "off_pos" => return format!("{:+}", o.off_pos),
        other => return other.to_string(),
    };
    match register_index(encoded) {
        Some(i) => isa::REGISTER_NAMES[i].to_string(),
        None => format!("r?{encoded}"),
    }
}

#[cfg(test)]
mod tests;
