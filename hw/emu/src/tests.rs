//! Instruction behaviour, plus the differential fuzzer E1 exists for.

use super::*;
use t27_core::isa::REGISTER_BIAS;
use t27_core::{
    Operands, POW3, WORD_MAX, WORD_MIN, WORD_TRITS, def_by_mnemonic, encode, from_trits, reference,
    to_trits,
};

// ─── helpers ───────────────────────────────────────────────────────────────

fn asm(program: &[(&str, Operands)]) -> Vec<i16> {
    let mut image = Vec::new();
    for (mnemonic, ops) in program {
        let def = def_by_mnemonic(mnemonic).expect("known mnemonic");
        let word = encode(def, ops).expect("in-range operands");
        let trits = to_trits(word, WORD_TRITS);
        for i in 0..3 {
            image.push(from_trits(&trits[i * 9..i * 9 + 9]) as i16);
        }
    }
    image
}

fn reg(n: usize) -> i64 {
    n as i64 - REGISTER_BIAS
}

fn machine(program: &[(&str, Operands)]) -> (Machine, BufferConsole) {
    let console = BufferConsole::new();
    let mut m = Machine::standard(4096, Box::new(console.clone()), Block::empty());
    m.load(&asm(program), 0).expect("image should fit");
    (m, console)
}

fn bare(ram: usize) -> Machine {
    let mut m = Machine::new(ram);
    m.attach(Box::new(Serial::new(Box::new(NullConsole))));
    m
}

fn run(program: &[(&str, Operands)]) -> (Machine, String) {
    let (mut m, console) = machine(program);
    m.run(10_000).expect("program should not fault");
    (m, console.text())
}

/// Deterministic xorshift64. No dependency, and the same sequence every run,
/// so a failure is always reproducible.
struct Rng(i64);

impl Rng {
    fn new(seed: i64) -> Self {
        Self(seed)
    }

    fn next_word(&mut self) -> i64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        t27_core::wrap_word(x)
    }
}

/// Values that break things: the range ends, the identities, the powers of the
/// radix, and the tryte boundaries.
fn edge_cases() -> Vec<i64> {
    let mut values = vec![0, 1, -1, 2, -2, 3, -3, WORD_MAX, WORD_MIN, 9_841, -9_841, 9_842];
    for n in 0..WORD_TRITS {
        values.push(POW3[n]);
        values.push(-POW3[n]);
        values.push(POW3[n] - 1);
    }
    values
}

// ─── instruction behaviour ────────────────────────────────────────────────

#[test]
fn arithmetic_and_halt() {
    let (m, _) = run(&[
        ("LDI", Operands { rd: reg(1), imm: 100, ..Default::default() }),
        ("LDI", Operands { rd: reg(2), imm: 42, ..Default::default() }),
        ("SUB", Operands { rd: reg(3), rs1: reg(1), rs2: reg(2), ..Default::default() }),
        ("NEG", Operands { rd: reg(4), rs1: reg(3), ..Default::default() }),
        ("HALT", Operands::default()),
    ]);
    assert_eq!(m.regs[3], 58);
    assert_eq!(m.regs[4], -58);
    assert!(m.halted);
}

#[test]
fn r0_reads_zero_and_discards_writes() {
    let (m, _) = run(&[
        ("LDI", Operands { rd: reg(0), imm: 999, ..Default::default() }),
        ("ADD", Operands { rd: reg(1), rs1: reg(0), rs2: reg(0), ..Default::default() }),
        ("HALT", Operands::default()),
    ]);
    assert_eq!(m.regs[0], 0);
    assert_eq!(m.regs[1], 0);
}

#[test]
fn three_way_branch_picks_by_sign() {
    for (value, expected) in [(-7i64, 10i64), (0, 20), (7, 30)] {
        let (m, _) = run(&[
            ("LDI", Operands { rd: reg(1), imm: value, ..Default::default() }),
            ("BR3", Operands { rs1: reg(1), off_neg: 0, off_zero: 2, off_pos: 4, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 10, ..Default::default() }),
            ("HALT", Operands::default()),
            ("LDI", Operands { rd: reg(2), imm: 20, ..Default::default() }),
            ("HALT", Operands::default()),
            ("LDI", Operands { rd: reg(2), imm: 30, ..Default::default() }),
            ("HALT", Operands::default()),
        ]);
        assert_eq!(m.regs[2], expected, "sign {value}");
    }
}

#[test]
fn cmp_is_correct_where_sub_would_wrap() {
    // SUB then BR3 is the fast idiom but overflows on extreme operands; CMP is
    // the one that is always right. This is the case that motivates it.
    let mut m = bare(4096);
    m.regs[1] = WORD_MAX;
    m.regs[2] = WORD_MIN;
    m.load(
        &asm(&[
            ("SUB", Operands { rd: reg(3), rs1: reg(1), rs2: reg(2), ..Default::default() }),
            ("CMP", Operands { rd: reg(4), rs1: reg(1), rs2: reg(2), ..Default::default() }),
            ("HALT", Operands::default()),
        ]),
        0,
    )
    .unwrap();
    m.run(100).unwrap();

    // WORD_MAX - WORD_MIN needs 28 trits, so SUB wraps and reports the wrong
    // sign; CMP still says "greater".
    assert_eq!(m.regs[3], -1, "SUB is expected to wrap here");
    assert_eq!(m.regs[4], 1, "CMP must not");
}

#[test]
fn mul_high_and_low_reconstruct_the_exact_product() {
    for (a, b) in [(WORD_MAX, WORD_MAX), (WORD_MIN, WORD_MAX), (123_456_789, -987_654_321)] {
        let (low, high) = alu::mul(a, b);
        let rebuilt = high as i128 * POW3[WORD_TRITS] as i128 + low as i128;
        assert_eq!(rebuilt, a as i128 * b as i128, "{a} * {b}");
    }
}

#[test]
fn division_by_zero_traps() {
    let (mut m, _) = machine(&[
        ("LDI", Operands { rd: reg(1), imm: 10, ..Default::default() }),
        ("DIV", Operands { rd: reg(2), rs1: reg(1), rs2: reg(0), ..Default::default() }),
        ("HALT", Operands::default()),
    ]);
    let fault = m.run(100).expect_err("dividing by zero must trap");
    assert!(matches!(fault, Fault::Unhandled { cause, .. } if cause == cause::DIVIDE_BY_ZERO));
}

#[test]
fn extreme_division_does_not_overflow() {
    // The two's-complement `abs(INT_MIN)` bug has no analogue here: the range
    // is symmetric, so WORD_MIN / -1 is an ordinary result.
    assert_eq!(alu::div_rem(WORD_MIN, -1), Some((WORD_MAX, 0)));
    assert_eq!(alu::neg(WORD_MIN), WORD_MAX);
}

#[test]
fn a_trap_handler_receives_cause_and_value() {
    // Install a handler, syscall into it, read CAUSE and TVAL, return.
    let handler = 8 * isa::TRYTES_PER_WORD;
    let (mut m, _) = machine(&[
        ("LDI", Operands { rd: reg(1), imm: handler, ..Default::default() }),
        ("WRSYS", Operands { rs2: reg(1), imm: sysreg::TVEC, ..Default::default() }),
        ("TRAP", Operands { imm: 77, ..Default::default() }),
        ("LDI", Operands { rd: reg(5), imm: 999, ..Default::default() }), // resumed here
        ("HALT", Operands::default()),
        ("NOP", Operands::default()),
        ("NOP", Operands::default()),
        ("NOP", Operands::default()),
        // handler at word 8:
        ("RDSYS", Operands { rd: reg(2), imm: sysreg::CAUSE, ..Default::default() }),
        ("RDSYS", Operands { rd: reg(3), imm: sysreg::TVAL, ..Default::default() }),
        ("TRET", Operands::default()),
    ]);
    m.run(100).expect("the handler should return cleanly");

    assert_eq!(m.regs[2], cause::SYSCALL);
    assert_eq!(m.regs[3], 77);
    assert_eq!(m.regs[5], 999, "TRET must resume after the TRAP, not on it");
}

#[test]
fn an_unhandled_trap_reaches_the_host() {
    let mut m = bare(4096);
    m.load(&asm(&[("HALT", Operands::default())]), 0).unwrap();
    m.pc = m.ram_trytes() as i64 - 1; // a word starting here runs off the end
    let fault = m.run(10).expect_err("reading past RAM must fault");
    assert!(matches!(fault, Fault::Unhandled { cause, .. } if cause == cause::ADDRESS_FAULT));
}

