//! Address translation.
//!
//! Three levels of 729 entries, driven entirely through system registers —
//! the MMU needed no new instructions at all, which is why ISA 2.0's major
//! bump is about `RDSYS` and `WRSYS` changing meaning rather than anything
//! being added.
//!
//! The one surprise is that **pages are centred, not aligned**. Splitting a
//! balanced address into a page number and an offset is exactly what `DIV` and
//! `REM` do: the offset is the centred remainder, so it is signed and lies in
//! ±9,841, and the page number is the quotient rounded to nearest. Page `n`
//! therefore covers `n*19683 ± 9841`, straddling the multiple rather than
//! starting at it.
//!
//! Using the machine's own arithmetic beats inventing a second kind of
//! division that exists only here. It costs page 0's negative half, which lies
//! in device space and can never be mapped.

use t27_core::isa::mmu;
use t27_core::{field, wrap};

/// What an access is for. A page may permit one and forbid another.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Access {
    Fetch,
    Read,
    Write,
}

impl Access {
    /// Which trit of a page table entry has to be +1.
    pub fn permission_trit(self) -> u32 {
        match self {
            Access::Fetch => mmu::pte::EXECUTE,
            Access::Read => mmu::pte::READ,
            Access::Write => mmu::pte::WRITE,
        }
    }
}

/// A page table entry, unpacked.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Entry {
    pub kind: i64,
    pub read: bool,
    pub write: bool,
    pub execute: bool,
    pub user: bool,
    pub ppn: i64,
}

impl Entry {
    pub fn decode(word: i64) -> Self {
        let trit = |lo: u32| field(word, lo, 1) == 1;
        Self {
            kind: field(word, mmu::pte::KIND, 1),
            read: trit(mmu::pte::READ),
            write: trit(mmu::pte::WRITE),
            execute: trit(mmu::pte::EXECUTE),
            user: trit(mmu::pte::USER),
            ppn: field(word, mmu::pte::PPN, mmu::pte::PPN_WIDTH),
        }
    }

    /// Build one, for a kernel that would rather not assemble trits by hand.
    pub fn leaf(ppn: i64, read: bool, write: bool, execute: bool, user: bool) -> i64 {
        Self::encode(1, ppn, read, write, execute, user)
    }

    pub fn table(ppn: i64) -> i64 {
        Self::encode(-1, ppn, false, false, false, false)
    }

    fn encode(kind: i64, ppn: i64, read: bool, write: bool, execute: bool, user: bool) -> i64 {
        let mut word = 0i64;
        word = t27_core::with_field(word, mmu::pte::KIND, 1, kind);
        word = t27_core::with_field(word, mmu::pte::READ, 1, read as i64);
        word = t27_core::with_field(word, mmu::pte::WRITE, 1, write as i64);
        word = t27_core::with_field(word, mmu::pte::EXECUTE, 1, execute as i64);
        word = t27_core::with_field(word, mmu::pte::USER, 1, user as i64);
        t27_core::with_field(word, mmu::pte::PPN, mmu::pte::PPN_WIDTH, ppn)
    }

    pub fn permits(self, access: Access) -> bool {
        match access {
            Access::Fetch => self.execute,
            Access::Read => self.read,
            Access::Write => self.write,
        }
    }
}

/// The page containing an address, and the offset within it.
///
/// This is `DIV` and `REM` by the page size, which is what makes pages centred.
#[inline]
pub fn split(address: i64) -> (i64, i64) {
    let offset = wrap(address, mmu::OFFSET_TRITS);
    ((address - offset) / mmu::PAGE_TRYTES, offset)
}

#[inline]
pub fn join(page: i64, offset: i64) -> i64 {
    page * mmu::PAGE_TRYTES + offset
}

/// The index into the table at `level`, where level 0 is the last one walked.
#[inline]
pub fn index(page: i64, level: u32) -> i64 {
    field(page, level * mmu::INDEX_TRITS, mmu::INDEX_TRITS)
}

/// Where entry `index` of a table at `base` lives.
///
/// The index is balanced, so it runs ±364 and has to be biased before it can
/// be a position in an array of 729.
#[inline]
pub fn entry_address(base: i64, index: i64) -> i64 {
    let bias = (mmu::ENTRIES_PER_TABLE - 1) / 2;
    base + (index + bias) * t27_core::isa::TRYTES_PER_WORD
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_page_is_centred_on_its_multiple() {
        // Page 1 runs from 19683 - 9841 to 19683 + 9841.
        assert_eq!(split(mmu::PAGE_TRYTES), (1, 0));
        assert_eq!(split(mmu::PAGE_TRYTES + 9_841), (1, 9_841));
        assert_eq!(split(mmu::PAGE_TRYTES - 9_841), (1, -9_841));
        // One further and it is the next page along.
        assert_eq!(split(mmu::PAGE_TRYTES + 9_842).0, 2);
        assert_eq!(split(mmu::PAGE_TRYTES - 9_842).0, 0);
    }

    #[test]
    fn splitting_and_rejoining_is_the_identity() {
        for address in [0i64, 1, -1, 19_683, 20_000, -20_000, 1_000_000, 3_812_798_742_493] {
            let (page, offset) = split(address);
            assert_eq!(join(page, offset), address, "{address}");
            assert!(offset.abs() <= 9_841);
        }
    }

    #[test]
    fn the_three_levels_reconstruct_the_page_number() {
        for page in [0i64, 1, -1, 364, -364, 100_000, -100_000] {
            let rebuilt: i64 = (0..mmu::LEVELS)
                .map(|level| index(page, level) * t27_core::POW3[(level * mmu::INDEX_TRITS) as usize])
                .sum();
            assert_eq!(rebuilt, page, "page {page}");
        }
    }

    #[test]
    fn entries_are_biased_into_a_real_array_position() {
        // Index -364 is entry 0; index +364 is the last of 729.
        assert_eq!(entry_address(0, -364), 0);
        assert_eq!(entry_address(0, 0), 364 * 3);
        assert_eq!(entry_address(0, 364), 728 * 3);
    }

    #[test]
    fn an_entry_survives_encoding() {
        let word = Entry::leaf(1234, true, false, true, true);
        let entry = Entry::decode(word);
        assert_eq!(entry.kind, 1);
        assert_eq!(entry.ppn, 1234);
        assert!(entry.read && entry.execute && entry.user);
        assert!(!entry.write);

        let pointer = Entry::decode(Entry::table(77));
        assert_eq!(pointer.kind, -1, "one trit says table, absent or page");
        assert_eq!(pointer.ppn, 77);

        assert_eq!(Entry::decode(0).kind, 0, "an all-zero entry is not present");
    }
}
