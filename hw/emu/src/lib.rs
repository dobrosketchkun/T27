//! The T27 machine.
//!
//! Instruction *semantics* live here and nowhere else — `t27-core` knows only
//! encodings, and `tools/` never sees this crate at all (LAYOUT.md §2).
//!
//! Plain interpretive dispatch, deliberately. No JIT, no threaded code, no
//! clever dispatch until a profile says otherwise (PROJECT.md §4).

pub mod alu;

use t27_core::isa::{self, cause, op, sysreg};
use t27_core::{Operands, decode, format_trits, register_index, sign, wrap_tryte};

pub const DEFAULT_RAM_TRYTES: usize = 43_046_721; // 3^16, ≈82 MiB of host memory

/// Anything the machine can talk to through the console device.
pub trait Console {
    /// One Unicode scalar. PROJECT.md §2: text is one word per character, so
    /// there is no encoding layer between here and the guest.
    fn transmit(&mut self, scalar: i64);
    fn receive(&mut self) -> i64 {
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
}

impl BufferConsole {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn text(&self) -> String {
        self.buffer.borrow().clone()
    }
}

impl Console for BufferConsole {
    fn transmit(&mut self, scalar: i64) {
        if let Some(c) = u32::try_from(scalar).ok().and_then(char::from_u32) {
            self.buffer.borrow_mut().push(c);
        }
    }
}

/// A trap the guest may handle: a cause, a value, and where to resume.
///
/// Public because it appears in the signatures of the memory accessors, which
/// a debugger front end will want.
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
    /// How many times each instruction has run, indexed by `InsnDef::index`.
    /// E1 requires the conformance suite to reach every opcode, and a claim
    /// like that is worth measuring rather than asserting.
    pub executed: [u64; isa::INSNS.len()],
    ram: Vec<i16>, // one tryte per slot; ±9,841 fits comfortably
    console: Box<dyn Console>,
}

impl Machine {
    pub fn new(ram_trytes: usize, console: Box<dyn Console>) -> Self {
        Self {
            regs: [0; isa::REGISTERS],
            sys: [0; sysreg::COUNT],
            pc: 0,
            halted: false,
            steps: 0,
            executed: [0; isa::INSNS.len()],
            ram: vec![0; ram_trytes],
            console,
        }
    }

    pub fn ram_trytes(&self) -> usize {
        self.ram.len()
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

    pub fn read_tryte(&mut self, addr: i64) -> Result<i64, Trap> {
        if addr < 0 {
            return self.device_read(addr);
        }
        Ok(self.ram[self.ram_slot(addr)?] as i64)
    }

    pub fn write_tryte(&mut self, addr: i64, value: i64) -> Result<(), Trap> {
        if addr < 0 {
            return self.device_write(addr, value);
        }
        let slot = self.ram_slot(addr)?;
        self.ram[slot] = wrap_tryte(value) as i16;
        Ok(())
    }

    /// Little-endian by tryte: `word = m[a] + m[a+1]*3^9 + m[a+2]*3^18`.
    /// Each tryte is itself balanced, so the sum lands in word range exactly.
    pub fn read_word(&mut self, addr: i64) -> Result<i64, Trap> {
        if addr < 0 {
            return self.device_read(addr);
        }
        let mut value = 0i64;
        for i in (0..isa::TRYTES_PER_WORD).rev() {
            value = value * t27_core::POW3[isa::TRITS_PER_TRYTE as usize] + self.read_tryte(addr + i)?;
        }
        Ok(value)
    }

    pub fn write_word(&mut self, addr: i64, value: i64) -> Result<(), Trap> {
        if addr < 0 {
            return self.device_write(addr, value);
        }
        let trits = t27_core::to_trits(value, isa::TRITS_PER_WORD as usize);
        for i in 0..isa::TRYTES_PER_WORD as usize {
            let lo = i * isa::TRITS_PER_TRYTE as usize;
            let tryte = t27_core::from_trits(&trits[lo..lo + isa::TRITS_PER_TRYTE as usize]);
            self.write_tryte(addr + i as i64, tryte)?;
        }
        Ok(())
    }

    fn device_read(&mut self, addr: i64) -> Result<i64, Trap> {
        match addr {
            isa::dev::SERIAL_DATA => Ok(self.console.receive()),
            _ => Err(self.trap(cause::DEVICE_FAULT, addr)),
        }
    }

    fn device_write(&mut self, addr: i64, value: i64) -> Result<(), Trap> {
        match addr {
            isa::dev::SERIAL_DATA => {
                self.console.transmit(value);
                Ok(())
            }
            _ => Err(self.trap(cause::DEVICE_FAULT, addr)),
        }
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

    pub fn step(&mut self) -> Result<(), Fault> {
        let outcome = self.execute();
        self.steps += 1;
        match outcome {
            Ok(next) => {
                self.pc = next;
                Ok(())
            }
            Err(trap) => self.take_trap(trap),
        }
    }

    fn take_trap(&mut self, trap: Trap) -> Result<(), Fault> {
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
        self.pc = handler;
        Ok(())
    }

    /// Execute one instruction, returning the next PC.
    fn execute(&mut self) -> Result<i64, Trap> {
        let word = self.read_word(self.pc)?;
        let Some((def, o)) = decode(word) else {
            return Err(self.trap(cause::ILLEGAL_INSTRUCTION, word));
        };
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
            op::HALT => self.halted = true,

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
                self.set(o.rd, if def.opcode == op::DIV { quotient } else { remainder });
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
            op::TRET => return Ok(self.sys[sysreg::EPC as usize]),
            op::RDSYS => {
                let value = self.sys[self.sysreg_index(o.imm, word)?];
                self.set(o.rd, value);
            }
            op::WRSYS => {
                let index = self.sysreg_index(o.imm, word)?;
                self.sys[index] = self.get(o.rs2);
            }

            _ => return Err(self.trap(cause::ILLEGAL_INSTRUCTION, word)),
        }

        Ok(next)
    }

    fn sysreg_index(&self, number: i64, word: i64) -> Result<usize, Trap> {
        usize::try_from(number)
            .ok()
            .filter(|&i| i < sysreg::COUNT)
            .ok_or_else(|| self.trap(cause::ILLEGAL_INSTRUCTION, word))
    }

    /// Run until HALT, an unhandled trap, or `max_steps`.
    pub fn run(&mut self, max_steps: u64) -> Result<(), Fault> {
        while !self.halted {
            if self.steps >= max_steps {
                return Err(Fault::StepLimit { steps: self.steps });
            }
            self.step()?;
        }
        Ok(())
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