#[test]
fn words_round_trip_through_memory() {
    let mut m = bare(4096);
    for v in edge_cases() {
        m.write_word(300, v).unwrap();
        assert_eq!(m.read_word(300).unwrap(), v, "{v}");
    }
}

#[test]
fn storing_to_a_negative_address_is_device_io() {
    let (_, text) = run(&[
        ("LDI", Operands { rd: reg(1), imm: 'h' as i64, ..Default::default() }),
        ("STW", Operands { rs2: reg(1), rs1: reg(0), imm: isa::dev::SERIAL_DATA, ..Default::default() }),
        ("HALT", Operands::default()),
    ]);
    assert_eq!(text, "h");
}

#[test]
fn calls_return_through_the_link_register() {
    let (m, _) = run(&[
        ("JAL", Operands { rd: reg(1), imm: 3 * isa::TRYTES_PER_WORD, ..Default::default() }),
        ("LDI", Operands { rd: reg(5), imm: 7, ..Default::default() }), // returned here
        ("HALT", Operands::default()),
        ("LDI", Operands { rd: reg(6), imm: 42, ..Default::default() }), // the callee
        ("JR", Operands { rs1: reg(1), imm: 0, ..Default::default() }),
    ]);
    assert_eq!(m.regs[6], 42, "the callee ran");
    assert_eq!(m.regs[5], 7, "and control came back");
}

#[test]
fn runaway_programs_hit_the_step_limit() {
    let mut m = bare(4096);
    m.load(&asm(&[("JMP", Operands { imm: 0, ..Default::default() })]), 0).unwrap();
    assert!(matches!(m.run(1_000), Err(Fault::StepLimit { .. })));
}

#[cfg(feature = "profile")]
#[test]
fn profile_counts_cache_hits_without_changing_execution() {
    let mut m = bare(60_000);
    let pc = isa::mmu::PAGE_TRYTES;
    m.load(&asm(&[("JMP", Operands { imm: pc, ..Default::default() })]), pc as usize).unwrap();
    m.pc = pc;
    assert!(matches!(m.run(2018), Err(Fault::StepLimit { .. })));
    assert_eq!(m.pc, pc);
    assert_eq!(m.profile.fetches, 2018);
    assert_eq!(m.profile.page_hits, 2017);
    assert_eq!(m.profile.decode_misses, 1);
    assert_eq!(m.profile.samples.get(&(None, pc)), Some(&2));
}

// ─── differential fuzzing ─────────────────────────────────────────────────
//
// The emulator's ALU works on host i64/i128; t27_core::reference does the same
// arithmetic on trit vectors with hand-propagated carries. Two algorithms that
// different are unlikely to be wrong in the same way.

fn check_against_reference(a: i64, b: i64, ops: &mut u64) -> Result<(), String> {
    // 4 arithmetic + 12 shift amounts x 2 + 5 tritwise + div + cmp
    *ops += 4 + 12 * 2 + 5 + 2;
    if alu::add(a, b) != reference::add(a, b) {
        return Err(format!("ADD {a} {b}: {} vs {}", alu::add(a, b), reference::add(a, b)));
    }
    if alu::sub(a, b) != reference::sub(a, b) {
        return Err(format!("SUB {a} {b}"));
    }
    if alu::neg(a) != reference::neg(a) {
        return Err(format!("NEG {a}"));
    }
    if alu::mul(a, b) != reference::mul_full(a, b) {
        return Err(format!(
            "MUL {a} {b}: {:?} vs {:?}",
            alu::mul(a, b),
            reference::mul_full(a, b)
        ));
    }
    for amount in [-40i64, -27, -26, -13, -1, 0, 1, 13, 26, 27, 40, b] {
        if alu::shift(a, amount) != reference::shift(a, amount) {
            return Err(format!(
                "SHF {a} by {amount}: {} vs {}",
                alu::shift(a, amount),
                reference::shift(a, amount)
            ));
        }
        if alu::rotate(a, amount) != reference::rotate(a, amount) {
            return Err(format!(
                "ROT {a} by {amount}: {} vs {}",
                alu::rotate(a, amount),
                reference::rotate(a, amount)
            ));
        }
    }

    let tritwise: [(&str, fn(i64, i64) -> i64, fn(i8, i8) -> i8); 5] = [
        ("TMIN", alu::trit_min, reference::trit_min),
        ("TMAX", alu::trit_max, reference::trit_max),
        ("TCONS", alu::trit_consensus, reference::trit_consensus),
        ("TANY", alu::trit_any, reference::trit_any),
        ("TMUL", alu::trit_mul, reference::trit_mul),
    ];
    for (name, fast, slow) in tritwise {
        if fast(a, b) != reference::tritwise(a, b, slow) {
            return Err(format!("{name} {a} {b}"));
        }
    }

    // Division has no meaningfully independent formulation, so it is checked
    // against its defining properties instead — a stronger test, because it
    // validates the specification rather than a second coding of it.
    if b != 0 {
        let (q, r) = alu::div_rem(a, b).expect("non-zero divisor");
        reference::divrem_is_correct(a, b, q, r).map_err(|e| format!("DIV {a} {b}: {e}"))?;
    }
    if alu::div_rem(a, 0).is_some() {
        return Err(format!("DIV {a} 0 should have no answer"));
    }

    // CMP must agree with ordering even where SUB wraps.
    let expected = match a.cmp(&b) {
        std::cmp::Ordering::Less => -1,
        std::cmp::Ordering::Equal => 0,
        std::cmp::Ordering::Greater => 1,
    };
    if alu::compare(a, b) != expected {
        return Err(format!("CMP {a} {b}"));
    }
    Ok(())
}

fn fuzz(rounds: u64, seed: i64) -> u64 {
    let mut rng = Rng::new(seed);
    let edges = edge_cases();
    let mut ops = 0u64;

    // Every edge case against every other, first.
    for &a in &edges {
        for &b in &edges {
            check_against_reference(a, b, &mut ops).unwrap_or_else(|e| panic!("edge case: {e}"));
        }
    }

    for round in 0..rounds {
        let (a, b) = (rng.next_word(), rng.next_word());
        check_against_reference(a, b, &mut ops).unwrap_or_else(|e| panic!("round {round}: {e}"));
        // Mix random against extreme, which is where wrapping bugs hide.
        let edge = edges[(round as usize) % edges.len()];
        check_against_reference(a, edge, &mut ops)
            .unwrap_or_else(|e| panic!("round {round} edge: {e}"));
        check_against_reference(edge, a, &mut ops)
            .unwrap_or_else(|e| panic!("round {round} edge: {e}"));
    }
    ops
}

#[test]
fn differential_fuzz() {
    fuzz(2_000, 0x2545_F491_4F6C_DD1D);
}

/// Guards the guard: if the oracle and the fast path were accidentally the
/// same code, the fuzzer would prove nothing. A deliberately wrong answer must
/// be caught.
#[test]
fn the_fuzzer_can_fail() {
    let mut ops = 0;
    assert!(
        reference::divrem_is_correct(7, 2, 3, 1).is_err(),
        "7/2 is 4 with ties away from zero, not 3"
    );
    assert!(reference::divrem_is_correct(7, 2, 4, -1).is_ok());
    assert!(check_against_reference(12_345, 67, &mut ops).is_ok());
}

/// The long run. `do.py fuzz` sets the round count; ROADMAP.md wants roughly
/// 10^9 operations clean before the ISA is stamped 1.0.
#[test]
#[ignore = "long-running; use `do.py fuzz`"]
fn differential_soak() {
    let rounds = std::env::var("T27_FUZZ_ROUNDS")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(1_000_000);
    let seed = std::env::var("T27_FUZZ_SEED")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(0x2545_F491_4F6C_DD1D);
    println!("soaking {rounds} rounds from seed {seed}");
    let ops = fuzz(rounds, seed);
    println!("{ops} operations checked against the reference, all agreeing");
}

// ─── algebraic identities ─────────────────────────────────────────────────
//
// Where the fast path and the reference share an approach — the tritwise
// operations are defined trit by trit, so both implementations look alike —
// agreement proves less. These check the laws instead.

