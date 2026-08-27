//! The T27 machine.
//!
//! Instruction *semantics* live here and nowhere else — `t27-core` knows only
//! encodings, and `tools/` never sees this crate at all (LAYOUT.md §2).
//!
//! Plain interpretive dispatch, deliberately. No JIT, no threaded code, no
//! clever dispatch until a profile says otherwise (PROJECT.md §4).

use t27_core::isa::{self, op};
use t27_core::{Operands, decode, format_trits, register_index, sign, wrap_word};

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

/// Discards output. Useful for tests that only care about final state.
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

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Fault {
    UnknownOpcode { pc: i64, word: i64 },
    AddressOutOfRange { pc: i64, addr: i64 },
    NoSuchDevice { pc: i64, addr: i64 },
    BadRegister { pc: i64, encoded: i64 },
    StepLimit { steps: u64 },
}

impl std::fmt::Display for Fault {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Fault::UnknownOpcode { pc, word } => write!(
                f,
                "unknown opcode at {pc}: word {} ({word})",
                format_trits(*word, 27)
            ),
            Fault::AddressOutOfRange { pc, addr } => {
                write!(f, "address {addr} out of range, at {pc}")
            }
            Fault::NoSuchDevice { pc, addr } => {
                write!(f, "no device at {addr}, at {pc}")
            }
            Fault::BadRegister { pc, encoded } => {
                write!(f, "register field {encoded} names no register, at {pc}")
            }
            Fault::StepLimit { steps } => write!(f, "step limit reached after {steps} steps"),
        }
    }
}

impl std::error::Error for Fault {}

pub struct Machine {
    pub regs: [i64; isa::REGISTERS],
    pub pc: i64,
    pub halted: bool,
    pub steps: u64,
    ram: Vec<i16>, // one tryte per slot; ±9,841 fits comfortably
    console: Box<dyn Console>,
}

impl Machine {
    pub fn new(ram_trytes: usize, console: Box<dyn Console>) -> Self {
        Self {
            regs: [0; isa::REGISTERS],
            pc: 0,
            halted: false,
            steps: 0,
            ram: vec![0; ram_trytes],
            console,
        }
    }

    pub fn ram_trytes(&self) -> usize {
        self.ram.len()
    }

    /// Copy a flat image into RAM at `at`.
    pub fn load(&mut self, image: &[i16], at: usize) -> Result<(), Fault> {
        let end = at + image.len();
        if end > self.ram.len() {
            return Err(Fault::AddressOutOfRange {
                pc: 0,
                addr: end as i64,
            });
        }
        self.ram[at..end].copy_from_slice(image);
        Ok(())
    }

    // ─── memory ────────────────────────────────────────────────────────────
    //
    // Addresses are balanced, therefore signed, so the sign trit alone selects
    // between RAM and devices. No decoder, no hole in RAM (spec/devices.toml).

    fn ram_slot(&self, addr: i64) -> Result<usize, Fault> {
        usize::try_from(addr)
            .ok()
            .filter(|&i| i < self.ram.len())
            .ok_or(Fault::AddressOutOfRange { pc: self.pc, addr })
    }

    pub fn read_tryte(&mut self, addr: i64) -> Result<i64, Fault> {
        if addr < 0 {
            return self.device_read(addr);
        }
        Ok(self.ram[self.ram_slot(addr)?] as i64)
    }

    pub fn write_tryte(&mut self, addr: i64, value: i64) -> Result<(), Fault> {
        if addr < 0 {
            return self.device_write(addr, value);
        }
        let slot = self.ram_slot(addr)?;
        self.ram[slot] = t27_core::wrap_tryte(value) as i16;
        Ok(())
    }

    /// Little-endian by tryte: `word = m[a] + m[a+1]*3^9 + m[a+2]*3^18`.
    /// Each tryte is itself balanced, so the sum lands in word range exactly.
    pub fn read_word(&mut self, addr: i64) -> Result<i64, Fault> {
        if addr < 0 {
            return self.device_read(addr);
        }
        let mut value = 0i64;
        for i in (0..isa::TRYTES_PER_WORD).rev() {
            value = value * t27_core::POW3[isa::TRITS_PER_TRYTE as usize]
                + self.read_tryte(addr + i)?;
        }
        Ok(value)
    }

