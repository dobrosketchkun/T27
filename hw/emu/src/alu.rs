//! Arithmetic, the fast way.
//!
//! Everything here uses the host's own integers — `i64` where a word fits,
//! `i128` where a product does not — and wraps afterwards. That is the whole
//! bet of PROJECT.md §2, and it is deliberately a different shape of algorithm
//! from `t27_core::reference`, which does the same work on trit vectors with
//! hand-propagated carries. The differential fuzzer plays them against each
//! other.

use t27_core::{POW3, WORD_TRITS, from_trits, sign, to_trits, wrap, wrap_word};

// Most arithmetic is on pointers, counters and small offsets. Leave
// already representable values alone, including both word boundaries.
#[inline]
fn narrow(value: i64) -> i64 {
    if (t27_core::WORD_MIN..=t27_core::WORD_MAX).contains(&value) {
        value
    } else {
        wrap_word(value)
    }
}

pub fn add(a: i64, b: i64) -> i64 {
    narrow(a + b)
}

pub fn sub(a: i64, b: i64) -> i64 {
    narrow(a - b)
}

pub fn neg(a: i64) -> i64 {
    -a // symmetric range: no overflow is possible, unlike two's complement
}

/// Low and high words of the 54-trit product.
pub fn mul(a: i64, b: i64) -> (i64, i64) {
    let full = a as i128 * b as i128;
    let modulus = POW3[WORD_TRITS] as i128;
    let half = (modulus - 1) / 2;

    let mut low = full % modulus;
    if low > half {
        low -= modulus;
    } else if low < -half {
        low += modulus;
    }
    // Exact: `full - low` is a multiple of 3^27 by construction.
    let high = (full - low) / modulus;
    (low as i64, high as i64)
}

/// Quotient and remainder, rounding to nearest with ties away from zero.
/// `None` if the divisor is zero.
pub fn div_rem(a: i64, b: i64) -> Option<(i64, i64)> {
    if b == 0 {
        return None;
    }
    // Both operands are signed 27-trit words. Even after rounding,
    // |q * d| <= |n| + |d| / 2 and 2 * |r| fits easily in i64.
    let (n, d) = (a, b);
    let mut q = n / d; // truncating, so |r| < |d|
    let mut r = n - q * d;
    if 2 * r.abs() >= d.abs() {
        // Nudge away from zero. `>=` rather than `>` is what makes ties round
        // outward rather than inward.
        q += if (r > 0) == (d > 0) { 1 } else { -1 };
        r = n - q * d;
    }
    Some((q, r))
}

/// The sign of `a - b`, computed so that no subtraction can wrap.
///
/// The difference of two words needs 28 trits in the worst case, so `SUB`
/// followed by `BR3` can compare two extreme values and report the wrong
/// order. Here the subtraction happens in `i64`, which holds the full
/// difference, and only its sign escapes.
pub fn compare(a: i64, b: i64) -> i64 {
    sign(a - b) as i64
}

/// Shift by `amount` trits: positive toward the high end, negative toward the
/// low end.
pub fn shift(a: i64, amount: i64) -> i64 {
    if amount.unsigned_abs() >= WORD_TRITS as u64 {
        return 0;
    }
    if amount >= 0 {
        let factor = POW3[amount as usize];
        if let Some(value) = a.checked_mul(factor) {
            return narrow(value);
        }
        let scaled = a as i128 * factor as i128;
        let modulus = POW3[WORD_TRITS] as i128;
        let half = (modulus - 1) / 2;
        let mut low = scaled % modulus;
        if low > half {
            low -= modulus;
        } else if low < -half {
            low += modulus;
        }
        low as i64
    } else {
        // Dropping the low n trits is division by 3^n. Because 3^n is odd, no
        // exact tie can arise, so truncating the digits and rounding to
        // nearest are the same thing — one of the small conveniences of an
        // odd radix.
        div_rem(a, POW3[(-amount) as usize]).expect("3^n is never zero").0
    }
}

/// Rotate by `amount` trits within the word; nothing is lost.
pub fn rotate(a: i64, amount: i64) -> i64 {
    let by = amount.rem_euclid(WORD_TRITS as i64) as u32;
    if by == 0 {
        return a;
    }
    let keep = WORD_TRITS as u32 - by;
    // The low `keep` trits, as a value: wrapping to k trits *is* taking the
    // low k trits.
    let low = wrap(a, keep);
    let high = (a - low) / POW3[keep as usize]; // exact
    wrap_word(low * POW3[by as usize] + high)
}

fn tritwise(a: i64, b: i64, op: impl Fn(i8, i8) -> i8) -> i64 {
    let (ta, tb) = (to_trits(a, WORD_TRITS), to_trits(b, WORD_TRITS));
    let out: Vec<i8> = (0..WORD_TRITS).map(|i| op(ta[i], tb[i])).collect();
    from_trits(&out)
}

pub fn trit_min(a: i64, b: i64) -> i64 {
    tritwise(a, b, |x, y| if x < y { x } else { y })
}

pub fn trit_max(a: i64, b: i64) -> i64 {
    tritwise(a, b, |x, y| if x > y { x } else { y })
}

pub fn trit_consensus(a: i64, b: i64) -> i64 {
    tritwise(a, b, |x, y| if x == y { x } else { 0 })
}

pub fn trit_any(a: i64, b: i64) -> i64 {
    tritwise(a, b, |x, y| match x + y {
        s if s > 1 => 1,
        s if s < -1 => -1,
        s => s,
    })
}

pub fn trit_mul(a: i64, b: i64) -> i64 {
    tritwise(a, b, |x, y| x * y)
}