#[test]
fn tritwise_operations_obey_their_laws() {
    let mut rng = Rng::new(99);
    for _ in 0..2_000 {
        let (a, b) = (rng.next_word(), rng.next_word());

        assert_eq!(alu::trit_min(a, b), alu::trit_min(b, a), "TMIN commutes");
        assert_eq!(alu::trit_max(a, b), alu::trit_max(b, a), "TMAX commutes");
        assert_eq!(alu::trit_min(a, a), a, "TMIN is idempotent");
        assert_eq!(alu::trit_max(a, a), a, "TMAX is idempotent");
        assert_eq!(alu::trit_consensus(a, a), a, "everything agrees with itself");
        assert_eq!(
            alu::trit_consensus(a, alu::neg(a)),
            0,
            "nothing agrees with its own negation"
        );

        // De Morgan, with NEG as Kleene negation.
        assert_eq!(
            alu::neg(alu::trit_min(a, b)),
            alu::trit_max(alu::neg(a), alu::neg(b)),
            "De Morgan"
        );

        assert_eq!(alu::trit_max(a, WORD_MIN), a, "all-minus is the identity for TMAX");
        assert_eq!(alu::trit_min(a, WORD_MAX), a, "all-plus is the identity for TMIN");
        assert_eq!(alu::trit_mul(a, WORD_MAX), a, "all-plus is the identity for TMUL");
        assert_eq!(alu::trit_mul(a, WORD_MIN), alu::neg(a), "all-minus negates");
    }
}

#[test]
fn rotation_is_reversible_and_periodic() {
    let mut rng = Rng::new(1234);
    for _ in 0..2_000 {
        let a = rng.next_word();
        for by in [1i64, 5, 13, 26] {
            assert_eq!(alu::rotate(alu::rotate(a, by), -by), a, "rotate {by} then back");
        }
        assert_eq!(alu::rotate(a, WORD_TRITS as i64), a, "a full turn is identity");
        assert_eq!(alu::rotate(a, 0), a);
    }
}

#[test]
fn shifting_left_multiplies_by_a_power_of_three() {
    let mut rng = Rng::new(4321);
    for _ in 0..2_000 {
        let a = rng.next_word();
        for n in 0..WORD_TRITS as i64 {
            assert_eq!(alu::shift(a, n), alu::mul(a, POW3[n as usize]).0, "shift {a} by {n}");
            // And shifting right is division, with no tie possible because
            // every power of three is odd.
            assert_eq!(alu::shift(a, -n), alu::div_rem(a, POW3[n as usize]).unwrap().0);
        }
    }
}

// ─── devices and interrupts ───────────────────────────────────────────────

use t27_core::isa::dev;

#[test]
fn a_disk_read_lands_in_ram() {
    let sector_trytes = isa::format::SECTOR_TRYTES as usize;
    let mut image = vec![0i16; sector_trytes * 2];
    image[sector_trytes] = 42; // first tryte of sector 1
    image[sector_trytes + 1] = -7;

    let mut m = Machine::standard(
        8192,
        Box::new(NullConsole),
        Block::new(image, isa::format::SECTOR_TRYTES),
    );
    m.load(
        &asm(&[
            ("LDI", Operands { rd: reg(1), imm: 1, ..Default::default() }),
            ("STW", Operands { rs2: reg(1), rs1: reg(0), imm: dev::BLOCK_SECTOR, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 4000, ..Default::default() }),
            ("STW", Operands { rs2: reg(2), rs1: reg(0), imm: dev::BLOCK_ADDRESS, ..Default::default() }),
            ("LDI", Operands { rd: reg(3), imm: 1, ..Default::default() }), // +1 reads
            ("STW", Operands { rs2: reg(3), rs1: reg(0), imm: dev::BLOCK_COMMAND, ..Default::default() }),
            ("HALT", Operands::default()),
        ]),
        0,
    )
    .unwrap();
    m.run(1000).expect("no fault");

    assert_eq!(m.read_tryte(4000).unwrap(), 42);
    assert_eq!(m.read_tryte(4001).unwrap(), -7);
}

#[test]
fn a_disk_write_takes_ram_back_out() {
    let sector_trytes = isa::format::SECTOR_TRYTES;
    let mut m = Machine::standard(
        8192,
        Box::new(NullConsole),
        Block::new(vec![0i16; sector_trytes as usize * 2], sector_trytes),
    );
    m.write_tryte(4000, 123).unwrap();
    m.load(
        &asm(&[
            ("LDI", Operands { rd: reg(1), imm: 1, ..Default::default() }),
            ("STW", Operands { rs2: reg(1), rs1: reg(0), imm: dev::BLOCK_SECTOR, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 4000, ..Default::default() }),
            ("STW", Operands { rs2: reg(2), rs1: reg(0), imm: dev::BLOCK_ADDRESS, ..Default::default() }),
            ("LDI", Operands { rd: reg(3), imm: -1, ..Default::default() }), // -1 writes
            ("STW", Operands { rs2: reg(3), rs1: reg(0), imm: dev::BLOCK_COMMAND, ..Default::default() }),
            // read it back into a different place
            ("LDI", Operands { rd: reg(4), imm: 5000, ..Default::default() }),
            ("STW", Operands { rs2: reg(4), rs1: reg(0), imm: dev::BLOCK_ADDRESS, ..Default::default() }),
            ("LDI", Operands { rd: reg(5), imm: 1, ..Default::default() }),
            ("STW", Operands { rs2: reg(5), rs1: reg(0), imm: dev::BLOCK_COMMAND, ..Default::default() }),
            ("HALT", Operands::default()),
        ]),
        0,
    )
    .unwrap();
    m.run(1000).expect("no fault");
    assert_eq!(m.read_tryte(5000).unwrap(), 123, "the sector round-tripped");
}

#[test]
fn the_pending_register_has_one_trit_per_slot() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    // Enable the timer and let its period elapse.
    m.write_word(dev::TIMER_PERIOD, 500).unwrap();
    m.write_word(dev::TIMER_IRQ_ENABLE, 1).unwrap();
    m.load(&asm(&[("NOP", Operands::default()); 20]), 0).unwrap();
    for _ in 0..20 {
        m.step().unwrap();
    }
    // Asked for, not left lying about: IP is worked out when it is read, which
    // is what keeps the step loop from polling nine devices per instruction.
    let ip = m.pending_word_for_test();
    let trits = t27_core::to_trits(ip, WORD_TRITS);
    assert_eq!(trits[1], 1, "slot 1 is the timer, so trit 1 is the one raised");
    assert!(
        trits.iter().enumerate().all(|(i, &t)| i == 1 || t == 0),
        "nothing else should be asserting: {ip}"
    );
}

#[test]
fn an_interrupt_clears_ie_and_tret_puts_it_back() {
    let handler = 30 * isa::TRYTES_PER_WORD;
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    let mut program = vec![
        ("LDI", Operands { rd: reg(1), imm: handler, ..Default::default() }),
        ("WRSYS", Operands { rs2: reg(1), imm: isa::sysreg::TVEC, ..Default::default() }),
        ("LDI", Operands { rd: reg(2), imm: 500, ..Default::default() }),
        ("STW", Operands { rs2: reg(2), rs1: reg(0), imm: dev::TIMER_PERIOD, ..Default::default() }),
        ("LDI", Operands { rd: reg(3), imm: 1, ..Default::default() }),
        ("STW", Operands { rs2: reg(3), rs1: reg(0), imm: dev::TIMER_IRQ_ENABLE, ..Default::default() }),
        ("WRSYS", Operands { rs2: reg(3), imm: isa::sysreg::IE, ..Default::default() }),
    ];
    while program.len() < 30 {
        program.push(("NOP", Operands::default()));
    }
    // handler at word 30: record that IE is clear, ack, and return
    program.push(("RDSYS", Operands { rd: reg(4), imm: isa::sysreg::IE, ..Default::default() }));
    program.push(("RDSYS", Operands { rd: reg(5), imm: isa::sysreg::CAUSE, ..Default::default() }));
    program.push(("RDSYS", Operands { rd: reg(6), imm: isa::sysreg::TVAL, ..Default::default() }));
    program.push(("STW", Operands { rs2: reg(0), rs1: reg(0), imm: dev::TIMER_IRQ_ACK, ..Default::default() }));
    program.push(("HALT", Operands::default()));

    m.load(&asm(&program), 0).unwrap();
    m.run(200).expect("no fault");

    assert_eq!(m.regs[5], cause::INTERRUPT, "cause is INTERRUPT");
    assert_eq!(m.regs[6], 1, "TVAL is the timer's slot");
    assert_eq!(m.regs[4], 0, "IE is cleared on entry, so a handler is not re-entered");
    assert_eq!(m.sys[isa::sysreg::PIE as usize], 1, "PIE remembers what to restore");
}