    pub fn write_word(&mut self, addr: i64, value: i64) -> Result<(), Fault> {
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

    fn device_read(&mut self, addr: i64) -> Result<i64, Fault> {
        match addr {
            isa::dev::SERIAL_DATA => Ok(self.console.receive()),
            _ => Err(Fault::NoSuchDevice { pc: self.pc, addr }),
        }
    }

    fn device_write(&mut self, addr: i64, value: i64) -> Result<(), Fault> {
        match addr {
            isa::dev::SERIAL_DATA => {
                self.console.transmit(value);
                Ok(())
            }
            _ => Err(Fault::NoSuchDevice { pc: self.pc, addr }),
        }
    }

    // ─── registers ─────────────────────────────────────────────────────────

    fn get(&self, encoded: i64) -> Result<i64, Fault> {
        let i = register_index(encoded).ok_or(Fault::BadRegister {
            pc: self.pc,
            encoded,
        })?;
        Ok(if i == 0 { 0 } else { self.regs[i] })
    }

    fn set(&mut self, encoded: i64, value: i64) -> Result<(), Fault> {
        let i = register_index(encoded).ok_or(Fault::BadRegister {
            pc: self.pc,
            encoded,
        })?;
        if i != 0 {
            self.regs[i] = wrap_word(value);
        }
        Ok(())
    }

    // ─── execution ─────────────────────────────────────────────────────────

    pub fn step(&mut self) -> Result<(), Fault> {
        let word = self.read_word(self.pc)?;
        let (def, o) = decode(word).ok_or(Fault::UnknownOpcode { pc: self.pc, word })?;
        let mut next = self.pc + isa::TRYTES_PER_WORD;

        match def.opcode {
            op::NOP => {}
            op::HALT => self.halted = true,
            op::LDI => self.set(o.rd, o.imm)?,
            op::ADD => {
                let v = self.get(o.rs1)? + self.get(o.rs2)?;
                self.set(o.rd, v)?;
            }
            op::SUB => {
                let v = self.get(o.rs1)? - self.get(o.rs2)?;
                self.set(o.rd, v)?;
            }
            op::ADDI => {
                let v = self.get(o.rs1)? + o.imm;
                self.set(o.rd, v)?;
            }
            op::NEG => {
                // Free in balanced ternary: every trit flips, nothing carries.
                let v = -self.get(o.rs1)?;
                self.set(o.rd, v)?;
            }
            op::LDW => {
                let a = self.get(o.rs1)? + o.imm;
                let v = self.read_word(a)?;
                self.set(o.rd, v)?;
            }
            op::STW => {
                let a = self.get(o.rs1)? + o.imm;
                let v = self.get(o.rs2)?;
                self.write_word(a, v)?;
            }
            op::LDT => {
                // No sign extension: a balanced tryte is already a signed
                // value, and widening it changes nothing.
                let a = self.get(o.rs1)? + o.imm;
                let v = self.read_tryte(a)?;
                self.set(o.rd, v)?;
            }
            op::STT => {
                let a = self.get(o.rs1)? + o.imm;
                let v = self.get(o.rs2)?;
                self.write_tryte(a, v)?;
            }
            op::JMP => next = o.imm,
            op::JAL => {
                self.set(o.rd, next)?;
                next = o.imm;
            }
            op::BR3 => {
                // The whole reason there is no flags register: the sign of a
                // balanced word picks one of three targets directly.
                let offset = match sign(self.get(o.rs1)?) {
                    -1 => o.off_neg,
                    0 => o.off_zero,
                    _ => o.off_pos,
                };
                next += offset * isa::TRYTES_PER_WORD;
            }
            _ => {
                return Err(Fault::UnknownOpcode {
                    pc: self.pc,
                    word,
                });
            }
        }

        self.pc = next;
        self.steps += 1;
        Ok(())
    }

    /// Run until HALT, a fault, or `max_steps`.
    pub fn run(&mut self, max_steps: u64) -> Result<(), Fault> {
        while !self.halted {
            if self.steps >= max_steps {
                return Err(Fault::StepLimit { steps: self.steps });
            }
            self.step()?;
        }
        Ok(())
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
    let value = match name {
        "rd" => o.rd,
        "rs1" => o.rs1,
        "rs2" => o.rs2,
        "imm" => return o.imm.to_string(),
        "off_neg" => return format!("{:+}", o.off_neg),
        "off_zero" => return format!("{:+}", o.off_zero),
        "off_pos" => return format!("{:+}", o.off_pos),
        other => return other.to_string(),
    };
    match register_index(value) {
        Some(i) => format!("r{i}"),
        None => format!("r?{value}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use t27_core::{Operands, def_by_mnemonic, encode};

    fn asm(program: &[(&str, Operands)]) -> Vec<i16> {
        let mut image = Vec::new();
        for (mnemonic, ops) in program {
            let def = def_by_mnemonic(mnemonic).expect("known mnemonic");
            let word = encode(def, ops).expect("in-range operands");
            let trits = t27_core::to_trits(word, 27);
            for i in 0..3 {
                image.push(t27_core::from_trits(&trits[i * 9..i * 9 + 9]) as i16);
            }
        }
        image
    }

    fn reg(n: usize) -> i64 {
        n as i64 - isa::REGISTER_BIAS
    }

    fn run(program: &[(&str, Operands)]) -> (Machine, String) {
        let console = BufferConsole::new();
        let mut m = Machine::new(4096, Box::new(console.clone()));
        m.load(&asm(program), 0).expect("image should fit");
        m.run(10_000).expect("program should not fault");
        (m, console.text())
    }

    #[test]
    fn arithmetic_and_halt() {
        let (m, _) = run(&[
            ("LDI", Operands { rd: reg(1), imm: 100, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 42, ..Default::default() }),
            ("SUB", Operands { rd: reg(3), rs1: reg(1), rs2: reg(2), ..Default::default() }),
            ("NEG", Operands { rd: reg(4), rs1: reg(3), ..Default::default() }),
            ("HALT", Operands::default()),
        ]);
        assert_eq!(m.regs[3], 58);
        assert_eq!(m.regs[4], -58);
        assert!(m.halted);
    }

    #[test]
    fn r0_reads_zero_and_discards_writes() {
        let (m, _) = run(&[
            ("LDI", Operands { rd: reg(0), imm: 999, ..Default::default() }),
            ("ADD", Operands { rd: reg(1), rs1: reg(0), rs2: reg(0), ..Default::default() }),
            ("HALT", Operands::default()),
        ]);
        assert_eq!(m.regs[0], 0);
        assert_eq!(m.regs[1], 0);
    }

    #[test]
    fn three_way_branch_picks_by_sign() {
        // BR3 skips 0, 1 or 2 instructions depending on the sign of r1, each
        // landing on a different LDI. No flags register anywhere.
        for (value, expected) in [(-7i64, 10i64), (0, 20), (7, 30)] {
            let (m, _) = run(&[
                ("LDI", Operands { rd: reg(1), imm: value, ..Default::default() }),
                ("BR3", Operands { rs1: reg(1), off_neg: 0, off_zero: 2, off_pos: 4, ..Default::default() }),
                ("LDI", Operands { rd: reg(2), imm: 10, ..Default::default() }),
                ("HALT", Operands::default()),
                ("LDI", Operands { rd: reg(2), imm: 20, ..Default::default() }),
                ("HALT", Operands::default()),
                ("LDI", Operands { rd: reg(2), imm: 30, ..Default::default() }),
                ("HALT", Operands::default()),
            ]);
            assert_eq!(m.regs[2], expected, "sign {value}");
        }
    }

    #[test]
    fn sub_then_br3_is_comparison() {
        // The idiom that replaces a compare instruction and a flags register.
        for (a, b, expected) in [(3i64, 9i64, -1i64), (5, 5, 0), (9, 3, 1)] {
            let (m, _) = run(&[
                ("LDI", Operands { rd: reg(1), imm: a, ..Default::default() }),
                ("LDI", Operands { rd: reg(2), imm: b, ..Default::default() }),
                ("SUB", Operands { rd: reg(3), rs1: reg(1), rs2: reg(2), ..Default::default() }),
                ("BR3", Operands { rs1: reg(3), off_neg: 0, off_zero: 2, off_pos: 4, ..Default::default() }),
                ("LDI", Operands { rd: reg(4), imm: -1, ..Default::default() }),
                ("HALT", Operands::default()),
                ("LDI", Operands { rd: reg(4), imm: 0, ..Default::default() }),
                ("HALT", Operands::default()),
                ("LDI", Operands { rd: reg(4), imm: 1, ..Default::default() }),
                ("HALT", Operands::default()),
            ]);
            assert_eq!(m.regs[4], expected, "{a} vs {b}");
        }
    }

    #[test]
    fn words_round_trip_through_memory() {
        let mut m = Machine::new(4096, Box::new(NullConsole));
        for v in [0i64, 1, -1, 9_841, -9_841, t27_core::WORD_MAX, t27_core::WORD_MIN] {
            m.write_word(300, v).unwrap();
            assert_eq!(m.read_word(300).unwrap(), v);
        }
    }

    #[test]
    fn storing_to_a_negative_address_is_device_io() {
        let (_, text) = run(&[
            ("LDI", Operands { rd: reg(1), imm: 'h' as i64, ..Default::default() }),
            ("STW", Operands { rs2: reg(1), rs1: reg(0), imm: isa::dev::SERIAL_DATA, ..Default::default() }),
            ("HALT", Operands::default()),
        ]);
        assert_eq!(text, "h");
    }

    #[test]
    fn unmapped_device_addresses_fault() {
        let mut m = Machine::new(4096, Box::new(NullConsole));
        assert!(matches!(
            m.write_word(-500, 1),
            Err(Fault::NoSuchDevice { .. })
        ));
    }

    #[test]
    fn runaway_programs_hit_the_step_limit() {
        let mut m = Machine::new(4096, Box::new(NullConsole));
        let image = asm(&[("JMP", Operands { imm: 0, ..Default::default() })]);
        m.load(&image, 0).unwrap();
        assert!(matches!(m.run(1_000), Err(Fault::StepLimit { .. })));
    }
}
