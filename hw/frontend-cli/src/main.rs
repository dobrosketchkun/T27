//! Headless T27.
//!
//! Boots the way the machine is meant to: a ROM at address 0, written in guest
//! assembly, which reads the disk. `--load` bypasses that for tests that do not
//! care how the code got there.
//!
//! stdout carries guest output and nothing else, so a conformance test can
//! compare it byte for byte. Diagnostics go to stderr.

use std::io::{Write, stdout};
use std::process::ExitCode;

mod repl;
mod terminal;

use terminal::Terminal;

use t27_core::{format_trits, isa};
use t27_debug::{Debugger, Lines, Symbols};
use t27_emu::{Block, Console, DEFAULT_RAM_TRYTES, Fault, Machine, Rtc};

const USAGE: &str = "\
usage: t27 [options]

    --rom <file>          boot ROM, loaded at address 0 and started there
    --disk <file>         .timg attached to the block device
    --disk-out <file>     persist the disk on guest sync and on exit
    --block-fault <op:N>  test: fail nth read/write/flush/persist operation
    --power-cut          skip final memory-image export; retain explicit barriers
    --rescue             request the original rescue system from the guest ROM
    --blank <sectors>     put a blank disk in the second drive
    --blank-out <file>    write that one out when the machine stops
    --time <seconds|now>  what the clock starts at (default 0, the epoch;
                          `now` asks the host, for somebody sitting at it)
    --load <file>         load a flat image at 0 and start there, no ROM
    --ram <trytes>        RAM size (default 3^16 = 43046721)
    --max-steps <n>       give up after n instructions (default 10000000, 0 for no limit)
    --stats               instruction count and final registers, to stderr
    --coverage            list which instructions ran, and which never did
    --trace               print every instruction as it runs, to stderr
    --trace-from <n>      trace only from step n, so a window can be looked at
                          without writing the gigabytes that precede it
    --snapshot <file>     write the whole machine out when it stops
    --restore <file>      start from a snapshot instead of a ROM
    --symbols <file>      .tsym file, so traces and the debugger can name things
    --lines <file>        .tline file, to break on a source line
    --debug               stop at the first instruction and take commands
    --history <n>         instructions to remember for `back` (default 200000)
    --net <port>          put this machine on a segment, listening on this port
    --net-peer <where>    another machine on the segment: host:port, or a bare
                          port on this computer. May be repeated
    --net-address <n>     this link's own address (default: the listening port)
    --seed <n>            fix what the entropy device gives out, so a run that
                          uses randomness can be repeated exactly
";

fn main() -> ExitCode {
    match run() {
        Ok(code) => code,
        Err(message) => {
            eprintln!("t27: {message}");
            ExitCode::FAILURE
        }
    }
}

#[derive(Default)]
struct Options {
    rom: Option<String>,
    disk: Option<String>,
    disk_out: Option<String>,
    block_fault: Option<String>,
    power_cut: bool,
    rescue: bool,
    blank: Option<i64>,
    blank_out: Option<String>,
    time: Option<i64>,
    load: Option<String>,
    ram: Option<usize>,
    max_steps: Option<u64>,
    stats: bool,
    coverage: bool,
    trace: bool,
    trace_from: u64,
    symbols: Option<String>,
    lines: Option<String>,
    snapshot: Option<String>,
    restore: Option<String>,
    debug: bool,
    history: Option<usize>,
    net: Option<u16>,
    net_peers: Vec<String>,
    net_address: Option<i64>,
    seed: Option<u64>,
}