#[test]
fn the_host_bridge_can_stop_the_machine() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.load(
        &asm(&[
            ("LDI", Operands { rd: reg(1), imm: 7, ..Default::default() }),
            ("STW", Operands { rs2: reg(1), rs1: reg(0), imm: dev::HOST_EXIT, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 99, ..Default::default() }),
        ]),
        0,
    )
    .unwrap();
    m.run(100).expect("no fault");
    assert_eq!(m.exit_status, Some(7));
    assert_eq!(m.regs[2], 0, "nothing ran after the exit");
}

#[test]
fn the_console_can_be_read_back() {
    let console = BufferConsole::new();
    console.feed("hi");
    let mut m = Machine::standard(4096, Box::new(console.clone()), Block::empty());
    m.load(
        &asm(&[
            ("LDW", Operands { rd: reg(1), rs1: reg(0), imm: dev::SERIAL_RX_READY, ..Default::default() }),
            ("LDW", Operands { rd: reg(2), rs1: reg(0), imm: dev::SERIAL_DATA, ..Default::default() }),
            ("STW", Operands { rs2: reg(2), rs1: reg(0), imm: dev::SERIAL_DATA, ..Default::default() }),
            ("HALT", Operands::default()),
        ]),
        0,
    )
    .unwrap();
    m.run(100).expect("no fault");
    assert_eq!(m.regs[1], 1, "RX_READY said a character was waiting");
    assert_eq!(m.regs[2], 'h' as i64);
    assert_eq!(console.text(), "h", "and it echoed back out");
}

#[test]
fn an_empty_slot_faults() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    // There are twenty-seven slots and nothing like that many devices. This one
    // is far above the last of them, and the point of the test is that reading
    // an address no device answers to faults rather than reading as zero.
    let address = -(dev::TRYTES_PER_SLOT * 20 + 1);
    assert!(matches!(m.read_word(address), Err(t) if t.cause == cause::DEVICE_FAULT));
}

// ─── reverse execution ────────────────────────────────────────────────────

#[test]
fn running_and_recording_agree_at_every_step_and_fault() {
    let program = [
        ("LDI", Operands { rd: reg(1), imm: 5, ..Default::default() }),
        ("STW", Operands { rs1: reg(0), rs2: reg(1), imm: 300, ..Default::default() }),
        ("ADDI", Operands { rd: reg(1), rs1: reg(1), imm: -1, ..Default::default() }),
        ("BR3", Operands { rs1: reg(1), off_pos: -3, ..Default::default() }),
        ("DIV", Operands { rd: reg(2), rs1: reg(1), rs2: reg(0), ..Default::default() }),
    ];
    let (mut fast, _) = machine(&program);
    let (mut recorded, _) = machine(&program);
    recorded.record_history(32);
    for limit in 1..=17 {
        let outcome = fast.run(limit);
        let step = recorded.step();
        if limit < 17 {
            assert_eq!(outcome, Err(Fault::StepLimit { steps: limit }));
            assert_eq!(step, Ok(()));
        } else {
            assert!(matches!(outcome, Err(Fault::Unhandled { cause: cause::DIVIDE_BY_ZERO, .. })));
            assert_eq!(outcome, step);
        }
        assert_eq!(fast.steps, recorded.steps);
        assert_eq!(fast.pc, recorded.pc);
        assert_eq!(fast.regs, recorded.regs);
        assert_eq!(fast.sys, recorded.sys);
        assert_eq!(fast.ram, recorded.ram);
        assert_eq!(fast.executed, recorded.executed);
    }
    assert_eq!(recorded.history().unwrap().len(), 17);
    recorded.step_back().expect("the fault was recorded too");
    assert_eq!(recorded.steps, 16);
    assert_eq!(recorded.step(), fast.run(18));
}

#[test]
fn stepping_back_restores_registers_and_memory() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.record_history(1000);
    m.load(
        &asm(&[
            ("LDI", Operands { rd: reg(1), imm: 111, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 2000, ..Default::default() }),
            ("STW", Operands { rs2: reg(1), rs1: reg(2), imm: 0, ..Default::default() }),
            ("LDI", Operands { rd: reg(1), imm: 222, ..Default::default() }),
            ("STW", Operands { rs2: reg(1), rs1: reg(2), imm: 0, ..Default::default() }),
            ("HALT", Operands::default()),
        ]),
        0,
    )
    .unwrap();
    m.run(100).expect("no fault");

    assert_eq!(m.regs[1], 222);
    assert_eq!(m.read_word(2000).unwrap(), 222);
    assert!(m.halted);

    m.step_back().expect("undo the halt");
    assert!(!m.halted, "halting is undone too");

    m.step_back().expect("undo the second store");
    assert_eq!(m.read_word(2000).unwrap(), 111, "memory went back");

    m.step_back().expect("undo the second LDI");
    assert_eq!(m.regs[1], 111, "and so did the register");
}

#[test]
fn stepping_back_and_forward_returns_to_the_same_state() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.record_history(1000);
    m.load(
        &asm(&[
            ("LDI", Operands { rd: reg(1), imm: 7, ..Default::default() }),
            ("LDI", Operands { rd: reg(2), imm: 6, ..Default::default() }),
            ("MUL", Operands { rd: reg(3), rs1: reg(1), rs2: reg(2), ..Default::default() }),
            ("DIV", Operands { rd: reg(4), rs1: reg(3), rs2: reg(2), ..Default::default() }),
            ("HALT", Operands::default()),
        ]),
        0,
    )
    .unwrap();
    m.run(100).expect("no fault");

    let (regs, pc, steps) = (m.regs, m.pc, m.steps);
    for _ in 0..3 {
        m.step_back().expect("history is deep enough");
    }
    assert_ne!(m.regs, regs, "we actually moved");
    for _ in 0..3 {
        m.step().expect("no fault");
    }
    assert_eq!(m.regs, regs, "registers came back");
    assert_eq!(m.pc, pc, "and so did the program counter");
    assert_eq!(m.steps, steps);
}

#[test]
fn history_is_bounded() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.record_history(5);
    m.load(&asm(&[("NOP", Operands::default()); 40]), 0).unwrap();
    for _ in 0..40 {
        m.step().unwrap();
    }
    assert_eq!(m.history().unwrap().len(), 5, "only the last five are kept");
    for _ in 0..5 {
        assert!(m.step_back().is_some());
    }
    assert!(m.step_back().is_none(), "and no further");
}

#[test]
fn without_recording_there_is_nothing_to_undo() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.load(&asm(&[("NOP", Operands::default())]), 0).unwrap();
    m.step().unwrap();
    assert!(m.step_back().is_none());
}

// ─── privilege and paging ─────────────────────────────────────────────────

use t27_core::isa::mmu;

/// A machine with one virtual page mapped, and the tables to reach it.
///
/// Three levels, so three tables. Physical page 20 is mapped at virtual page
/// 1, which covers addresses 19683 ± 9841 — pages are centred, so the
/// virtual span does not start where you might expect.
fn paged(read: bool, write: bool, execute: bool, user: bool) -> Machine {
    // A table is reached through a page number, so it has to sit at an exact
    // multiple of the page size — the address is reconstructed as ppn * 19683.
    const ROOT_PAGE: i64 = 14;
    const MID_PAGE: i64 = 15;
    const LEAF_PAGE: i64 = 16;
    const PHYSICAL_PAGE: i64 = 20;
    const VIRTUAL_PAGE: i64 = 1;
    let (root, mid, leaf) = (
        ROOT_PAGE * mmu::PAGE_TRYTES,
        MID_PAGE * mmu::PAGE_TRYTES,
        LEAF_PAGE * mmu::PAGE_TRYTES,
    );

    let mut m = Machine::standard(531_441, Box::new(NullConsole), Block::empty());
    let put = |m: &mut Machine, table: i64, level: u32, entry: i64| {
        let slot = paging::entry_address(table, paging::index(VIRTUAL_PAGE, level));
        m.write_word(slot, entry).unwrap();
    };
    put(&mut m, root, 2, Entry::table(MID_PAGE));
    put(&mut m, mid, 1, Entry::table(LEAF_PAGE));
    put(&mut m, leaf, 0, Entry::leaf(PHYSICAL_PAGE, read, write, execute, user));
    m.sys[isa::sysreg::PTROOT as usize] = root;
    m
}

fn as_user(m: &mut Machine) {
    m.sys[isa::sysreg::MODE as usize] = mmu::USER;
}

