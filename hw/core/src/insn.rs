//! Instruction encode and decode, driven entirely by the generated tables.
//!
//! Note what is absent: what an instruction *does*. Semantics live in
//! `t27-emu`. This file only knows shapes, which is all `spec/isa.toml`
//! defines and all the assembler needs to agree with (LAYOUT.md §2).

use crate::isa::{self, Format, InsnDef};
use crate::ternary::{field, with_field};

/// Every operand any format can carry. Fields the format does not use stay 0.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Operands {
    pub rd: i64,
    pub rs1: i64,
    pub rs2: i64,
    pub imm: i64,
    pub off_neg: i64,
    pub off_zero: i64,
    pub off_pos: i64,
}

impl Operands {
    fn get(&self, name: &str) -> i64 {
        match name {
            "rd" => self.rd,
            "rs1" => self.rs1,
            "rs2" => self.rs2,
            "imm" => self.imm,
            "off_neg" => self.off_neg,
            "off_zero" => self.off_zero,
            "off_pos" => self.off_pos,
            other => unreachable!("unknown field {other} — generated tables and Operands disagree"),
        }
    }

    fn set(&mut self, name: &str, value: i64) {
        match name {
            "rd" => self.rd = value,
            "rs1" => self.rs1 = value,
            "rs2" => self.rs2 = value,
            "imm" => self.imm = value,
            "off_neg" => self.off_neg = value,
            "off_zero" => self.off_zero = value,
            "off_pos" => self.off_pos = value,
            other => unreachable!("unknown field {other} — generated tables and Operands disagree"),
        }
    }
}

/// `r<n>` in source encodes as balanced `n - REGISTER_BIAS`; this undoes that.
#[inline]
pub fn register_index(encoded: i64) -> Option<usize> {
    let n = encoded + isa::REGISTER_BIAS;
    (0..isa::REGISTERS as i64).contains(&n).then_some(n as usize)
}

pub fn def_by_opcode(opcode: i64) -> Option<&'static InsnDef> {
    isa::INSNS.iter().find(|d| d.opcode == opcode)
}

pub fn def_by_mnemonic(mnemonic: &str) -> Option<&'static InsnDef> {
    isa::INSNS
        .iter()
        .find(|d| d.mnemonic.eq_ignore_ascii_case(mnemonic))
}

/// Read the opcode without knowing the format — every format puts it in the
/// same trits, which `spec/generate.py` verifies.
#[inline]
pub fn opcode_of(word: i64) -> i64 {
    field(word, isa::OPCODE_LO, isa::OPCODE_WIDTH)
}

/// One field, with its position known when this is compiled.
///
/// `field` takes the position as an argument, so its divisor is a value the
/// processor has to divide by; here it is a literal, and the compiler turns
/// every one of them into a multiply. Decoding asks for four or five fields
/// per instruction, so this is the difference between a division-bound
/// interpreter and one that is not.
#[inline(always)]
fn field_at<const LO: u32, const WIDTH: u32>(word: i64) -> i64 {
    const fn half(n: u32) -> i64 {
        (crate::ternary::POW3[n as usize] - 1) / 2
    }
    let low_modulus = crate::ternary::POW3[LO as usize];
    let mut low = word % low_modulus;
    if low > half(LO) {
        low -= low_modulus;
    } else if low < -half(LO) {
        low += low_modulus;
    }
    let rest = (word - low) / low_modulus;
    let modulus = crate::ternary::POW3[WIDTH as usize];
    let mut value = rest % modulus;
    if value > half(WIDTH) {
        value -= modulus;
    } else if value < -half(WIDTH) {
        value += modulus;
    }
    value
}

/// Opcode to definition, in one step.
///
/// `def_by_opcode` walks the whole instruction list comparing opcodes, which
/// is fine for an assembler and is once per *instruction executed* in an
/// emulator. Six trits of opcode is 729 possibilities, so the table costs
/// nothing and the search disappears.
static BY_OPCODE: [Option<&'static InsnDef>; 729] = {
    let mut table = [None; 729];
    let mut i = 0;
    while i < isa::INSNS.len() {
        let def = &isa::INSNS[i];
        let at = def.opcode + 364;
        if at >= 0 && at < 729 {
            table[at as usize] = Some(def);
        }
        i += 1;
    }
    table
};