/// Seconds since the epoch, or `now`.
///
/// A test wants the same clock every run and gets the epoch by saying nothing.
/// A person wants today's date on the files they write, and `now` is how they
/// ask for it without the front end deciding on their behalf.
fn parse_time(text: &str) -> Result<i64, String> {
    if text == "now" {
        return std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|since| since.as_secs() as i64)
            .map_err(|_| "the host's clock is before the epoch".to_string());
    }
    text.parse()
        .map_err(|_| "--time needs a number of seconds, or `now`".to_string())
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
            "--block-fault" => options.block_fault = Some(value("--block-fault")?),
            "--power-cut" => options.power_cut = true,
            "--rescue" => options.rescue = true,
            "--blank" => {
                options.blank = Some(
                    value("--blank")?
                        .parse()
                        .map_err(|_| "--blank wants a number of sectors".to_string())?,
                )
            }
            "--blank-out" => options.blank_out = Some(value("--blank-out")?),
            "--time" => options.time = Some(parse_time(&value("--time")?)?),
            "--load" => options.load = Some(value("--load")?),
            "--symbols" => options.symbols = Some(value("--symbols")?),
            "--lines" => options.lines = Some(value("--lines")?),
            "--snapshot" => options.snapshot = Some(value("--snapshot")?),
            "--restore" => options.restore = Some(value("--restore")?),
            "--ram" => {
                options.ram = Some(value("--ram")?.parse().map_err(|_| "--ram needs a number")?)
            }
            "--max-steps" => {
                options.max_steps = Some(
                    value("--max-steps")?
                        .parse()
                        .map_err(|_| "--max-steps needs a number")?,
                )
            }
            "--stats" => options.stats = true,
            "--coverage" => options.coverage = true,
            "--trace" => options.trace = true,
            "--trace-from" => {
                options.trace = true;
                options.trace_from = value("--trace-from")?
                    .parse()
                    .map_err(|_| "--trace-from needs a number")?;
            }
            "--net" => {
                options.net =
                    Some(value("--net")?.parse().map_err(|_| "--net needs a port number")?)
            }
            "--net-peer" => options.net_peers.push(value("--net-peer")?),
            "--seed" => {
                options.seed = Some(value("--seed")?.parse().map_err(|_| "--seed needs a number")?)
            }
            "--net-address" => {
                options.net_address = Some(
                    value("--net-address")?
                        .parse()
                        .map_err(|_| "--net-address needs a number")?,
                )
            }
            "--debug" => options.debug = true,
            "--history" => {
                options.history = Some(
                    value("--history")?
                        .parse()
                        .map_err(|_| "--history needs a number")?,
                )
            }
            other if other.starts_with('-') => return Err(format!("unknown option {other}")),
            // A bare path is an image to load, as it was before there was a ROM.
            other => options.load = Some(other.to_string()),
        }
    }
    Ok(options)
}

