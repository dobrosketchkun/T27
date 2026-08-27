//! Writing the whole machine to a file, and reading it back.
//!
//! Everything that survives is state the guest can observe: registers, system
//! registers, RAM, and whatever each device says its own state is. What does
//! *not* survive is the world outside — a console's history, a window, the
//! host clock. A snapshot restores the computation, in the same sense reverse
//! execution does, and for the same reason.
//!
//! RAM is run-length encoded. A machine with 43 million trytes is almost all
//! zeros, and storing them literally would make an 86MB file out of a hundred
//! kilobytes of actual state.

use crate::Machine;
use t27_core::isa;

/// `'S'`, `'N'`, `'P'` as three trytes, the same trick the executable header
/// uses, so a hex dump of the first six bytes says what the file is.
pub const MAGIC: i64 = 83 + 78 * 19_683 + 80 * 387_420_489;
pub const VERSION: i64 = 1;

pub struct Writer {
    out: Vec<u8>,
}

impl Writer {
    fn new() -> Self {
        Self { out: Vec::new() }
    }

    fn word(&mut self, value: i64) {
        self.out.extend_from_slice(&value.to_le_bytes());
    }

    fn words(&mut self, values: &[i64]) {
        self.word(values.len() as i64);
        for value in values {
            self.word(*value);
        }
    }
}

struct Reader<'a> {
    data: &'a [u8],
    at: usize,
}

impl<'a> Reader<'a> {
    fn word(&mut self) -> Result<i64, String> {
        let end = self.at + 8;
        if end > self.data.len() {
            return Err("snapshot ends in the middle of a value".into());
        }
        let value = i64::from_le_bytes(self.data[self.at..end].try_into().unwrap());
        self.at = end;
        Ok(value)
    }

    fn tryte(&mut self) -> Result<i16, String> {
        let end = self.at + 2;
        if end > self.data.len() {
            return Err("snapshot ends in the middle of a tryte".into());
        }
        let value = i16::from_le_bytes(self.data[self.at..end].try_into().unwrap());
        self.at = end;
        Ok(value)
    }

    fn words(&mut self) -> Result<Vec<i64>, String> {
        let count = self.word()?;
        if count < 0 {
            return Err("snapshot claims a negative length".into());
        }
        (0..count).map(|_| self.word()).collect()
    }
}

/// Two kinds of chunk, told apart by the sign of the count — which is the
/// obvious encoding on a machine whose numbers are signed by nature.
///
/// A positive count repeats one value; a negative one is followed by that many
/// trytes as they are. Repeats alone are not enough: a painted screen stores
/// two *different* trytes per pixel, so every run is length one and run-length
/// encoding on its own makes the file larger than the memory it describes.
const MINIMUM_REPEAT: usize = 4;

fn encode_ram(ram: &[i16], writer: &mut Writer) {
    let mut chunks: Vec<(i64, Vec<i16>)> = Vec::new();
    let mut at = 0;
    while at < ram.len() {
        let value = ram[at];
        let mut run = 1;
        while at + run < ram.len() && ram[at + run] == value {
            run += 1;
        }
        if run >= MINIMUM_REPEAT {
            chunks.push((run as i64, vec![value]));
            at += run;
        } else {
            // Gather everything up to the next worthwhile repeat.
            let start = at;
            while at < ram.len() {
                let mut ahead = 1;
                while at + ahead < ram.len() && ram[at + ahead] == ram[at] {
                    ahead += 1;
                }
                if ahead >= MINIMUM_REPEAT {
                    break;
                }
                at += ahead;
            }
            chunks.push((-((at - start) as i64), ram[start..at].to_vec()));
        }
    }

    writer.word(ram.len() as i64);
    writer.word(chunks.len() as i64);
    for (count, values) in chunks {
        writer.word(count);
        if count > 0 {
            writer.word(values[0] as i64);
        } else {
            for value in values {
                writer.out.extend_from_slice(&value.to_le_bytes());
            }
        }
    }
}

