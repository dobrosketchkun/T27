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
use t27_core::{isa, TRYTE_MIN, TRYTE_MAX, WORD_MIN, WORD_MAX};

/// `'S'`, `'N'`, `'P'` as three trytes, the same trick the executable header
/// uses, so a hex dump of the first six bytes says what the file is.
pub const MAGIC: i64 = 83 + 78 * 19_683 + 80 * 387_420_489;
pub const VERSION: i64 = 4;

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
        if !(TRYTE_MIN..=TRYTE_MAX).contains(&(value as i64)) {
            return Err("snapshot contains an invalid tryte".into());
        }
        Ok(value)
    }

    fn words(&mut self) -> Result<Vec<i64>, String> {
        let count = self.word()?;
        if count < 0 || count as u64 > ((self.data.len() - self.at) / 8) as u64 {
            return Err("snapshot claims an invalid word count".into());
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

fn decode_ram(reader: &mut Reader, maximum: usize) -> Result<Vec<i16>, String> {
    let length = reader.word()?;
    let runs = reader.word()?;
    if length < 0 || length as u64 > maximum as u64 || runs < 0
        || runs as u64 > ((reader.data.len() - reader.at) / 8) as u64 {
        return Err("snapshot RAM exceeds the configured capacity or has invalid runs".into());
    }
    let mut ram = Vec::with_capacity(length as usize);
    for _ in 0..runs {
        let count = reader.word()?;
        if count > 0 {
            let value = reader.word()?;
            if count > length - ram.len() as i64 || !(TRYTE_MIN..=TRYTE_MAX).contains(&value) {
                return Err("snapshot's chunks do not add up to its size".into());
            }
            ram.resize(ram.len() + count as usize, value as i16);
        } else {
            let count = count.checked_neg().ok_or("snapshot run overflows")?;
            if count == 0 || count > length - ram.len() as i64 {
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
        let halted = reader.word()?;
        let exit = reader.word()?;
        let high = reader.word()?;
        let low = reader.word()?;
        if !(WORD_MIN..=WORD_MAX).contains(&pc) || !(0..=1).contains(&halted)
            || steps < 0 || high < 0 || high > i64::MAX / 2
            || (exit != i64::MIN && !(WORD_MIN..=WORD_MAX).contains(&exit)) {
            return Err("snapshot has invalid machine state".into());
        }

        let regs = reader.words()?;
        let sys = reader.words()?;
        if regs.len() != isa::REGISTERS || sys.len() != isa::sysreg::COUNT {
            return Err("a snapshot with a different number of registers".into());
        }
        if regs.iter().chain(sys.iter()).any(|v| !(WORD_MIN..=WORD_MAX).contains(v)) {
            return Err("snapshot contains an invalid word".into());
        }
        let ram = decode_ram(&mut reader, self.ram_slice().len())?;

        let count = reader.word()?;
        let expected = self.device_states();
        if count != expected.len() as i64 {
            return Err("snapshot has a different set of devices".into());
        }
        let mut states = Vec::new();
        for _ in 0..count {
            let slot = reader.word()?;
            let state = reader.words()?;
            let shape = expected.iter().find(|(s, _)| *s == slot)
                .ok_or("snapshot names an unknown device")?;
            if states.iter().any(|(s, _)| *s == slot)
                || !valid_device(slot, &state, &shape.1) {
                return Err("snapshot has invalid or duplicate device state".into());
            }
            states.push((slot, state));
        }
        if reader.at != data.len() {
            return Err("snapshot has trailing data".into());
        }

        // Nothing has been changed until here, so a bad file leaves the
        // machine exactly as it was.
        self.pc = pc;
        self.steps = steps as u64;
        self.halted = halted != 0;
        self.exit_status = (exit != i64::MIN).then_some(exit);
        self.set_now_ns(((high as i128) << 64) | (low as u64 as i128));
        self.regs.copy_from_slice(&regs);
        self.sys.copy_from_slice(&sys);
        self.replace_ram(ram);
        self.load_device_states(&states);
        self.flush_tlb();
        self.history = None;
        Ok(())
    }
}

fn valid_device(slot: i64, state: &[i64], shape: &[i64]) -> bool {
    use isa::dev;
    let boolean = |v: i64| (0..=1).contains(&v);
    if slot == dev::BLOCK_SLOT {
        if state.len() < 13 || state[0] <= 0 || state[0] > isa::format::SECTOR_TRYTES
            || !boolean(state[4]) || !boolean(state[5]) || !boolean(state[6])
            || state[7] < 0 || state[7] as u64 > (state.len() - 13) as u64
            || !(-1..=3).contains(&state[8]) || state[9] < 0
            || !boolean(state[10]) || !boolean(state[11]) {
            return false;
        }
        let first = state[7] as usize;
        return first.is_multiple_of(state[0] as usize)
            && (state.len() - 13 - first).is_multiple_of(state[0] as usize)
            && state[12] >= 0
            && state[13..].iter().all(|v| (TRYTE_MIN..=TRYTE_MAX).contains(v))
            && state[1..4].iter().all(|v| (WORD_MIN..=WORD_MAX).contains(v));
    }
    // Older RTC snapshots predate the elapsed-time offset.
    if slot == dev::RTC_SLOT { return matches!(state.len(), 2 | 3); }
    if state.len() != shape.len() { return false; }
    match slot {
        dev::TIMER_SLOT => state.len() == 8 && state[0] >= 0 && state[0] <= i64::MAX / 2
            && state[4] >= 0 && state[4] <= i64::MAX / 2
            && (0..=WORD_MAX).contains(&state[3]) && boolean(state[6]) && boolean(state[7]),
        dev::FB_SLOT => state.len() == 5 && (1..=32768).contains(&state[0])
            && (1..=32768).contains(&state[1]) && (0..=WORD_MAX).contains(&state[2])
            && state[3] == shape[3] && boolean(state[4]),
        dev::ENTROPY_SLOT => state.len() == 3 && boolean(state[2])
            && state[..2].iter().all(|v| (0..=u32::MAX as i64).contains(v)),
        dev::NET_SLOT => state.len() == 8 && state[0] == shape[0] && boolean(state[6])
            && state.iter().all(|v| (WORD_MIN..=WORD_MAX).contains(v)),
        dev::MACHINE_SLOT => state.len() == 2 && state[0] == shape[0] && boolean(state[1]),
        _ => state.iter().all(|v| (WORD_MIN..=WORD_MAX).contains(v)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Block, NullConsole};

    #[test]
    fn malformed_sizes_values_and_devices_leave_the_machine_unchanged() {
        let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
        let good = m.snapshot();
        let mut reader = Reader { data: &good, at: 10 * 8 };
        reader.words().unwrap();
        reader.words().unwrap();
        let ram = reader.at;
        decode_ram(&mut reader, 4096).unwrap();
        let devices = reader.at;
        let mut corruptions = vec![
            (6 * 8, 2), (10 * 8, i64::MAX), (ram, i64::MAX),
            (ram + 16, i64::MIN), (ram + 24, TRYTE_MAX + 1),
            (devices, -1), (devices + 8, i64::MAX),
            (devices + 16, i64::MAX),
        ];
        // The block's sector size must never reach a division as zero.
        reader.word().unwrap();
        while reader.at < good.len() {
            let slot = reader.word().unwrap();
            let at = reader.at + 8;
            reader.words().unwrap();
            if slot == isa::dev::BLOCK_SLOT { corruptions.push((at, 0)); }
        }
        for (offset, value) in corruptions {
            let mut bad = good.clone();
            bad[offset..offset + 8].copy_from_slice(&value.to_le_bytes());
            assert!(m.restore(&bad).is_err(), "accepted corruption at {offset}");
            assert_eq!(m.snapshot(), good);
        }
        for end in 0..good.len() {
            assert!(m.restore(&good[..end]).is_err());
            assert_eq!(m.snapshot(), good);
        }
        let mut trailing = good.clone();
        trailing.push(0);
        assert!(m.restore(&trailing).is_err());
        assert_eq!(m.snapshot(), good);
    }
}