#[test]
fn fetch_cache_checks_centered_page_edges_and_address_spaces() {
    let mut m = paged(false, false, true, true);
    let page = mmu::PAGE_TRYTES;
    let half = (page - 1) / 2;
    let physical = 20 * page;
    m.write_word(physical - half, 101).unwrap();
    m.write_word(physical + half - 2, -202).unwrap();
    m.write_word(page, 303).unwrap();
    as_user(&mut m);
    m.fetch_word(page).unwrap();
    assert_eq!(m.fetch_word(page - half).unwrap(), 101);
    assert_eq!(m.fetch_word(page + half - 2).unwrap(), -202);
    for addr in [page - half - 1, page + half - 1, page + half, page + half + 1] {
        assert_eq!(m.fetch_word(addr).unwrap_err().cause, cause::PAGE_FAULT);
    }
    m.sys[sysreg::PTROOT as usize] = 0;
    assert_eq!(m.fetch_word(page).unwrap(), 303);
}

#[test]
fn fetch_cache_respects_zero_and_rewritten_code() {
    let mut m = bare(20_000);
    m.write_word(0, 7).unwrap();
    assert_eq!(m.fetch_word(0).unwrap(), 7);
    assert!(m.code_page.is_some());
    assert_eq!(m.fetch_word(-1).unwrap_err().cause, cause::PAGE_FAULT);
    m.write_word(0, -9).unwrap();
    assert_eq!(m.fetch_word(0).unwrap(), -9);
}

#[test]
fn a_mapped_page_translates_and_an_unmapped_one_faults() {
    let mut m = paged(true, true, false, true);
    m.write_word(20 * mmu::PAGE_TRYTES, 4242).unwrap(); // physically
    as_user(&mut m);

    assert_eq!(m.read_word(mmu::PAGE_TRYTES).unwrap(), 4242, "virtual page 1 reaches it");
    // Virtual page 2 was never mapped.
    let fault = m.read_word(2 * mmu::PAGE_TRYTES).unwrap_err();
    assert_eq!(fault.cause, cause::PAGE_FAULT);
}

#[test]
fn permissions_are_enforced_separately() {
    let mut m = paged(true, false, false, true); // readable, not writable
    as_user(&mut m);
    assert!(m.read_word(mmu::PAGE_TRYTES).is_ok());
    let fault = m.write_word(mmu::PAGE_TRYTES, 1).unwrap_err();
    assert_eq!(fault.cause, cause::PAGE_FAULT, "a read-only page refuses a write");
}

#[test]
fn a_kernel_page_is_invisible_to_user_mode() {
    let mut m = paged(true, true, true, false); // mapped, but not user
    as_user(&mut m);
    let fault = m.read_word(mmu::PAGE_TRYTES).unwrap_err();
    assert_eq!(fault.cause, cause::PAGE_FAULT);
}

#[test]
fn the_kernel_addresses_memory_directly() {
    let mut m = paged(true, true, true, true);
    m.write_word(20 * mmu::PAGE_TRYTES, 7).unwrap();
    // Still in kernel mode: the same address is physical, not virtual.
    assert_eq!(m.read_word(20 * mmu::PAGE_TRYTES).unwrap(), 7);
    assert_eq!(
        m.read_word(mmu::PAGE_TRYTES).unwrap(),
        0,
        "virtual page 1 is not translated for the kernel"
    );
}

#[test]
fn user_mode_cannot_read_or_write_system_registers() {
    for mnemonic in ["RDSYS", "WRSYS"] {
        let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
        m.load(
            &asm(&[(mnemonic, Operands { rd: reg(1), rs2: reg(1), imm: isa::sysreg::TVEC, ..Default::default() })]),
            0,
        )
        .unwrap();
        as_user(&mut m);
        let fault = m.run(10).expect_err("user mode must not touch system registers");
        assert!(
            matches!(fault, Fault::Unhandled { cause, .. } if cause == cause::PRIVILEGE_FAULT),
            "{mnemonic}: {fault:?}"
        );
    }
}

#[test]
fn user_mode_cannot_stop_the_machine() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.load(&asm(&[("HALT", Operands::default())]), 0).unwrap();
    as_user(&mut m);
    let fault = m.run(10).expect_err("halting is the kernel's decision");
    assert!(matches!(fault, Fault::Unhandled { cause, .. } if cause == cause::PRIVILEGE_FAULT));
}

#[test]
fn user_mode_cannot_reach_a_device() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    as_user(&mut m);
    // Not a page fault: there is no page. The console is simply not theirs.
    let fault = m.write_word(isa::dev::SERIAL_DATA, 65).unwrap_err();
    assert_eq!(fault.cause, cause::PRIVILEGE_FAULT);
}

#[test]
fn a_trap_enters_the_kernel_and_tret_goes_back() {
    let handler = 20 * isa::TRYTES_PER_WORD;
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    let mut program = vec![
        ("TRAP", Operands { imm: 9, ..Default::default() }),
        ("LDI", Operands { rd: reg(1), imm: 5, ..Default::default() }), // resumed here, in user mode
        ("TRAP", Operands { imm: 0, ..Default::default() }),            // ask to be stopped
    ];
    while program.len() < 20 {
        program.push(("NOP", Operands::default()));
    }
    // handler: record the mode we arrived in, then either return or halt
    program.push(("RDSYS", Operands { rd: reg(2), imm: isa::sysreg::MODE, ..Default::default() }));
    program.push(("RDSYS", Operands { rd: reg(3), imm: isa::sysreg::TVAL, ..Default::default() }));
    program.push(("BR3", Operands { rs1: reg(3), off_neg: 1, off_zero: 1, off_pos: 0, ..Default::default() }));
    program.push(("TRET", Operands::default()));
    program.push(("HALT", Operands::default()));

    m.load(&asm(&program), 0).unwrap();
    m.sys[isa::sysreg::TVEC as usize] = handler;
    as_user(&mut m);
    m.run(200).expect("the handler should cope");

    assert_eq!(m.regs[2], mmu::KERNEL, "a trap always arrives in kernel mode");
    assert_eq!(m.regs[1], 5, "and TRET went back to user code");
}

// ─── screen and input ─────────────────────────────────────────────────────

use t27_core::isa::pixel;

fn screen_machine() -> Machine {
    Machine::standard(3_000_000, Box::new(NullConsole), Block::empty())
}

#[test]
fn a_pixel_survives_the_round_trip_to_rgb() {
    for (r, g, b) in [(0u8, 0u8, 0u8), (255, 255, 255), (255, 0, 0), (18, 200, 99)] {
        let (r2, g2, b2) = screen::to_rgb(screen::from_rgb(r, g, b));
        // 729 levels per channel against 256, so the round trip is exact.
        assert_eq!((r, g, b), (r2, g2, b2), "{r} {g} {b}");
    }
}

#[test]
fn black_is_the_most_negative_value_not_zero() {
    let black = screen::from_rgb(0, 0, 0);
    for lo in [pixel::RED_LO, pixel::GREEN_LO, pixel::BLUE_LO] {
        assert_eq!(t27_core::field(black, lo, pixel::TRITS_PER_CHANNEL), pixel::BLACK);
    }
    assert_eq!(screen::to_rgb(0), (128, 128, 128), "zero is mid grey");
}

#[test]
fn a_pixel_packs_into_two_trytes() {
    for value in [0i64, 1, -1, screen::from_rgb(255, 0, 128), screen::from_rgb(3, 4, 5)] {
        let [low, high] = screen::pixel_trytes(value);
        assert_eq!(screen::pixel_value(low, high), value, "{value}");
    }
}

#[test]
fn display_counts_repeated_writes_only_inside_the_captured_range() {
    let mut m = screen_machine();
    let capture = |m: &mut Machine, base| m.capture_display(base, 10, |_, _| {}).unwrap();
    assert_eq!(capture(&mut m, 100_000), 0);
    m.load(&[1; 14], 99_998).unwrap();
    m.load(&[1; 4], 100_008).unwrap();
    assert_eq!(capture(&mut m, 100_000), 12);
    assert_eq!(capture(&mut m, 100_000), 0);
    m.write_tryte(100_000, 1).unwrap();
    assert_eq!(capture(&mut m, 100_001), 0);
}

