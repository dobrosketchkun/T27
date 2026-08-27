//! An interactive debugger for the T27.
//!
//! Not a gdb stub, deliberately. gdb's remote protocol is byte-addressed and
//! binary all the way down — registers cross the wire as hex byte strings and
//! memory as byte offsets — so a 27-trit, tryte-addressed machine would have to
//! misrepresent everything it reports. That is the same trap PROJECT.md §7
//! describes for QEMU and LLVM: a tool whose model of a machine is the wrong
//! shape costs more than it saves. Showing a register as `0t+00-0-0` alongside
//! its decimal value is the single most useful thing a debugger can do here,
//! and it is exactly what the protocol cannot carry.

use t27_core::{format_trits, isa, parse_trits};
use t27_emu::{Fault, Machine};

pub mod lines;
pub mod symbols;
pub use lines::Lines;
pub use symbols::Symbols;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stop {
    Breakpoint(usize),
    Watchpoint(usize),
    Stepped,
    Halted,
    StepLimit,
    Faulted,
}

#[derive(Debug, Clone)]
pub struct Watch {
    pub low: i64,
    pub high: i64,
    pub previous: Vec<i16>,
}

#[derive(Default)]
pub struct Debugger {
    pub breakpoints: Vec<i64>,
    pub watchpoints: Vec<Watch>,
    pub symbols: Symbols,
    pub lines: Lines,
    pub last_fault: Option<Fault>,
}

impl Debugger {
    pub fn new(symbols: Symbols, lines: Lines) -> Self {
        Self {
            symbols,
            lines,
            ..Default::default()
        }
    }

    /// Run until a breakpoint, a watchpoint, a halt or a fault.
    pub fn resume(&mut self, machine: &mut Machine, budget: u64) -> Stop {
        for taken in 0..budget {
            if machine.halted {
                return Stop::Halted;
            }
            if let Err(fault) = machine.step() {
                self.last_fault = Some(fault);
                return Stop::Faulted;
            }
            if let Some(index) = self.watch_triggered(machine) {
                return Stop::Watchpoint(index);
            }
            if let Some(index) = self.breakpoints.iter().position(|&at| at == machine.pc) {
                return Stop::Breakpoint(index);
            }
            let _ = taken;
        }
        Stop::StepLimit
    }

    pub fn step(&mut self, machine: &mut Machine) -> Stop {
        if machine.halted {
            return Stop::Halted;
        }
        if let Err(fault) = machine.step() {
            self.last_fault = Some(fault);
            return Stop::Faulted;
        }
        self.rearm(machine);
        Stop::Stepped
    }

    fn watch_triggered(&mut self, machine: &mut Machine) -> Option<usize> {
        let mut hit = None;
        for (index, watch) in self.watchpoints.iter_mut().enumerate() {
            let mut changed = false;
            for (offset, previous) in watch.previous.iter_mut().enumerate() {
                let now = machine
                    .read_tryte(watch.low + offset as i64)
                    .map(|v| v as i16)
                    .unwrap_or(*previous);
                if now != *previous {
                    *previous = now;
                    changed = true;
                }
            }
            if changed && hit.is_none() {
                hit = Some(index);
            }
        }
        hit
    }

    /// Refresh what the watchpoints believe memory holds, without reporting.
    pub fn rearm(&mut self, machine: &mut Machine) {
        for watch in &mut self.watchpoints {
            for (offset, previous) in watch.previous.iter_mut().enumerate() {
                if let Ok(value) = machine.read_tryte(watch.low + offset as i64) {
                    *previous = value as i16;
                }
            }
        }
    }

    pub fn add_watch(&mut self, machine: &mut Machine, low: i64, trytes: i64) {
        let previous = (0..trytes)
            .map(|i| machine.read_tryte(low + i).unwrap_or(0) as i16)
            .collect();
        self.watchpoints.push(Watch {
            low,
            high: low + trytes - 1,
            previous,
        });
    }

    /// Resolve `selftest.tasm:42`, `putnum`, `putnum+6`, `1234` or `0t+--`.
    pub fn address_of(&self, text: &str) -> Option<i64> {
        if text.contains(':')
            && let Some(address) = self.lines.address_of(text)
        {
            return Some(address);
        }
        if let Some((name, offset)) = text.split_once('+')
            && let Some(base) = self.symbols.address(name.trim())
        {
            return offset.trim().parse::<i64>().ok().map(|d| base + d);
        }
        if let Some(address) = self.symbols.address(text) {
            return Some(address);
        }
        if text.starts_with("0t") {
            return parse_trits(text);
        }
        text.parse().ok()
    }

