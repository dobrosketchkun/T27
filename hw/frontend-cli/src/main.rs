//! Headless T27. Loads a flat image at address 0 and runs it, with the serial
//! console on stdout.
//!
//! stdout carries guest output and nothing else, so a conformance test can
//! compare it byte for byte. Diagnostics go to stderr.

use std::io::{Write, stdout};
use std::process::ExitCode;

use t27_core::{format_trits, isa};
use t27_emu::{Console, DEFAULT_RAM_TRYTES, Machine};

const USAGE: &str = "\
usage: t27 <image.timg> [options]

    --ram <trytes>        RAM size (default 3^16 = 43046721)
    --max-steps <n>       give up after n instructions (default 10000000)
    --stats               print instruction count and final registers to stderr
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

    while let Some(arg) = args.next() {
        match arg.as_str() {
            "-h" | "--help" => {
                print!("{USAGE}");
                return Ok(ExitCode::SUCCESS);
            }
            "--stats" => stats = true,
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

    let outcome = machine.run(max_steps);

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
                eprintln!("  r{i:<2} = {value:>16}  {}", format_trits(*value, 27));
            }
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
