//! Headless T27. Loads a flat image at address 0 and runs it, with the serial
//! console on stdout.
//!
//! stdout carries guest output and nothing else, so a conformance test can
//! compare it byte for byte. Diagnostics go to stderr.

use std::io::{Write, stdout};
use std::process::ExitCode;

use t27_core::{format_trits, isa};
use t27_emu::{Console, DEFAULT_RAM_TRYTES, Fault, Machine};

const USAGE: &str = "\
usage: t27 <image.timg> [options]

    --ram <trytes>        RAM size (default 3^16 = 43046721)
    --max-steps <n>       give up after n instructions (default 10000000)
    --stats               print instruction count and final registers to stderr
    --coverage            list which instructions ran, and which never did
    --trace               print every instruction as it runs, to stderr
    --symbols <file>      .tsym file, so the trace can name addresses
";

struct Stdout;

impl Console for Stdout {
    fn transmit(&mut self, scalar: i64) {
        match u32::try_from(scalar).ok().and_then(char::from_u32) {
            Some(c) => {
                print!("{c}");
                // Unbuffered: a guest that faults mid-line should still have
                // shown what it managed to print.
                let _ = stdout().flush();
            }
            None => eprintln!("t27: guest sent {scalar}, which is not a Unicode scalar"),
        }
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(code) => code,
        Err(message) => {
            eprintln!("t27: {message}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<ExitCode, String> {
    let mut args = std::env::args().skip(1);
    let mut path = None;
    let mut ram = DEFAULT_RAM_TRYTES;
    let mut max_steps = 10_000_000u64;
    let mut stats = false;
    let mut coverage = false;
    let mut trace = false;
    let mut symbols = Symbols::default();

    while let Some(arg) = args.next() {
        match arg.as_str() {
            "-h" | "--help" => {
                print!("{USAGE}");
                return Ok(ExitCode::SUCCESS);
            }
            "--stats" => stats = true,
            "--coverage" => coverage = true,
            "--trace" => trace = true,
            "--symbols" => {
                let file = args.next().ok_or("--symbols needs a file")?;
                symbols = Symbols::load(&file)?;
            }
            "--ram" => {
                ram = parse_next(&mut args, "--ram")?;
            }
            "--max-steps" => {
                max_steps = parse_next(&mut args, "--max-steps")?;
            }
            other if other.starts_with('-') => return Err(format!("unknown option {other}")),
            other => path = Some(other.to_string()),
        }
    }

    let path = path.ok_or_else(|| format!("no image given\n\n{USAGE}"))?;
    let image = read_image(&path)?;

    let mut machine = Machine::new(ram, Box::new(Stdout));
    machine
        .load(&image, 0)
        .map_err(|e| format!("cannot load {path}: {e}"))?;

    let outcome = if trace {
        run_traced(&mut machine, max_steps, &symbols)
    } else {
        machine.run(max_steps)
    };

    if stats {
        eprintln!(
            "\n{} {} — {} instructions, pc {}",
            isa::ARCHITECTURE,
            isa::ISA_VERSION,
            machine.steps,
            machine.pc
        );
        for (i, value) in machine.regs.iter().enumerate() {
            if *value != 0 {
                eprintln!(
                    "  {:<4} = {value:>16}  {}",
                    isa::REGISTER_NAMES[i],
                    format_trits(*value, 27)
                );
            }
        }
    }

    if coverage {
        eprintln!("\ninstruction coverage:");
        for def in isa::INSNS {
            eprintln!("  {:<6} {}", def.mnemonic, machine.executed[def.index]);
        }
        let missed = machine.unexecuted();
        if missed.is_empty() {
            eprintln!("  every instruction ran");
        } else {
            eprintln!("  never ran: {}", missed.join(" "));
        }
    }

    match outcome {
        Ok(()) => Ok(ExitCode::SUCCESS),
        Err(fault) => {
            let _ = stdout().flush();
            eprintln!("\nt27: {fault}");
            eprintln!("  {}", machine.disassemble(machine.pc));
            Ok(ExitCode::FAILURE)
        }
    }
}

/// Addresses to names, for traces. Sorted, so a lookup finds the label the
/// address falls inside and reports the offset from it.
#[derive(Default)]
struct Symbols(Vec<(i64, String)>);

impl Symbols {
    fn load(path: &str) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("cannot read {path}: {e}"))?;
        let mut entries = Vec::new();
        for (n, line) in text.lines().enumerate() {
            let line = line.trim();
            if line.is_empty() {
                continue;
            }
            let (address, name) = line
                .split_once(char::is_whitespace)
                .ok_or_else(|| format!("{path}:{}: expected `address name`", n + 1))?;
            let address = address
                .parse()
                .map_err(|_| format!("{path}:{}: {address} is not an address", n + 1))?;
            entries.push((address, name.trim().to_string()));
        }
        entries.sort_by_key(|(address, _)| *address);
        Ok(Self(entries))
    }

    fn name(&self, address: i64) -> String {
        match self.0.partition_point(|(a, _)| *a <= address) {
            0 => String::new(),
            i => {
                let (base, label) = &self.0[i - 1];
                match address - base {
                    0 => label.clone(),
                    offset => format!("{label}+{offset}"),
                }
            }
        }
    }
}

/// Step the machine one instruction at a time, printing what each one did.
///
/// A trace is only worth having if a human can read it, so each line names its
/// location, shows the disassembly, and reports the single register or memory
/// effect — which is all an instruction on this machine can have.
fn run_traced(machine: &mut Machine, max_steps: u64, symbols: &Symbols) -> Result<(), Fault> {
    while !machine.halted {
        if machine.steps >= max_steps {
            return Err(Fault::StepLimit {
                steps: machine.steps,
            });
        }
        let pc = machine.pc;
        let before = machine.regs;
        let text = machine.disassemble(pc);
        let outcome = machine.step();

        let changed = machine
            .regs
            .iter()
            .zip(before.iter())
            .position(|(now, was)| now != was)
            .map(|i| {
                format!(
                    "{} = {} ({})",
                    isa::REGISTER_NAMES[i],
                    machine.regs[i],
                    format_trits(machine.regs[i], 27)
                )
            })
            .unwrap_or_default();

        let (_, body) = text.split_once(": ").unwrap_or(("", &text));
        eprintln!(
            "{:>8} {:<18} {:<26} {}",
            machine.steps,
            symbols.name(pc),
            body,
            changed
        );

        if machine.pc != pc + t27_core::isa::TRYTES_PER_WORD && !machine.halted {
            eprintln!("{:>8} {:<18} -> {}", "", "", symbols.name(machine.pc));
        }
        outcome?;
    }
    Ok(())
}

fn parse_next<T: std::str::FromStr>(
    args: &mut impl Iterator<Item = String>,
    flag: &str,
) -> Result<T, String> {
    args.next()
        .ok_or_else(|| format!("{flag} needs a value"))?
        .parse()
        .map_err(|_| format!("{flag} needs a number"))
}

/// A flat image: little-endian `i16` per tryte, loaded at address 0. No header
/// — E2 designs the real executable format, and until then `do.py run`
/// reassembles from source every time, so a stale image cannot exist.
fn read_image(path: &str) -> Result<Vec<i16>, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))?;
    if bytes.len() % 2 != 0 {
        return Err(format!("{path} has an odd byte count, so it is not trytes"));
    }
    bytes
        .chunks_exact(2)
        .map(|pair| {
            let tryte = i16::from_le_bytes([pair[0], pair[1]]);
            if i64::from(tryte).abs() > t27_core::TRYTE_MAX {
                Err(format!("{path} contains {tryte}, outside tryte range"))
            } else {
                Ok(tryte)
            }
        })
        .collect()
}