    /// Where the machine is: label, address, and the source line if known.
    pub fn location(&self, machine: &Machine) -> String {
        let name = self.symbols.name(machine.pc);
        let base = if name.is_empty() {
            format!("{}", machine.pc)
        } else {
            format!("{name}  ({})", machine.pc)
        };
        match self.lines.short_location(machine.pc) {
            Some(source) => format!("{base}  {source}"),
            None => base,
        }
    }

    pub fn describe_stop(&self, machine: &Machine, stop: Stop) -> String {
        match stop {
            Stop::Breakpoint(i) => format!(
                "breakpoint {i} at {}  (step {})",
                self.location(machine),
                machine.steps
            ),
            Stop::Watchpoint(i) => {
                let watch = &self.watchpoints[i];
                format!(
                    "watchpoint {i} on {}..{} changed, at {}  (step {})",
                    watch.low,
                    watch.high,
                    self.location(machine),
                    machine.steps
                )
            }
            Stop::Stepped => format!("{}  (step {})", self.location(machine), machine.steps),
            Stop::Halted => format!(
                "halted after {} instructions{}",
                machine.steps,
                match machine.exit_status {
                    Some(status) => format!(", exit status {status}"),
                    None => String::new(),
                }
            ),
            Stop::StepLimit => format!("still running after {} instructions", machine.steps),
            Stop::Faulted => match &self.last_fault {
                Some(fault) => format!("{fault}"),
                None => "faulted".to_string(),
            },
        }
    }

    // ─── rendering ─────────────────────────────────────────────────────────
    //
    // Every value gets both forms. The decimal is what you reason about; the
    // trits are what the machine actually holds, and seeing them is the reason
    // this is a native debugger rather than a gdb stub.

    pub fn registers(&self, machine: &Machine) -> String {
        let mut out = String::new();
        for (i, value) in machine.regs.iter().enumerate() {
            out.push_str(&format!(
                "  {:<5} {:>16}   {}\n",
                isa::REGISTER_NAMES[i],
                value,
                format_trits(*value, 27)
            ));
        }
        out
    }

    pub fn register(&self, machine: &Machine, name: &str) -> Option<String> {
        let index = isa::REGISTER_NAMES
            .iter()
            .position(|n| *n == name)
            .or_else(|| name.strip_prefix('r').and_then(|n| n.parse::<usize>().ok()))
            .filter(|&i| i < isa::REGISTERS)?;
        Some(format!(
            "{:<5} {:>16}   {}",
            isa::REGISTER_NAMES[index],
            machine.regs[index],
            format_trits(machine.regs[index], 27)
        ))
    }

    pub fn system_registers(&self, machine: &Machine) -> String {
        const NAMES: [&str; 7] = ["TVEC", "EPC", "CAUSE", "TVAL", "IE", "PIE", "IP"];
        let mut out = String::new();
        // Naming the cause is only meaningful once something has trapped:
        // cause 0 really is ILLEGAL_INSTRUCTION, so an untouched register
        // would otherwise read as one.
        let trapped = machine.sys[isa::sysreg::EPC as usize] != 0;
        for (i, value) in machine.sys.iter().enumerate() {
            let note = if NAMES.get(i) == Some(&"CAUSE") && trapped {
                format!("   {}", isa::cause_name(*value))
            } else {
                String::new()
            };
            out.push_str(&format!(
                "  {:<6} {:>16}   {}{}\n",
                NAMES.get(i).copied().unwrap_or("?"),
                value,
                format_trits(*value, 27),
                note
            ));
        }
        out
    }

    pub fn memory(&self, machine: &mut Machine, at: i64, words: i64) -> String {
        let mut out = String::new();
        for i in 0..words {
            let address = at + i * isa::TRYTES_PER_WORD;
            match machine.read_word(address) {
                Ok(value) => out.push_str(&format!(
                    "  {:<18} {:>16}   {}\n",
                    self.label_or_address(address),
                    value,
                    format_trits(value, 27)
                )),
                Err(_) => out.push_str(&format!("  {address:<18} <unreadable>\n")),
            }
        }
        out
    }

    pub fn disassemble(&self, machine: &mut Machine, at: i64, count: i64) -> String {
        let mut out = String::new();
        for i in 0..count {
            let address = at + i * isa::TRYTES_PER_WORD;
            let text = machine.disassemble(address);
            let (_, body) = text.split_once(": ").unwrap_or(("", &text));
            let marker = if address == machine.pc { "->" } else { "  " };
            out.push_str(&format!(
                "{marker} {:<18} {}\n",
                self.label_or_address(address),
                body
            ));
        }
        out
    }

    fn label_or_address(&self, address: i64) -> String {
        let name = self.symbols.name(address);
        if name.is_empty() {
            address.to_string()
        } else {
            name
        }
    }
}