#[test]
fn display_tracks_partial_writes_and_invalidates_on_relocation_and_restore() {
    let mut m = screen_machine();
    let base = 100_000;
    let size = DISPLAY_CHUNK * 3 + 2;
    let mut view = vec![0; size];
    let mut capture = |m: &mut Machine, addr| {
        let mut read = 0;
        m.capture_display(addr, size, |offset, data| {
            view[offset..offset + data.len()].copy_from_slice(data);
            read += data.len();
        }).unwrap();
        assert_eq!(view, m.physical_window(addr, size).unwrap());
        read
    };
    assert_eq!(capture(&mut m, base), size);
    assert_eq!(capture(&mut m, base), 0);
    m.write_tryte(base - 1, 12).unwrap();
    m.write_tryte(base + size as i64, 13).unwrap();
    assert_eq!(capture(&mut m, base), 0);
    m.write_word(base + DISPLAY_CHUNK as i64 - 1, 100_000).unwrap();
    assert_eq!(capture(&mut m, base), 2 * DISPLAY_CHUNK);
    m.load(&[4, 5, 6], base as usize + size - 2).unwrap();
    assert_eq!(capture(&mut m, base), 2);
    m.write_word(isa::dev::BLIT_DST, base - 2).unwrap();
    m.write_word(isa::dev::BLIT_WIDTH, 3).unwrap();
    m.write_word(isa::dev::BLIT_HEIGHT, 1).unwrap();
    m.write_word(isa::dev::BLIT_VALUE, 9900).unwrap();
    m.write_word(isa::dev::BLIT_OP, -1).unwrap();
    assert_eq!(capture(&mut m, base), DISPLAY_CHUNK);
    assert_eq!(capture(&mut m, base + 2), size);
    m.replace_ram(vec![0; m.ram_trytes()]);
    assert_eq!(capture(&mut m, base + 2), size);
}

#[test]
fn random_rectangles_match_scalar_ram_and_incremental_capture() {
    let mut fast = screen_machine();
    let mut scalar = screen_machine();
    scalar.record_history(1);
    let mut rng = Rng::new(1987);
    let mut frame = vec![0; 4096];
    let base = 8000;
    for pixel in &mut frame {
        *pixel = wrap_tryte(rng.next_word()) as i16;
    }
    for m in [&mut fast, &mut scalar] {
        m.load(&frame, base).unwrap();
    }
    fast.capture_display(base as i64, frame.len(), |_, _| {}).unwrap();
    for trial in 0..500 {
        let settings = [
            (isa::dev::BLIT_SRC, 9900 + rng.next_word() % 512),
            (isa::dev::BLIT_DST, 9900 + rng.next_word() % 512),
            (isa::dev::BLIT_WIDTH, 1 + rng.next_word().rem_euclid(100)),
            (isa::dev::BLIT_HEIGHT, 1 + rng.next_word().rem_euclid(8)),
            (isa::dev::BLIT_SRC_STRIDE, rng.next_word() % 160),
            (isa::dev::BLIT_DST_STRIDE, rng.next_word() % 160),
            (isa::dev::BLIT_VALUE, rng.next_word()),
            (isa::dev::BLIT_KEYED, i64::from(trial % 7 == 0)),
            (isa::dev::BLIT_KEY, 0),
            (isa::dev::BLIT_OP, if trial % 4 == 0 { -1 } else { 1 }),
        ];
        for m in [&mut fast, &mut scalar] {
            for (addr, value) in settings {
                m.write_word(addr, value).unwrap();
            }
        }
        fast.capture_display(base as i64, frame.len(), |offset, data| {
            frame[offset..offset + data.len()].copy_from_slice(data);
        }).unwrap();
        let expected = &scalar.ram[base..base + frame.len()];
        assert_eq!(&fast.ram[base..base + frame.len()], expected, "trial {trial}");
        assert_eq!(frame, expected, "capture {trial}");
    }
}

#[test]
fn ram_blits_match_pixel_order_across_overlaps_and_faults() {
    let mut fast = screen_machine();
    let mut scalar = screen_machine();
    let end = fast.ram.len() as i64;
    for i in 0..512 {
        fast.ram[9700 + i] = i as i16 - 256;
    }
    scalar.ram.copy_from_slice(&fast.ram);
    // Force the reference path without changing the requested operation.
    scalar.record_history(2);
    for (src, dst, pitch, op) in [
        (9700, 9811, 64, 1), (9821, 9780, 55, 1), (9821, 9823, 9, 1),
        (9700, 9840, -12, -1), (9700, end - 17, 64, -1), (end - 13, 9850, 64, 1),
    ] {
        let run = |m: &mut Machine| {
            for (addr, value) in [
                (isa::dev::BLIT_SRC, src), (isa::dev::BLIT_DST, dst),
                (isa::dev::BLIT_WIDTH, 31), (isa::dev::BLIT_HEIGHT, 4),
                (isa::dev::BLIT_SRC_STRIDE, 61), (isa::dev::BLIT_DST_STRIDE, pitch),
                (isa::dev::BLIT_VALUE, -21733),
            ] {
                m.write_word(addr, value).unwrap();
            }
            m.write_word(isa::dev::BLIT_OP, op).map_err(|t| (t.cause, t.tval))
        };
        assert_eq!(run(&mut fast), run(&mut scalar));
        assert_eq!(fast.ram[9700..10212], scalar.ram[9700..10212]);
        assert_eq!(fast.ram[fast.ram.len()-17..], scalar.ram[scalar.ram.len()-17..]);
    }
}

#[test]
fn blitter_converts_word_pixels_at_fractional_scales() {
    let mut m = screen_machine();
    let src = 100_000;
    let dst = 102_000;
    for col in 0..7 {
        m.write_word(src + col * 3, 1_000_000_000 + col).unwrap();
    }
    m.write_word(isa::dev::BLIT_SRC, src).unwrap();
    m.write_word(isa::dev::BLIT_DST, dst).unwrap();
    m.write_word(isa::dev::BLIT_HEIGHT, 2).unwrap();
    m.write_word(isa::dev::BLIT_SRC_STRIDE, 0).unwrap();
    m.write_word(isa::dev::BLIT_DST_STRIDE, 32).unwrap();
    m.write_word(isa::dev::BLIT_VALUE, 7).unwrap();
    m.write_word(isa::dev::BLIT_KEYED, 1).unwrap();
    let key = m.read_pixel(src).unwrap();
    m.write_word(isa::dev::BLIT_KEY, key).unwrap();
    for width in [1, 4, 7, 11] {
        m.write_word(isa::dev::BLIT_WIDTH, width).unwrap();
        m.write_word(isa::dev::BLIT_OP, 2).unwrap();
        for row in 0..2 {
            for x in 0..width {
                let expected = m.read_pixel(src + x * 7 / width * 3).unwrap();
                assert_eq!(m.read_pixel(dst + row * 32 + x * 2).unwrap(), expected);
            }
            assert_eq!(m.read_pixel(dst + row * 32 + width * 2).unwrap(), 0);
        }
    }
}

#[test]
fn the_blitter_fills_a_rectangle() {
    let mut m = screen_machine();
    let base = 100_000i64;
    let stride = 10 * pixel::TRYTES_PER_PIXEL;
    let colour = screen::from_rgb(200, 100, 50);

    m.write_word(isa::dev::BLIT_DST, base).unwrap();
    m.write_word(isa::dev::BLIT_WIDTH, 4).unwrap();
    m.write_word(isa::dev::BLIT_HEIGHT, 3).unwrap();
    m.write_word(isa::dev::BLIT_DST_STRIDE, stride).unwrap();
    m.write_word(isa::dev::BLIT_VALUE, colour).unwrap();
    m.write_word(isa::dev::BLIT_OP, -1).unwrap(); // -1 fills

    for row in 0..3 {
        for column in 0..4 {
            let at = base + row * stride + column * pixel::TRYTES_PER_PIXEL;
            let low = m.read_tryte(at).unwrap() as i16;
            let high = m.read_tryte(at + 1).unwrap() as i16;
            assert_eq!(screen::pixel_value(low, high), colour, "row {row} column {column}");
        }
    }
    // One past the filled width is untouched.
    let past = base + 4 * pixel::TRYTES_PER_PIXEL;
    assert_eq!(m.read_tryte(past).unwrap(), 0);
}

