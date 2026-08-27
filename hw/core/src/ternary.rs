//! Balanced ternary on top of the host's own integers.
//!
//! PROJECT.md §2: a word is a plain `i64` holding its value in balanced range,
//! so the host CPU does the arithmetic natively and we only wrap afterwards.
//! Digit form is needed for field extraction and display, and nothing else.

use crate::isa;

/// `POW3[n] == 3^n`. Stops at 39 because 3^40 overflows `i64`.
pub const POW3: [i64; 40] = {
    let mut table = [1i64; 40];
    let mut i = 1;
    while i < 40 {
        table[i] = table[i - 1] * 3;
        i += 1;
    }
    table
};

pub const WORD_TRITS: usize = isa::TRITS_PER_WORD as usize;
pub const TRYTE_TRITS: usize = isa::TRITS_PER_TRYTE as usize;

/// ±3,812,798,742,493 — and note `WORD_MIN == -WORD_MAX` exactly. Balanced
/// ternary has no asymmetric range, so the `abs(INT_MIN)` bug cannot exist.
pub const WORD_MAX: i64 = (POW3[WORD_TRITS] - 1) / 2;
pub const WORD_MIN: i64 = -WORD_MAX;

/// ±9,841.
pub const TRYTE_MAX: i64 = (POW3[TRYTE_TRITS] - 1) / 2;
pub const TRYTE_MIN: i64 = -TRYTE_MAX;

/// Largest magnitude representable in `width` balanced trits.
#[inline]
pub const fn max_magnitude(width: u32) -> i64 {
    (POW3[width as usize] - 1) / 2
}

/// Wrap a value into the balanced range of `width` trits.
#[inline]
pub fn wrap(value: i64, width: u32) -> i64 {
    let modulus = POW3[width as usize];
    let half = (modulus - 1) / 2;
    let mut r = value % modulus; // Rust's % is truncating, so r is in (-m, m)
    if r > half {
        r -= modulus;
    } else if r < -half {
        r += modulus;
    }
    r
}

#[inline]
pub fn wrap_word(value: i64) -> i64 {
    wrap(value, isa::TRITS_PER_WORD)
}

#[inline]
pub fn wrap_tryte(value: i64) -> i64 {
    wrap(value, isa::TRITS_PER_TRYTE)
}

/// −1, 0 or +1. In balanced ternary this is just the sign of the integer,
/// which is why the machine needs no flags register (PROJECT.md §1).
#[inline]
pub fn sign(value: i64) -> i8 {
    match value {
        v if v < 0 => -1,
        0 => 0,
        _ => 1,
    }
}

/// Digits of `value`, least significant first, each −1, 0 or +1.
pub fn to_trits(value: i64, count: usize) -> Vec<i8> {
    let mut v = wrap(value, count as u32);
    let mut out = vec![0i8; count];
    for slot in out.iter_mut() {
        let mut d = v % 3; // −2..=2
        if d == 2 {
            d = -1;
        } else if d == -2 {
            d = 1;
        }
        *slot = d as i8;
        v = (v - d) / 3;
    }
    out
}

/// Inverse of [`to_trits`].
pub fn from_trits(trits: &[i8]) -> i64 {
    trits
        .iter()
        .enumerate()
        .map(|(i, &t)| t as i64 * POW3[i])
        .sum()
}

/// Read the `width` trits starting at position `lo`, as a balanced value.
pub fn field(word: i64, lo: u32, width: u32) -> i64 {
    // Arithmetic rather than a trit vector, because this is the hottest
    // function in the emulator: decoding one instruction asks for the opcode
    // and then every operand, and a Vec allocated for each of them held the
    // machine to about a million instructions a second.
    //
    // The low `lo` trits of a balanced number *are* its centred remainder
    // modulo 3^lo, so removing them is an exact division and no trit is ever
    // written down.
    let low = wrap(word, lo);
    wrap((word - low) / POW3[lo as usize], width)
}

/// Return `word` with the `width` trits at `lo` replaced by `value`.
pub fn with_field(word: i64, lo: u32, width: u32, value: i64) -> i64 {
    // The same three pieces as `field`, put back together: what is below the
    // field, the field itself, and what is above it.
    let below = wrap(word, lo);
    let rest = (word - below) / POW3[lo as usize];
    let here = wrap(rest, width);
    let above = (rest - here) / POW3[width as usize];
    let replaced = above * POW3[width as usize] + wrap(value, width);
    wrap(replaced * POW3[lo as usize] + below, WORD_TRITS as u32)
}

