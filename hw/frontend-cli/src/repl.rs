//! The interactive debugger's command loop.
//!
//! While the debugger has the terminal, the guest console gets no input: one
//! stdin cannot belong to two readers, and pretending otherwise would make
//! both unreliable.

use std::io::{BufRead, Write};

use t27_core::{format_trits, isa};
use t27_debug::{Debugger, Stop};
use t27_emu::Machine;

const HELP: &str = "\
  run                    start, or continue after a stop
  step [n]               execute n instructions (default 1)
  back [n]               undo n instructions (default 1)
  break <where>          stop when execution reaches there
  watch <where> [words]  stop when that memory changes
  info                   breakpoints and watchpoints
  delete <n>             remove breakpoint n
  unwatch <n>            remove watchpoint n
  reg [name]             registers, in decimal and trits
  sys                    system registers
  mem <where> [words]    memory, in decimal and trits
  dis [where] [count]    disassemble
  where                  current location
  labels [prefix]        known symbols
  quit

  <where> may be a label, label+offset, a decimal address, or 0t notation.
";

pub fn run(machine: &mut Machine, debugger: &mut Debugger, budget: u64) -> i32 {
    println!("T27 {} debugger. `help` for commands.", isa::ISA_VERSION);
    println!("  {}", debugger.location(machine));

    let stdin = std::io::stdin();
    let mut lines = stdin.lock().lines();
    loop {
        print!("(t27) ");
        let _ = std::io::stdout().flush();
        let Some(Ok(line)) = lines.next() else {
            return exit_code(machine);
        };
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        let mut words = line.split_whitespace();
        let command = words.next().unwrap_or("");
        let args: Vec<&str> = words.collect();

        match command {
            "quit" | "q" => return exit_code(machine),
            "help" | "h" | "?" => print!("{HELP}"),
            "run" | "continue" | "c" => {
                let stop = debugger.resume(machine, budget);
                report(machine, debugger, stop);
                if !machine.halted {
                    print!("{}", debugger.disassemble(machine, machine.pc, 1));
                }
            }
            "step" | "s" => {
                let count = number(args.first(), 1);
                let mut stop = Stop::Stepped;
                for _ in 0..count {
                    stop = debugger.step(machine);
                    if !matches!(stop, Stop::Stepped) {
                        break;
                    }
                }
                report(machine, debugger, stop);
                print!("{}", debugger.disassemble(machine, machine.pc, 1));
            }
            "back" | "bk" => {
                let count = number(args.first(), 1);
                let mut undone = 0;
                for _ in 0..count {
                    if machine.step_back().is_none() {
                        break;
                    }
                    undone += 1;
                }
                if undone == 0 {
                    println!("nothing further back is remembered");
                } else {
                    debugger.rearm(machine);
                    println!("back {undone}: {}", debugger.location(machine));
                    print!("{}", debugger.disassemble(machine, machine.pc, 1));
                }
            }
            "break" | "b" => match args.first().and_then(|a| debugger.address_of(a)) {
                Some(address) => {
                    debugger.breakpoints.push(address);
                    println!(
                        "breakpoint {} at {}",
                        debugger.breakpoints.len() - 1,
                        address
                    );
                }
                None => println!("where? try a label or an address"),
            },
            "watch" => match args.first().and_then(|a| debugger.address_of(a)) {
                Some(address) => {
                    let words = number(args.get(1), 1);
                    debugger.add_watch(machine, address, words * isa::TRYTES_PER_WORD);
                    println!(
                        "watchpoint {} on {address}, {words} word(s)",
                        debugger.watchpoints.len() - 1
                    );
                }
                None => println!("where? try a label or an address"),
            },
            "info" => {
                if debugger.breakpoints.is_empty() && debugger.watchpoints.is_empty() {
                    println!("no breakpoints, no watchpoints");
                }
                for (i, at) in debugger.breakpoints.iter().enumerate() {
                    println!("  breakpoint {i}  {}", debugger.symbols.name(*at));
                }
                for (i, w) in debugger.watchpoints.iter().enumerate() {
                    println!("  watchpoint {i}  {}..{}", w.low, w.high);
                }
            }
            "delete" => {
                let i = number(args.first(), -1);
                if i >= 0 && (i as usize) < debugger.breakpoints.len() {
                    debugger.breakpoints.remove(i as usize);
                } else {
                    println!("no such breakpoint");
                }
            }
            "unwatch" => {
                let i = number(args.first(), -1);
                if i >= 0 && (i as usize) < debugger.watchpoints.len() {
                    debugger.watchpoints.remove(i as usize);
                } else {
                    println!("no such watchpoint");
                }
            }
            "reg" | "r" => match args.first() {
                Some(name) => match debugger.register(machine, name) {
                    Some(text) => println!("  {text}"),
                    None => println!("no register called {name}"),
                },
                None => print!("{}", debugger.registers(machine)),
            },
            "sys" => print!("{}", debugger.system_registers(machine)),
            "mem" | "x" => match args.first().and_then(|a| debugger.address_of(a)) {
                Some(address) => {
                    print!("{}", debugger.memory(machine, address, number(args.get(1), 4)))
                }
                None => println!("where? try a label or an address"),
            },
            "dis" | "d" => {
                let at = args
                    .first()
                    .and_then(|a| debugger.address_of(a))
                    .unwrap_or(machine.pc);
                print!("{}", debugger.disassemble(machine, at, number(args.get(1), 8)));
            }
            "where" | "w" => {
                println!("  {}  step {}", debugger.location(machine), machine.steps);
                if let Some(history) = machine.history() {
                    println!("  {} instructions remembered", history.len());
                }
                print!("{}", debugger.disassemble(machine, machine.pc, 1));
            }
            "labels" => {
                for (address, name) in debugger.symbols.matching(args.first().unwrap_or(&"")) {
                    println!("  {address:>10}  {name}");
                }
            }
            "now" => println!("  {} ns", machine.now_ns()),
            "trits" => match args.first().and_then(|a| a.parse::<i64>().ok()) {
                Some(value) => println!("  {value} = {}", format_trits(value, 27)),
                None => println!("a number, please"),
            },
            other => println!("unknown command {other} — try `help`"),
        }
    }
}

fn report(machine: &Machine, debugger: &Debugger, stop: Stop) {
    println!("  {}", debugger.describe_stop(machine, stop));
}

fn number(text: Option<&&str>, fallback: i64) -> i64 {
    text.and_then(|t| t.parse().ok()).unwrap_or(fallback)
}

fn exit_code(machine: &Machine) -> i32 {
    machine.exit_status.unwrap_or(0).clamp(0, 255) as i32
}