#[test]
fn the_blitter_copies_and_can_skip_a_colour() {
    let mut m = screen_machine();
    let (source, destination) = (200_000i64, 300_000i64);
    let stride = 2 * pixel::TRYTES_PER_PIXEL;
    let key = screen::from_rgb(255, 0, 255);
    let ink = screen::from_rgb(10, 20, 30);

    // Source row: ink, key.
    for (i, value) in [ink, key].into_iter().enumerate() {
        let [low, high] = screen::pixel_trytes(value);
        let at = source + i as i64 * pixel::TRYTES_PER_PIXEL;
        m.write_tryte(at, low as i64).unwrap();
        m.write_tryte(at + 1, high as i64).unwrap();
    }
    // Destination pre-filled with something recognisable.
    let background = screen::from_rgb(1, 2, 3);
    for i in 0..2 {
        let [low, high] = screen::pixel_trytes(background);
        let at = destination + i * pixel::TRYTES_PER_PIXEL;
        m.write_tryte(at, low as i64).unwrap();
        m.write_tryte(at + 1, high as i64).unwrap();
    }

    for (register, value) in [
        (isa::dev::BLIT_SRC, source),
        (isa::dev::BLIT_DST, destination),
        (isa::dev::BLIT_WIDTH, 2),
        (isa::dev::BLIT_HEIGHT, 1),
        (isa::dev::BLIT_SRC_STRIDE, stride),
        (isa::dev::BLIT_DST_STRIDE, stride),
        (isa::dev::BLIT_KEY, key),
        (isa::dev::BLIT_KEYED, 1),
        (isa::dev::BLIT_OP, 1), // +1 copies
    ] {
        m.write_word(register, value).unwrap();
    }

    let read = |m: &mut Machine, i: i64| {
        let at = destination + i * pixel::TRYTES_PER_PIXEL;
        let low = m.read_tryte(at).unwrap() as i16;
        let high = m.read_tryte(at + 1).unwrap() as i16;
        screen::pixel_value(low, high)
    };
    assert_eq!(read(&mut m, 0), ink, "the ink pixel was copied");
    assert_eq!(read(&mut m, 1), background, "the key pixel was skipped");
}

#[test]
fn display_yield_preserves_budget_and_guest_state() {
    let flush = ("STW", Operands {
        rs2: reg(0), rs1: reg(0), imm: isa::dev::FB_FLUSH, ..Default::default()
    });
    let program = asm(&[
        flush,
        ("LDI", Operands { rd: reg(1), imm: 123, ..Default::default() }),
        flush,
        ("HALT", Operands::default()),
    ]);
    let mut split = screen_machine();
    let mut whole = screen_machine();
    split.load(&program, 0).unwrap();
    whole.load(&program, 0).unwrap();
    split.run_until_display(4).unwrap();
    assert_eq!(split.steps, 1);
    assert!(!split.idle && !split.halted);
    assert!(matches!(split.run_until_display(2), Err(Fault::StepLimit { .. })));
    split.run_until_display(4).unwrap();
    assert_eq!(split.steps, 3);
    split.run_until_display(4).unwrap();
    whole.run(4).unwrap();
    let mut traced = screen_machine();
    traced.load(&program, 0).unwrap();
    let mut observed = Vec::new();
    traced.run_observed::<true>(4, |m| observed.push(m.steps)).unwrap();
    assert_eq!(observed, [1]);
    traced.run_observed::<false>(4, |m| observed.push(m.steps)).unwrap();
    assert_eq!(observed, [1, 2, 3, 4]);
    assert!(traced.halted);
    assert_eq!(traced.pc, whole.pc);
    assert_eq!(traced.regs, whole.regs);
    assert_eq!(traced.now_ns(), whole.now_ns());
    assert!(split.halted && whole.halted);
    assert_eq!(split.steps, whole.steps);
    assert_eq!(split.pc, whole.pc);
    assert_eq!(split.regs, whole.regs);
    assert_eq!(split.now_ns(), whole.now_ns());
}

#[test]
fn the_framebuffer_reports_its_shape_and_notices_a_flush() {
    let mut m = screen_machine();
    assert_eq!(m.read_word(isa::dev::FB_WIDTH).unwrap(), screen::DEFAULT_WIDTH);
    assert_eq!(m.read_word(isa::dev::FB_TRYTES_PER_PIXEL).unwrap(), 2);
    m.write_word(isa::dev::FB_BASE, 50_000).unwrap();
    assert_eq!(m.read_word(isa::dev::FB_BASE).unwrap(), 50_000);
    m.write_word(isa::dev::FB_FLUSH, 0).unwrap();
    // The front end is what clears this; here we only check it was raised.
}

#[test]
fn keys_arrive_as_characters_or_as_negative_codes() {
    let mut m = screen_machine();
    let keyboard = m.device_as::<Keyboard>(7).expect("slot 7 is the keyboard");
    keyboard.push_char('q');
    keyboard.push_key(isa::key::LEFT);

    assert_eq!(m.read_word(isa::dev::KBD_READY).unwrap(), 1);
    assert_eq!(m.read_word(isa::dev::KBD_EVENT).unwrap(), 'q' as i64);
    assert_eq!(
        m.read_word(isa::dev::KBD_EVENT).unwrap(),
        isa::key::LEFT,
        "a key with no character of its own arrives negative"
    );
    assert_eq!(m.read_word(isa::dev::KBD_EVENT).unwrap(), 0, "nothing left");
    assert_eq!(m.read_word(isa::dev::KBD_READY).unwrap(), 0);
}

#[test]
fn the_mouse_reports_movement_once() {
    let mut m = screen_machine();
    m.device_as::<Mouse>(8).expect("slot 8 is the mouse").move_to(40, 90);
    assert_eq!(m.read_word(isa::dev::MOUSE_X).unwrap(), 40);
    assert_eq!(m.read_word(isa::dev::MOUSE_Y).unwrap(), 90);
    assert_eq!(m.read_word(isa::dev::MOUSE_MOVED).unwrap(), 1);
    assert_eq!(m.read_word(isa::dev::MOUSE_MOVED).unwrap(), 0, "reading clears it");
}

#[test]
fn a_blit_too_large_to_undo_invalidates_the_history() {
    // A full-screen fill changes more memory than one undo record may hold.
    // Stepping back across it has to refuse: undoing part of it would leave a
    // state the machine was never in.
    let mut m = screen_machine();
    m.record_history(100);
    let big = crate::history::MAX_TRYTES_PER_STEP as i64;

    let program = asm(&[
        ("LDI", Operands { rd: reg(1), imm: 500_000, ..Default::default() }),
        ("STW", Operands { rs2: reg(1), rs1: reg(0), imm: isa::dev::BLIT_DST, ..Default::default() }),
        ("LDI", Operands { rd: reg(2), imm: big, ..Default::default() }),
        ("STW", Operands { rs2: reg(2), rs1: reg(0), imm: isa::dev::BLIT_WIDTH, ..Default::default() }),
        ("LDI", Operands { rd: reg(3), imm: 1, ..Default::default() }),
        ("STW", Operands { rs2: reg(3), rs1: reg(0), imm: isa::dev::BLIT_HEIGHT, ..Default::default() }),
        ("LDI", Operands { rd: reg(4), imm: -1, ..Default::default() }),
        ("STW", Operands { rs2: reg(4), rs1: reg(0), imm: isa::dev::BLIT_OP, ..Default::default() }),
        ("HALT", Operands::default()),
    ]);
    m.load(&program, 0).unwrap();
    m.run(100).expect("the blit itself succeeds");

    assert!(m.history().unwrap().len() > 0, "ordinary steps were recorded");
    // Walking back reaches the blit and stops there, taking the log with it.
    let mut undone = 0;
    while m.step_back().is_some() {
        undone += 1;
        assert!(undone < 100, "step_back should have refused by now");
    }
    assert_eq!(m.history().unwrap().len(), 0, "the log was abandoned, not half-applied");
}

// ─── snapshots ────────────────────────────────────────────────────────────

#[test]
fn a_snapshot_restores_a_machine_that_continues_identically() {
    // Run halfway, snapshot, run to the end. Then restore into a fresh machine
    // and run to the end again: the two must agree about everything.
    let program = asm(&[
        ("LDI", Operands { rd: reg(1), imm: 1, ..Default::default() }),
        ("LDI", Operands { rd: reg(2), imm: 300, ..Default::default() }),
        // r3 accumulates, and memory changes too, so this is not only registers
        ("ADD", Operands { rd: reg(3), rs1: reg(3), rs2: reg(1), ..Default::default() }),
        ("STW", Operands { rs2: reg(3), rs1: reg(0), imm: 2000, ..Default::default() }),
        ("ADDI", Operands { rd: reg(1), rs1: reg(1), imm: 1, ..Default::default() }),
        ("SUB", Operands { rd: reg(2), rs1: reg(2), rs2: reg(1), ..Default::default() }),
        ("BR3", Operands { rs1: reg(2), off_neg: 0, off_zero: 0, off_pos: -5, ..Default::default() }),
        ("HALT", Operands::default()),
    ]);

    let mut original = Machine::standard(8192, Box::new(NullConsole), Block::empty());
    original.load(&program, 0).unwrap();
    // A step limit is the budget ending, not a failure.
    assert!(matches!(original.run(40), Err(Fault::StepLimit { .. })));

    let bytes = original.snapshot();

    original.run(10_000).expect("to the end");
    let (regs, pc, steps) = (original.regs, original.pc, original.steps);
    let memory = original.read_word(2000).unwrap();

    let mut restored = Machine::standard(8192, Box::new(NullConsole), Block::empty());
    restored.restore(&bytes).expect("the snapshot loads");
    restored.run(10_000).expect("to the end again");

    assert_eq!(restored.regs, regs, "registers agree");
    assert_eq!(restored.pc, pc, "and the program counter");
    assert_eq!(restored.steps, steps, "and the instruction count");
    assert_eq!(restored.read_word(2000).unwrap(), memory, "and memory");
}

