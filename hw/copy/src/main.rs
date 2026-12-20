//! Move a file between this computer and a T27 machine that is running `share`.
//!
//! A native binary, so it can go in the archive `do.py package` makes and a
//! machine there can talk to the computer it is running on. It was Python
//! first, which worked and could not be shipped.

use std::path::Path;
use std::process::ExitCode;

mod gui;
mod tree;
mod wire;

const USAGE: &str = "\
usage: t27-copy [options] <from> <to>

    t27-copy notes.txt t27:/notes.txt        onto the machine
    t27-copy t27:/system/testcard.png testcard.png      off it
    t27-copy --list t27:/system              what is there
    t27-copy --who                           which machines answer

`t27:` marks the side that is on the machine. Start the machine with

    --net 9001 --net-peer 9002

and run `share` on it; this listens on 9002 and talks to 9001 unless told
otherwise.

    --gui                open the Windows File Transfer app (also the default)
    --recursive          transfer a file or a whole folder; refuse existing destination
    --replace            replace one existing guest data file with guest permission
    --packed             five binary octets per guest word with a length header
    --text               convert UTF-8 to/from native character text (all selected files)
    --words              lossless native words (three signed 16-bit trytes per word)
    --entries <path>     list entries for the GUI, directories ending in /
    --port <port>         where this listens (default 9002)
    --peer <host:port>    where the machine is (default 9001, on this computer)
    --machine <n>         which machine, when several answer
";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args == ["--gui"] {
        return match gui::open() {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("{e}");
                ExitCode::FAILURE
            }
        };
    }
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("t27-copy: {message}");
            ExitCode::FAILURE
        }
    }
}

struct Options {
    port: u16,
    peer: String,
    machine: Option<(i64, i64)>,
    list: bool,
    who: bool,
    abort: bool,
    text: bool,
    words: bool,
    packed: bool,
    replace: bool,
    entries: bool,
    rest: Vec<String>,
}

fn parse_options() -> Result<Options, String> {
    let mut options = Options {
        // A machine started `--net 9001 --net-peer 9002` and this started with
        // nothing find each other, which is the case worth making effortless.
        port: 9002,
        peer: "9001".to_string(),
        machine: None,
        list: false,
        who: false,
        abort: false,
        text: false,
        words: false,
        packed: false,
        replace: false,
        entries: false,
        rest: Vec::new(),
    };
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
            "--port" => {
                options.port = value("--port")?
                    .parse()
                    .map_err(|_| "--port needs a port number")?
            }
            "--peer" => options.peer = value("--peer")?,
            "--machine" => {
                let number = value("--machine")?
                    .parse()
                    .map_err(|_| "--machine needs a number")?;
                options.machine = Some((number, 0));
            }
            "--list" => options.list = true,
            "--entries" => options.entries = true,
            "--recursive" => {}
            "--abort" => options.abort = true,
            "--text" => options.text = true,
            "--words" => options.words = true,
            "--packed" => options.packed = true,
            "--replace" => options.replace = true,
            "--who" => options.who = true,
            other if other.starts_with("--") => return Err(format!("unknown option {other}")),
            other => options.rest.push(other.to_string()),
        }
    }
    Ok(options)
}

/// `t27:/some/path` is on the machine; everything else is on this computer.
fn on_machine(text: &str) -> bool {
    text.starts_with("t27:")
}

fn machine_path(text: &str) -> &str {
    text.strip_prefix("t27:").unwrap_or(text)
}

fn run() -> Result<(), String> {
    let options = parse_options()?;
    if options.text as u8 + options.words as u8 + options.packed as u8 > 1 {
        return Err("Choose just one of --text, --words and --packed".into());
    }
    let format = if options.packed {
        tree::Format::Packed
    } else if options.words {
        tree::Format::Words
    } else if options.text {
        tree::Format::Text
    } else {
        tree::Format::Raw
    };
    let mut link = wire::Machine::new(options.port, &options.peer, options.machine)
        .map_err(|error| format!("cannot listen on port {}: {error}", options.port))?;

    if options.abort {
        link.ask(t27_core::isa::move_file::ABORT, 0, &[])
            .map_err(|e| e.to_string())?;
        return Ok(());
    }
    if options.who {
        let (low, _) = link.hello().map_err(|error| error.to_string())?;
        println!("  {low}");
        return Ok(());
    }

    if options.entries {
        return tree::list(
            &mut link,
            machine_path(options.rest.first().ok_or("--entries needs a folder")?),
        );
    }
    if options.list {
        let where_to = options.rest.first().ok_or("--list: which directory?")?;
        let words = link
            .read(machine_path(where_to), true)
            .map_err(|error| error.to_string())?;
        for line in wire::words_to_text(&words).lines() {
            println!("  {line}");
        }
        return Ok(());
    }

    if options.rest.len() != 2 {
        return Err(format!("exactly one from and one to\n\n{USAGE}"));
    }
    let (source, destination) = (&options.rest[0], &options.rest[1]);
    if on_machine(source) == on_machine(destination) {
        return Err("exactly one side is on the machine, marked t27:".into());
    }

    if on_machine(source) {
        if options.replace {
            return Err("--replace only applies to uploads".into());
        }
        tree::download(
            &mut link,
            machine_path(source),
            Path::new(destination),
            format,
        )
    } else {
        tree::upload(
            &mut link,
            Path::new(source),
            machine_path(destination),
            format,
            options.replace,
        )
    }
}
