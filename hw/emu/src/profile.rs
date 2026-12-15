//! Optional host counters. Like instruction coverage, these never enter
//! guest memory or snapshots. Counts include work done before a restore.
use std::collections::BTreeMap;
use t27_core::isa::mmu;

const PERIOD: u64 = 1009;
const MAX_SITES: usize = 32768;

#[derive(Default)]
pub struct Profile {
    pub fetches: u64,
    pub page_hits: u64,
    pub decode_misses: u64,
    pub tlb_hits: u64,
    pub tlb_misses: u64,
    pub irq_checks: u64,
    pub irq_scans: u64,
    /// User page table root (None in the kernel), then program counter.
    pub samples: BTreeMap<(Option<i64>, i64), u64>,
    pub dropped: u64,
}

impl Profile {
    pub(crate) fn fetched(&mut self, (mode, root): (i64, i64), pc: i64) {
        self.fetches += 1;
        if !self.fetches.is_multiple_of(PERIOD) {
            return;
        }
        let key = ((mode == mmu::USER).then_some(root), pc);
        if self.samples.len() >= MAX_SITES && !self.samples.contains_key(&key) {
            self.dropped += 1;
            return;
        }
        *self.samples.entry(key).or_default() += 1;
    }
}