#[test]
fn a_snapshot_keeps_the_disk_and_the_timer() {
    let sector_trytes = isa::format::SECTOR_TRYTES;
    let mut image = vec![0i16; sector_trytes as usize * 2];
    image[sector_trytes as usize] = 77;

    let mut m = Machine::standard(8192, Box::new(NullConsole), Block::new(image, sector_trytes));
    m.write_word(isa::dev::TIMER_PERIOD, 12345).unwrap();
    let bytes = m.snapshot();

    let mut restored = Machine::standard(8192, Box::new(NullConsole), Block::empty());
    restored.restore(&bytes).unwrap();

    assert_eq!(restored.read_word(isa::dev::TIMER_PERIOD).unwrap(), 12345);
    assert_eq!(
        restored.read_word(isa::dev::BLOCK_SECTOR_COUNT).unwrap(),
        2,
        "the disk came with it — a machine restored against a different one is a different machine"
    );
}

#[test]
fn a_snapshot_is_small_because_memory_is_mostly_nothing() {
    let mut m = Machine::standard(1_000_000, Box::new(NullConsole), Block::empty());
    m.write_word(500, 42).unwrap();
    let bytes = m.snapshot();
    assert!(
        bytes.len() < 4096,
        "a megatryte of zeros should not make a megabyte of file: {} bytes",
        bytes.len()
    );
}

#[test]
fn a_damaged_snapshot_is_refused_rather_than_half_applied() {
    let mut m = Machine::standard(4096, Box::new(NullConsole), Block::empty());
    m.regs[1] = 99;
    let good = m.snapshot();

    for bad in [
        vec![0u8; 8],                       // wrong magic
        good[..good.len() / 2].to_vec(),    // truncated
    ] {
        let mut victim = Machine::standard(4096, Box::new(NullConsole), Block::empty());
        victim.regs[1] = 7;
        assert!(victim.restore(&bad).is_err());
        assert_eq!(victim.regs[1], 7, "the machine was left exactly as it was");
    }
}

/// The emulator decodes with `decode_fast`, which writes the field positions
/// out instead of reading them from the generated tables -- the one place in
/// this repository where the same fact is written twice, and it is here
/// because decoding happens tens of millions of times a second. This is what
/// keeps the two in step: every instruction, every format, both ways.
#[test]
fn the_fast_decoder_agrees_with_the_tables() {
    for def in t27_core::isa::INSNS {
        // A word for this opcode with something in every operand field, and a
        // few besides, so no field is checked only against zero.
        for fill in [0i64, 1, -1, 4, -4, 3_812_798_742_493, -3_812_798_742_493] {
            let mut word = t27_core::with_field(
                fill,
                t27_core::isa::OPCODE_LO,
                t27_core::isa::OPCODE_WIDTH,
                def.opcode,
            );
            word = t27_core::wrap_word(word);
            let slow = t27_core::decode(word);
            let fast = t27_core::decode_fast(word);
            match (slow, fast) {
                (Some((a, x)), Some((b, y))) => {
                    assert_eq!(a.opcode, b.opcode, "{} on {word}", def.mnemonic);
                    assert_eq!(x, y, "{} operands on {word}", def.mnemonic);
                }
                (None, None) => {}
                (a, b) => panic!("{} on {word}: {a:?} against {b:?}", def.mnemonic),
            }
        }
    }
}

/// Words that name no instruction at all, from both decoders.
#[test]
fn the_fast_decoder_refuses_what_the_tables_refuse() {
    for word in [0i64, 5, -5, 100, -100, 1_000_000, -1_000_000, 3_812_798_742_493] {
        assert_eq!(
            t27_core::decode(word).map(|(d, o)| (d.opcode, o)),
            t27_core::decode_fast(word).map(|(d, o)| (d.opcode, o)),
            "{word}"
        );
    }
}

#[test]
fn queued_keys_keep_their_own_modifiers() {
    let mut m = screen_machine();
    let keyboard = m.device_as::<Keyboard>(7).unwrap();
    keyboard.push_char('a');
    keyboard.set_modifier(crate::screen::CONTROL, true);
    keyboard.push_char('b');
    keyboard.set_modifier(crate::screen::CONTROL, false);
    keyboard.push_char('c');
    for (key, modifiers) in [('a', 0), ('b', 3), ('c', 0)] {
        assert_eq!(m.read_word(isa::dev::KBD_EVENT).unwrap(), key as i64);
        assert_eq!(m.read_word(isa::dev::KBD_MODIFIERS).unwrap(), modifiers);
    }
}

#[test]
fn user_single_step_skips_kernel_work_and_traps_after_one_instruction() {
    let (mut m, _) = machine(&[
        ("NOP", Operands::default()),
        ("LDI", Operands { rd: reg(5), imm: 123, ..Default::default() }),
        ("LDI", Operands { rd: reg(5), imm: 456, ..Default::default() }),
        ("HALT", Operands::default()),
    ]);
    m.sys[sysreg::TVEC as usize] = 9;
    m.sys[sysreg::USER_STEP as usize] = 1;
    m.step().unwrap();
    assert_eq!(m.pc, 3);
    assert_eq!(m.sys[sysreg::USER_STEP as usize], 1);
    m.sys[sysreg::MODE as usize] = isa::mmu::USER;
    m.step().unwrap();
    assert_eq!(m.regs[5], 123);
    assert_eq!(m.pc, 9);
    assert_eq!(m.sys[sysreg::CAUSE as usize], cause::DEBUG_STEP);
    assert_eq!(m.sys[sysreg::EPC as usize], 6);
    assert_eq!(m.sys[sysreg::TVAL as usize], 3);
    assert_eq!(m.sys[sysreg::USER_STEP as usize], 0);
    assert_eq!(m.sys[sysreg::MODE as usize], isa::mmu::KERNEL);
}

#[test]
fn entropy_mode_and_sequence_survive_restore() {
    use crate::devices::{Device, Entropy};
    let mut seeded = Entropy::new(27);
    let _ = seeded.read(0).unwrap();
    let checkpoint = seeded.save();
    let expected = seeded.read(0).unwrap();
    let mut restored = Entropy::system();
    restored.load(&checkpoint);
    assert_eq!(restored.read(0), Some(expected));
    restored.load(&Entropy::system().save());
    assert_eq!(restored.save()[2], 0);
    #[cfg(not(target_arch = "wasm32"))]
    assert!(restored.read(0).is_some());
    #[cfg(target_arch = "wasm32")]
    assert!(restored.read(0).is_none());
}

#[test]
fn keyboard_repeat_is_bounded_and_release_preserves_deliberate_presses() {
    let mut m = screen_machine();
    let keyboard = m.device_as::<Keyboard>(7).unwrap();
    keyboard.push_key(10);
    for _ in 0..1000 { keyboard.push_input(10, 1); }
    keyboard.push_key(10);
    assert_eq!(keyboard.pending(), 3);
    keyboard.cancel_repeats();
    assert_eq!(keyboard.pending(), 3);
    for (key, action) in [(10,0),(10,0),(isa::key::ESCAPE,-1)] {
        assert_eq!(m.read_word(isa::dev::KBD_EVENT).unwrap(), key);
        assert_eq!(m.read_word(isa::dev::KBD_ACTION).unwrap(), action);
    }
    let keyboard = m.device_as::<Keyboard>(7).unwrap();
    keyboard.push_input(10, 1);
    assert_eq!(m.read_word(isa::dev::KBD_EVENT).unwrap(), 10);
    assert_eq!(m.read_word(isa::dev::KBD_ACTION).unwrap(), 1);
}
