//! Reverse execution, by remembering what each instruction changed.
//!
//! An undo log rather than periodic snapshots plus replay: stepping backwards
//! is then exact and costs nothing to compute, and the machine's whole
//! observable state per instruction is small — the registers, seven system
//! registers, and at most a sector of memory.
//!
//! **What it does not undo:** anything outside the machine. Characters already
//! printed stay printed, a sector already written stays written, and a device's
//! own state is not rewound. Reverse execution restores the *computation*, not
//! the world it talked to. That is worth knowing before trusting a backwards
//! step across an I/O instruction.

use t27_core::isa;

/// Everything one instruction changed.
#[derive(Clone)]
pub struct Change {
    pub pc: i64,
    pub steps: u64,
    pub halted: bool,
    pub now_ns: i128,
    pub regs: [i64; isa::REGISTERS],
    pub sys: [i64; isa::sysreg::COUNT],
    /// Address and previous value of every tryte written. Empty for the great
    /// majority of instructions, and an empty `Vec` does not allocate.
    pub mem: Vec<(i64, i16)>,
    /// This instruction changed too much memory to remember, so stepping back
    /// across it is refused rather than done wrongly.
    pub too_large: bool,
}

/// How many trytes one instruction may change before its undo record is
/// abandoned. A full-screen blit writes about 1.8 million, and remembering
/// every one of them for every step would exhaust memory in a few frames.
/// Refusing to record is honest; recording a partial change and pretending
/// otherwise would not be.
pub const MAX_TRYTES_PER_STEP: usize = 4096;

pub struct History {
    depth: usize,
    entries: std::collections::VecDeque<Change>,
    building: Option<Change>,
}

impl History {
    pub fn new(depth: usize) -> Self {
        Self {
            depth,
            entries: std::collections::VecDeque::new(),
            building: None,
        }
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn depth(&self) -> usize {
        self.depth
    }

    /// Begin recording the instruction about to run.
    pub fn begin(
        &mut self,
        pc: i64,
        steps: u64,
        halted: bool,
        now_ns: i128,
        regs: [i64; isa::REGISTERS],
        sys: [i64; isa::sysreg::COUNT],
    ) {
        self.building = Some(Change {
            pc,
            steps,
            halted,
            now_ns,
            regs,
            sys,
            mem: Vec::new(),
            too_large: false,
        });
    }

    /// Note a tryte's value *before* it is overwritten.
    pub fn note_tryte(&mut self, address: i64, previous: i16) {
        if let Some(change) = &mut self.building {
            if change.mem.len() >= MAX_TRYTES_PER_STEP {
                change.too_large = true;
                change.mem.clear();
                return;
            }
            if !change.too_large {
                change.mem.push((address, previous));
            }
        }
    }

    pub fn commit(&mut self) {
        if let Some(change) = self.building.take() {
            if self.entries.len() == self.depth {
                self.entries.pop_front();
            }
            self.entries.push_back(change);
        }
    }

    pub fn pop(&mut self) -> Option<Change> {
        self.entries.pop_back()
    }

    /// Everything older is unreliable once one step could not be recorded, so
    /// the whole log goes rather than half of it.
    pub fn abandon(&mut self) {
        self.entries.clear();
        self.building = None;
    }

    /// The oldest instruction still remembered, or `None` if nothing is.
    pub fn earliest_step(&self) -> Option<u64> {
        self.entries.front().map(|c| c.steps)
    }
}
