//! Slow, obviously-correct implementations of every arithmetic operation.
//!
//! This is the oracle the differential fuzzer checks `hw/emu` against
//! (ROADMAP.md, E1). Everything here works on trit vectors with schoolbook
//! algorithms — carries propagated by hand, partial products accumulated one
//! at a time — while the emulator uses native `i64`/`i128` arithmetic. The two
//! are structurally different, which is the point: an algorithm this different
//! is unlikely to be wrong in the same way.
//!
//! Not everything can be checked this way. Division has no independent
//! formulation that is meaningfully different from the emulator's, so the
//! fuzzer tests it against its *defining properties* instead — see
//! `divrem_is_correct`, which is a stronger check than agreement with a second
//! implementation, because it validates against the specification rather than
//! against another coding of the same misunderstanding.

use crate::ternary::{POW3, WORD_TRITS, from_trits, to_trits};

/// Fold a digit into balanced range, returning the carry.
fn normalise(sum: i8) -> (i8, i8) {
    let mut digit = sum;
    let mut carry = 0i8;
    while digit > 1 {
        digit -= 3;
        carry += 1;
    }
    while digit < -1 {
        digit += 3;
        carry -= 1;
    }
    (digit, carry)
}

/// Addition, one trit at a time. Carry out of the top is discarded, which is
/// exactly the wrapping the spec requires.
pub fn add(a: i64, b: i64) -> i64 {
    let (ta, tb) = (to_trits(a, WORD_TRITS), to_trits(b, WORD_TRITS));
    let mut out = vec![0i8; WORD_TRITS];
    let mut carry = 0i8;
    for i in 0..WORD_TRITS {
        let (digit, next) = normalise(ta[i] + tb[i] + carry);
        out[i] = digit;
        carry = next;
    }
    from_trits(&out)
}

/// Negation is trit inversion — no borrow, no special case.
pub fn neg(a: i64) -> i64 {
    from_trits(&to_trits(a, WORD_TRITS).iter().map(|&t| -t).collect::<Vec<_>>())
}

pub fn sub(a: i64, b: i64) -> i64 {
    add(a, neg(b))
}

/// The full 54-trit product, as `(low, high)` words. Schoolbook: one shifted
/// partial product per non-zero trit of `b`.
pub fn mul_full(a: i64, b: i64) -> (i64, i64) {
    let (ta, tb) = (to_trits(a, WORD_TRITS), to_trits(b, WORD_TRITS));
    let mut acc = vec![0i8; WORD_TRITS * 2 + 1];

    for i in 0..WORD_TRITS {
        if tb[i] == 0 {
            continue;
        }
        let mut carry = 0i8;
        for j in 0..WORD_TRITS {
            let (digit, next) = normalise(acc[i + j] + ta[j] * tb[i] + carry);
            acc[i + j] = digit;
            carry = next;
        }
        // Whatever falls out of the top of the partial product lands one
        // place further up — a slot this step has not written and no earlier
        // step reached, so it is still zero and the carry cannot cascade.
        // Asserted rather than written as a propagation loop that looks like
        // it might do more than it can.
        let landing = i + WORD_TRITS;
        debug_assert_eq!(acc[landing], 0, "carry landed on an occupied trit");
        debug_assert!(carry.abs() <= 1, "carry out of a partial product exceeded one trit");
        acc[landing] = carry;
    }

    (
        from_trits(&acc[..WORD_TRITS]),
        from_trits(&acc[WORD_TRITS..WORD_TRITS * 2]),
    )
}

/// Shift by `amount` trits: positive toward the high end, negative toward the
/// low end. Trits pushed off either end are lost, vacated trits are zero.
pub fn shift(a: i64, amount: i64) -> i64 {
    if amount.unsigned_abs() >= WORD_TRITS as u64 {
        return 0;
    }
    let trits = to_trits(a, WORD_TRITS);
    let mut out = vec![0i8; WORD_TRITS];
    for i in 0..WORD_TRITS {
        let source = i as i64 - amount;
        if (0..WORD_TRITS as i64).contains(&source) {
            out[i] = trits[source as usize];
        }
    }
    from_trits(&out)
}

/// Rotate by `amount` trits within the word; nothing is lost.
pub fn rotate(a: i64, amount: i64) -> i64 {
    let by = amount.rem_euclid(WORD_TRITS as i64) as usize;
    let trits = to_trits(a, WORD_TRITS);
    let mut out = vec![0i8; WORD_TRITS];
    for i in 0..WORD_TRITS {
        out[(i + by) % WORD_TRITS] = trits[i];
    }
    from_trits(&out)
}

/// Apply a per-trit operation across two words.
pub fn tritwise(a: i64, b: i64, op: fn(i8, i8) -> i8) -> i64 {
    let (ta, tb) = (to_trits(a, WORD_TRITS), to_trits(b, WORD_TRITS));
    let out: Vec<i8> = (0..WORD_TRITS).map(|i| op(ta[i], tb[i])).collect();
    from_trits(&out)
}

pub fn trit_min(x: i8, y: i8) -> i8 {
    x.min(y)
}

pub fn trit_max(x: i8, y: i8) -> i8 {
    x.max(y)
}

/// Where the trits agree, that value; where they differ, unknown.
pub fn trit_consensus(x: i8, y: i8) -> i8 {
    if x == y { x } else { 0 }
}

/// Whichever trit has an opinion; zero only where they oppose.
pub fn trit_any(x: i8, y: i8) -> i8 {
    (x + y).clamp(-1, 1)
}

pub fn trit_mul(x: i8, y: i8) -> i8 {
    x * y
}

/// Does `(quotient, remainder)` satisfy the specification for `a / b`?
///
/// Checked against the definition rather than a second implementation:
///
///   1. `a == q*b + r` exactly, in wide arithmetic so nothing can wrap
///   2. `2*|r| <= |b|` — the remainder is centred on zero
///   3. on an exact tie, `|q|` is the larger of the two candidates
///
/// Together these pin down exactly one `(q, r)` for every `a` and non-zero
/// `b`, so anything that passes is right.
pub fn divrem_is_correct(a: i64, b: i64, quotient: i64, remainder: i64) -> Result<(), String> {
    let (a, b) = (a as i128, b as i128);
    let (q, r) = (quotient as i128, remainder as i128);

    if q * b + r != a {
        return Err(format!("{a} != {q}*{b} + {r}"));
    }
    if 2 * r.abs() > b.abs() {
        return Err(format!("remainder {r} is more than half of {b}"));
    }
    if 2 * r.abs() == b.abs() {
        // A tie: both q and q ∓ 1 satisfy the first two rules, and the spec
        // says to take the one further from zero.
        let other = if (r > 0) == (b > 0) { q + 1 } else { q - 1 };
        if q.abs() < other.abs() {
            return Err(format!("tie at {a}/{b} rounded toward zero: {q}, not {other}"));
        }
    }
    Ok(())
}

/// `3^n`, for checking shifts against multiplication.
pub fn power_of_three(n: u32) -> i64 {
    POW3[n as usize]
}