fn decode_ram(reader: &mut Reader) -> Result<Vec<i16>, String> {
    let length = reader.word()?;
    let runs = reader.word()?;
    if length < 0 || runs < 0 {
        return Err("snapshot claims a negative size".into());
    }
    let mut ram = Vec::with_capacity(length as usize);
    for _ in 0..runs {
        let count = reader.word()?;
        if count > 0 {
            let value = reader.word()?;
            if ram.len() as i64 + count > length {
                return Err("snapshot's chunks do not add up to its size".into());
            }
            ram.resize(ram.len() + count as usize, value as i16);
        } else {
            let count = -count;
            if count == 0 || ram.len() as i64 + count > length {
                return Err("snapshot's chunks do not add up to its size".into());
            }
            for _ in 0..count {
                ram.push(reader.tryte()?);
            }
        }
    }
    if ram.len() as i64 != length {
        return Err("snapshot's runs do not add up to its size".into());
    }
    Ok(ram)
}

impl Machine {
    /// The whole machine, as bytes.
    pub fn snapshot(&self) -> Vec<u8> {
        let mut writer = Writer::new();
        writer.word(MAGIC);
        writer.word(VERSION);
        writer.word(isa::format::VERSION_MAJOR);
        writer.word(isa::format::VERSION_MINOR);

        writer.word(self.pc);
        writer.word(self.steps as i64);
        writer.word(self.halted as i64);
        writer.word(self.exit_status.unwrap_or(i64::MIN));
        // i128 does not fit a word, so it goes as two.
        writer.word((self.now_ns() >> 64) as i64);
        writer.word(self.now_ns() as u64 as i64);

        writer.words(&self.regs);
        writer.words(&self.sys);
        encode_ram(self.ram_slice(), &mut writer);

        let saved: Vec<(i64, Vec<i64>)> = self.device_states();
        writer.word(saved.len() as i64);
        for (slot, state) in saved {
            writer.word(slot);
            writer.words(&state);
        }
        writer.out
    }

    /// Put a snapshot back. Anything wrong with the file is refused rather
    /// than half-applied.
    pub fn restore(&mut self, data: &[u8]) -> Result<(), String> {
        let mut reader = Reader { data, at: 0 };
        if reader.word()? != MAGIC {
            return Err("not a T27 snapshot".into());
        }
        if reader.word()? != VERSION {
            return Err("a snapshot from a different version of this format".into());
        }
        let (major, minor) = (reader.word()?, reader.word()?);
        if !isa::format::accepts(major, minor) {
            return Err(format!(
                "a snapshot of ISA {major}.{minor}, which this machine does not implement"
            ));
        }

        let pc = reader.word()?;
        let steps = reader.word()?;
        let halted = reader.word()? != 0;
        let exit = reader.word()?;
        let high = reader.word()?;
        let low = reader.word()?;

        let regs = reader.words()?;
        let sys = reader.words()?;
        if regs.len() != isa::REGISTERS || sys.len() != isa::sysreg::COUNT {
            return Err("a snapshot with a different number of registers".into());
        }
        let ram = decode_ram(&mut reader)?;

        let count = reader.word()?;
        let mut states = Vec::new();
        for _ in 0..count {
            let slot = reader.word()?;
            states.push((slot, reader.words()?));
        }

        // Nothing has been changed until here, so a bad file leaves the
        // machine exactly as it was.
        self.pc = pc;
        self.steps = steps as u64;
        self.halted = halted;
        self.exit_status = (exit != i64::MIN).then_some(exit);
        self.set_now_ns(((high as i128) << 64) | (low as u64 as i128));
        self.regs.copy_from_slice(&regs);
        self.sys.copy_from_slice(&sys);
        self.replace_ram(ram);
        self.load_device_states(&states);
        Ok(())
    }
}