/// The same answer as `decode`, by the shortest road.
///
/// The field positions are written out here rather than read from
/// `fields_of`, which makes this a second place that knows the encoding --
/// exactly what LAYOUT.md warns about. `the_fast_decoder_agrees` in the
/// emulator's tests is what keeps it honest: it decodes the same words both
/// ways and compares, for every instruction and every format.
#[inline]
pub fn decode_fast(word: i64) -> Option<(&'static InsnDef, Operands)> {
    let opcode = field_at::<21, 6>(word);
    let def = BY_OPCODE[(opcode + 364) as usize]?;
    let mut ops = Operands::default();
    match def.format {
        Format::R => {
            ops.rd = field_at::<18, 3>(word);
            ops.rs1 = field_at::<15, 3>(word);
            ops.rs2 = field_at::<12, 3>(word);
            ops.imm = field_at::<0, 12>(word);
        }
        Format::L => {
            ops.rd = field_at::<18, 3>(word);
            ops.imm = field_at::<0, 18>(word);
        }
        Format::B => {
            ops.rs1 = field_at::<18, 3>(word);
            ops.off_neg = field_at::<12, 6>(word);
            ops.off_zero = field_at::<6, 6>(word);
            ops.off_pos = field_at::<0, 6>(word);
        }
    }
    Some((def, ops))
}

pub fn decode(word: i64) -> Option<(&'static InsnDef, Operands)> {
    let def = def_by_opcode(opcode_of(word))?;
    let mut ops = Operands::default();
    for f in isa::fields_of(def.format) {
        if f.kind != "opcode" {
            ops.set(f.name, field(word, f.lo, f.width));
        }
    }
    Some((def, ops))
}

/// Errors an encoder can hit that a decoder never can.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EncodeError {
    /// A value too large for the trits allotted to it.
    OutOfRange {
        field: &'static str,
        value: i64,
        limit: i64,
    },
}

impl std::fmt::Display for EncodeError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            EncodeError::OutOfRange {
                field,
                value,
                limit,
            } => write!(f, "{field} = {value} does not fit in ±{limit}"),
        }
    }
}

impl std::error::Error for EncodeError {}

pub fn encode(def: &InsnDef, ops: &Operands) -> Result<i64, EncodeError> {
    let mut word = 0i64;
    for f in isa::fields_of(def.format) {
        let value = if f.kind == "opcode" {
            def.opcode
        } else {
            ops.get(f.name)
        };
        let limit = crate::ternary::max_magnitude(f.width);
        if value.abs() > limit {
            return Err(EncodeError::OutOfRange {
                field: f.name,
                value,
                limit,
            });
        }
        word = with_field(word, f.lo, f.width, value);
    }
    Ok(word)
}

/// Which format an opcode uses, or `None` if the opcode is unassigned.
pub fn format_of(opcode: i64) -> Option<Format> {
    def_by_opcode(opcode).map(|d| d.format)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ternary::WORD_TRITS;

    #[test]
    fn every_instruction_round_trips() {
        for def in isa::INSNS {
            let mut ops = Operands::default();
            // Fill each field with the largest value it can hold, alternating
            // sign, so a field that overlaps its neighbour cannot survive.
            for (i, f) in isa::fields_of(def.format).iter().enumerate() {
                if f.kind == "opcode" {
                    continue;
                }
                let limit = crate::ternary::max_magnitude(f.width);
                ops.set(f.name, if i % 2 == 0 { limit } else { -limit });
            }
            let word = encode(def, &ops).expect("in-range operands should encode");
            let (back, decoded) = decode(word).expect("just-encoded word should decode");
            assert_eq!(back.mnemonic, def.mnemonic);
            assert_eq!(decoded, ops, "{} operands survived encoding", def.mnemonic);
        }
    }

    #[test]
    fn nop_is_the_all_zero_word() {
        let (def, ops) = decode(0).expect("zero decodes");
        assert_eq!(def.mnemonic, "NOP");
        assert_eq!(ops, Operands::default());
    }

    #[test]
    fn out_of_range_operands_are_refused() {
        let def = def_by_mnemonic("ADDI").unwrap();
        let ops = Operands {
            imm: crate::ternary::max_magnitude(12) + 1,
            ..Default::default()
        };
        assert!(matches!(
            encode(def, &ops),
            Err(EncodeError::OutOfRange { field: "imm", .. })
        ));
    }

    #[test]
    fn register_names_map_onto_the_field_exactly() {
        // r0..r26 must cover the 3-trit range with nothing left over.
        assert_eq!(register_index(-isa::REGISTER_BIAS), Some(0));
        assert_eq!(register_index(isa::REGISTER_BIAS), Some(isa::REGISTERS - 1));
        assert_eq!(register_index(isa::REGISTER_BIAS + 1), None);
    }

    #[test]
    fn unassigned_opcodes_do_not_decode() {
        let highest = isa::INSNS.iter().map(|d| d.opcode).max().unwrap();
        let word = with_field(0, isa::OPCODE_LO, isa::OPCODE_WIDTH, highest + 1);
        assert!(decode(word).is_none());
        let _ = WORD_TRITS;
    }
}