/// `0t` followed by digits, most significant first: `format_trits(5, 3)` is
/// `"0t+--"`. Leading zeros are trimmed, but at least one digit remains.
pub fn format_trits(value: i64, count: usize) -> String {
    let trits = to_trits(value, count);
    let last = trits.iter().rposition(|&t| t != 0).unwrap_or(0);
    let mut s = String::with_capacity(last + 3);
    s.push_str("0t");
    for &t in trits[..=last].iter().rev() {
        s.push(match t {
            -1 => '-',
            0 => '0',
            _ => '+',
        });
    }
    s
}

/// Parse `0t+--`, or a bare `+--`. Returns `None` on any other character.
pub fn parse_trits(text: &str) -> Option<i64> {
    let digits = text.strip_prefix("0t").unwrap_or(text);
    if digits.is_empty() {
        return None;
    }
    let mut value = 0i64;
    for c in digits.chars() {
        let d = match c {
            '+' => 1,
            '0' => 0,
            '-' => -1,
            _ => return None,
        };
        value = value.checked_mul(3)?.checked_add(d)?;
    }
    Some(value)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn word_range_is_symmetric() {
        assert_eq!(WORD_MAX, 3_812_798_742_493);
        assert_eq!(WORD_MIN, -WORD_MAX);
        assert_eq!(TRYTE_MAX, 9_841);
    }

    /// E0 exit criterion: integer → trits → integer, over the whole range and
    /// both wraparound edges.
    #[test]
    fn round_trip_across_the_word_range() {
        let mut probes: Vec<i64> = vec![0, 1, -1, 5, -5, WORD_MAX, WORD_MIN, TRYTE_MAX, TRYTE_MIN];
        // A cheap deterministic spread — no rand dependency for one test.
        let mut x: i64 = 0x2545_F491_4F6C_DD1D;
        for _ in 0..20_000 {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            probes.push(wrap_word(x));
        }
        for v in probes {
            let trits = to_trits(v, WORD_TRITS);
            assert_eq!(from_trits(&trits), v, "round trip failed for {v}");
            assert!(trits.iter().all(|&t| (-1..=1).contains(&t)));
        }
    }

    #[test]
    fn wrapping_is_modular_and_lands_in_range() {
        assert_eq!(wrap_word(WORD_MAX + 1), WORD_MIN);
        assert_eq!(wrap_word(WORD_MIN - 1), WORD_MAX);
        assert_eq!(wrap_word(WORD_MAX + 2), WORD_MIN + 1);
        assert_eq!(wrap_tryte(TRYTE_MAX + 1), TRYTE_MIN);
        for w in 1..=WORD_TRITS as u32 {
            let limit = max_magnitude(w);
            for v in [-POW3[39] / 7, -1, 0, 1, POW3[39] / 5] {
                assert!(wrap(v, w).abs() <= limit);
            }
        }
    }

    #[test]
    fn negation_flips_every_trit() {
        // The reason NEG is free in balanced ternary.
        for v in [0, 1, -1, 42, -9_999, WORD_MAX, WORD_MIN] {
            let a = to_trits(v, WORD_TRITS);
            let b = to_trits(-v, WORD_TRITS);
            for i in 0..WORD_TRITS {
                assert_eq!(a[i], -b[i]);
            }
        }
    }

    #[test]
    fn fields_are_independent() {
        let w = with_field(with_field(0, 21, 6, 13), 18, 3, -4);
        assert_eq!(field(w, 21, 6), 13);
        assert_eq!(field(w, 18, 3), -4);
        assert_eq!(field(w, 0, 12), 0);
    }

    #[test]
    fn notation_round_trips() {
        assert_eq!(format_trits(5, WORD_TRITS), "0t+--");
        assert_eq!(parse_trits("0t+--"), Some(5));
        assert_eq!(format_trits(0, WORD_TRITS), "0t0");
        assert_eq!(parse_trits("0t+-x"), None);
        for v in [0, 1, -1, 728, -9_841, WORD_MAX, WORD_MIN] {
            let s = format_trits(v, WORD_TRITS);
            assert_eq!(parse_trits(&s), Some(v), "{s}");
        }
    }
}