fn run() -> Result<ExitCode, String> {
    let options = parse_options()?;
    let ram = options.ram.unwrap_or(DEFAULT_RAM_TRYTES);
    // 0 means no limit. A step budget is a way of noticing that a test has
    // wedged; a person sitting at a prompt has not wedged, and the kernel
    // spends a couple of thousand instructions every millisecond it waits.
    let max_steps = match options.max_steps.unwrap_or(10_000_000) {
        0 => u64::MAX,
        n => n,
    };

    let mut disk = match &options.disk {
        Some(path) => Block::new(read_trytes(path)?, isa::format::SECTOR_TRYTES),
        None => Block::empty(),
    };
    // A blank in the second drive, for a machine that is going to make a disk.
    // Empty rather than absent: a drive with nothing in it reports no sectors,
    // which is what the guest asks about before it writes anything.
    if let Some(sectors) = options.blank {
        disk.load_second(vec![0; (sectors * isa::format::SECTOR_TRYTES) as usize]);
    }
    if let Some(path) = &options.disk_out { disk.set_primary_output(options.disk.as_deref(), path); }
    if let Some(fault) = &options.block_fault {
        let (kind, nth) = fault.split_once(':').ok_or("--block-fault needs read|write|flush|persist:N")?;
        let command = match kind { "read" => 1, "write" => -1, "flush" => 2, "persist" => 3, _ => return Err("invalid block fault kind".into()) };
        let nth: i64 = nth.parse().map_err(|_| "invalid block fault count")?;
        if nth < 1 { return Err("block fault count must be positive".into()); }
        disk.inject_fault(command, nth);
    }
    if let Some(path) = &options.blank_out { disk.set_backing(1, path); }

    let console: Box<dyn Console> = if options.debug {
        // One stdin cannot serve two readers. While the debugger has the
        // terminal, the guest console gets no input.
        Box::new(Terminal::silent())
    } else {
        Box::new(Terminal::new())
    };
    let mut machine = Machine::standard(ram, console, disk);
    if options.rescue { machine.device_as::<t27_emu::MachineInfo>(9).unwrap().set_rescue(true); }
    // The clock starts where it is told and counts from there with the
    // machine's own time. A test wants the epoch every run; a person wants the
    // date on their files to be today's.
    if let Some(seconds) = options.time
        && let Some(rtc) = machine.device_as::<Rtc>(3)
    {
        *rtc = Rtc::new(seconds as i128);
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
        // A snapshot is the whole machine, including which disk was in the
        // drive, so it replaces a ROM rather than joining one.
        (_, _, Some(path)) => {
            let bytes = std::fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))?;
            machine.restore(&bytes)?;
        }
        (Some(rom), _, None) => {
            let image = read_trytes(rom)?;
            machine
                .load(&image, isa::format::ROM_BASE as usize)
                .map_err(|e| format!("cannot load {rom}: {e}"))?;
            machine.pc = isa::format::ROM_BASE;
        }
        (None, Some(path), None) => {
            let image = read_trytes(path)?;
            machine
                .load(&image, 0)
                .map_err(|e| format!("cannot load {path}: {e}"))?;
        }
        (None, None, None) => return Err(format!("nothing to run\n\n{USAGE}")),
    }

    let symbols = match &options.symbols {
        Some(path) => Symbols::load(path)?,
        None => Symbols::default(),
    };

    let lines = match &options.lines {
        Some(path) => Lines::load(path)?,
        None => Lines::default(),
    };

    if options.debug {
        machine.record_history(options.history.unwrap_or(200_000));
        let mut debugger = Debugger::new(symbols, lines);
        let code = repl::run(&mut machine, &mut debugger, max_steps);
        return Ok(ExitCode::from(code.clamp(0, 255) as u8));
    }

    let outcome = if options.trace {
        run_traced(&mut machine, max_steps, options.trace_from, &symbols)
    } else {
        run_waiting(&mut machine, max_steps)
    };

    if options.stats {
        #[cfg(feature = "profile")]
        print_profile(&machine.profile, &symbols);
        eprintln!(
            "\n{} {} — {} instructions, {} ns, pc {}",
            isa::ARCHITECTURE,
            isa::ISA_VERSION,
            machine.steps,
            machine.now_ns(),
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

    if options.coverage {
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

    if options.stats && let Some(block) = machine.device_as::<Block>(2) {
        eprintln!("  persisted_bytes = {}", block.persisted_bytes());
    }

    // The guest writes to the disk in memory. Whether that survives the run is
    // the operator's decision, not the guest's: a conformance case must find
    // the same disk every time, and somebody using the machine wants the file
    // they just wrote to still be there tomorrow.
    if let Some(path) = &options.blank_out {
        match machine.device_as::<Block>(2) {
            Some(block) => {
                let mut bytes = Vec::with_capacity(block.second().len() * 2);
                for tryte in block.second() {
                    bytes.extend_from_slice(&tryte.to_le_bytes());
                }
                if let Err(error) = t27_emu::storage::atomic_write(path, &bytes) {
                    return Err(format!("cannot write {path}: {error}"));
                }
            }
            None => eprintln!("t27: there is no disk to write out"),
        }
    }

    if let Some(path) = &options.disk_out && !options.power_cut {
        match machine.device_as::<Block>(2) {
            Some(block) => {
                if block.io_failed() { return Err("disk I/O failed; preserving last committed backing image".into()); }
                if !block.backing_initialized(0) {
                let mut bytes = Vec::with_capacity(block.image().len() * 2);
                for tryte in block.image() {
                    bytes.extend_from_slice(&tryte.to_le_bytes());
                }
                if let Err(error) = t27_emu::storage::atomic_write(path, &bytes) {
                    return Err(format!("cannot write {path}: {error}"));
                }
                }
            }
            None => eprintln!("t27: --disk-out with no disk in the drive"),
        }
    }

    if let Some(path) = &options.snapshot
        && let Err(error) = t27_emu::storage::atomic_write(path, &machine.snapshot())
    {
        return Err(format!("cannot write {path}: {error}"));
    }

    match outcome {
        Ok(()) => Ok(match machine.exit_status {
            Some(status) => ExitCode::from(status.clamp(0, 255) as u8),
            None => ExitCode::SUCCESS,
        }),
        Err(fault) => {
            let _ = stdout().flush();
            eprintln!("\nt27: {fault}");
            eprintln!("  {}", machine.disassemble(machine.pc));
            Ok(ExitCode::FAILURE)
        }
    }
}

/// Run, and wait when the guest has nothing to do.
///
/// `run` stops the moment the guest idles rather than sleeping inside its own
/// step loop. Here there is nothing else to get on with, so this sleeps and
/// carries on -- but it is this side's decision, which is what lets the window
/// front end spend the same moment reading the keyboard instead.
fn run_waiting(machine: &mut Machine, max_steps: u64) -> Result<(), Fault> {
    loop {
        machine.run(max_steps)?;
        if machine.halted || !machine.idle {
            return Ok(());
        }
        // The guest has nothing to do, which is exactly when a frame arriving
        // is the only thing that could give it something. Waiting without
        // looking at the wire is how a machine sleeps through its own mail.
        machine.pump_wire();
        std::thread::sleep(std::time::Duration::from_millis(1));
    }
}

#[cfg(feature = "profile")]
fn print_profile(p: &t27_emu::profile::Profile, symbols: &Symbols) {
    eprintln!("profile fetches={} page_hits={} decode_misses={} tlb_hits={} tlb_misses={} irq_checks={} irq_scans={} dropped={}",
              p.fetches, p.page_hits, p.decode_misses, p.tlb_hits, p.tlb_misses,
              p.irq_checks, p.irq_scans, p.dropped);
    let mut sites: Vec<_> = p.samples.iter().collect();
    sites.sort_by_key(|&(_, count)| std::cmp::Reverse(*count));
    for (&(root, pc), count) in sites.into_iter().take(20) {
        // The ROM/kernel map cannot resolve a user program at a reused PC.
        let owner = match root {
            Some(table) => format!("user root={table}"),
            None => format!("kernel {}", symbols.name(pc)),
        };
        eprintln!("sample count={count} pc={pc} {owner}");
    }
}

/// Step the machine one instruction at a time, printing what each one did.
///
/// A trace is only worth having if a human can read it, so each line names its
/// location, shows the disassembly, and reports the register that changed.
fn run_traced(
    machine: &mut Machine,
    max_steps: u64,
    from: u64,
    symbols: &Symbols,
) -> Result<(), Fault> {
    while !machine.halted {
        if machine.steps >= max_steps {
            return Err(Fault::StepLimit {
                steps: machine.steps,
            });
        }
        // Before the window of interest, run at full speed and say nothing:
        // disassembling every instruction to throw the text away is what makes
        // a trace too slow and too large to use on a whole session.
        if machine.steps < from {
            machine.step()?;
            continue;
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

        if machine.pc != pc + isa::TRYTES_PER_WORD && !machine.halted {
            eprintln!("{:>8} {:<18} -> {}", "", "", symbols.name(machine.pc));
        }
        outcome?;
    }
    Ok(())
}

/// A flat image: little-endian `i16` per tryte.
fn read_trytes(path: &str) -> Result<Vec<i16>, String> {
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
