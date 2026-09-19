# Ternary Machine — Project Charter


The desktop foundation is recorded in [GUI.md](GUI.md); the panel, icons and
wall-clock refinement is tracked in [DESKTOP_SHELL.md](DESKTOP_SHELL.md).
A balanced-ternary computer, emulated on a modern PC, built up to a graphical
operating system.

**Status:** The machine, graphical OS, applications, networking, and guest
toolchain are implemented. Reliability fixes are recorded in [RELIABILITY.md](RELIABILITY.md).
The guest workstation is implemented; its record is in [WORKSTATION.md](WORKSTATION.md).
The completed maturity work is tracked in [MATURITY.md](MATURITY.md).
The completed dependability milestone is [DEPENDABILITY.md](DEPENDABILITY.md).
The completed sustained-work milestone is [DAILY_USE.md](DAILY_USE.md).
The completed platform milestone is [PLATFORM.md](PLATFORM.md); everyday applications
are deferred for a separate discussion.
**Started:** 2026-08-27
**See also:** `LAYOUT.md` — repository structure and the hw/tools independence
rule. `ROADMAP.md` — the epoch plan and what each one freezes.

---

## 0. Governing principle

We are running on a modern PC with gigabytes of RAM and billions of cycles per
second. The machine we are designing never has to be built out of tubes, cores,
or transistors. **So we do not economise.**

Every historical ternary machine was shaped by scarcity — Setun's 18-trit word
existed because ferrite cores cost money, not because 18 is a good number. We
inherit the *idea* of balanced ternary and discard the scarcity that surrounded
it.

Concretely, this means:

- **Sizes are chosen for elegance and headroom**, not for minimality. When in
  doubt, take the larger power of three.
- **No packing tricks, no variable-length encodings, no space-saving cleverness.**
  If a thing wants a whole word, it gets a whole word.
- **Host cost is not a design input** until something is measurably too slow.
  A 100x interpretive slowdown on a 4 GHz machine is still a fast 1970s
  minicomputer.
- **Debug infrastructure is first-class**, not an afterthought. Full instruction
  tracing, snapshots, and time-travel are cheap for us and were impossible for
  everyone who came before. Use that advantage.
- **The host does the arithmetic.** We are emulating a ternary *architecture*,
  not simulating ternary *logic gates*. There is no reason to model a trit
  adder.

Note the limit of this principle: it governs **sizes and encoding space**, which
are contracts, and it is never a licence to build code early. See `CLAUDE.md`,
*Build late, specify early*.

### Anti-goals

These are explicitly *not* what we are doing:

- **Historical fidelity to Setun.** Interesting, but a museum project.
- **Hardware realizability.** Nothing here needs to be buildable in silicon.
- **Requiring self-hosting for development.** Both host and guest builds exist;
  host tools remain the quickest development path. See §6.
- **Competing with binary on performance.** Pointless; the interest is elsewhere.
- **Gate-level simulation.** See above.

### Contract changes

This is a single-developer project. Backward compatibility with obsolete disks,
executables, packages and snapshots is not a requirement. When a contract changes,
update both toolchains, the guest, devices, fixtures and documentation together;
rebuild affected artifacts and remove superseded code. Do not add migration paths
or fallback modes merely to preserve old development artifacts. Version checks
should reject unsupported inputs clearly. Recovery, upgrades and rollback remain
tested against the current contracts.

---

## 1. What is actually ternary about this

Worth being honest up front, because it prevents wasted effort on decoration.

Most "ternary-native" features people get excited about — three privilege levels
from one trit, radix-3 page tables, Kleene logic as a type — are *cosmetic*. You
can do all of them just as easily in binary. They are pleasant flavour and we
will use them where they fit, but they are not load-bearing.

Exactly two things are genuine consequences of the radix, and the ISA should be
designed around them:

1. **The three-way branch.** A comparison yields −, 0, or + and dispatches to
   three targets directly. This removes the flags register from the architecture
   entirely — no carry, no zero flag, no sign flag, no overflow flag, and no
   condition-code hazard to schedule around.

2. **Balanced representation.** Negation is free (flip every trit). There is no
   sign bit and no asymmetric range — `MIN` is exactly `-MAX`, so the
   `abs(INT_MIN)` class of bug cannot exist. Truncating division rounds to
   *nearest*, not toward zero, so there is no floor/trunc/round distinction to
   get wrong.

Everything else in this document is engineering, not ternary mysticism.

---

## 2. Data representation

### Sizes

| Unit      | Trits  | Values      | Range               | Role                      |
|-----------|--------|-------------|---------------------|---------------------------|
| trit      | 1      | 3           | −1 … +1             | atom                      |
| **tryte** | **9**  | 19,683      | ±9,841              | addressable unit ("byte") |
| **word**  | **27** | 7.63 × 10¹² | ±3,812,798,742,493  | register, address, instr  |
| long      | 54     | 5.81 × 10²⁵ | ±2.9 × 10²⁵         | full product of two words |

27 trits ≈ 42.8 bits — comfortably wider than a 32-bit binary machine, and 27 is
3³, so the word divides cleanly into 3 trytes, 9 tribbles, or 27 trits. This is
the "don't economise" choice: Setun's 18 was picked so products fit in a host
`i64`, which is exactly the kind of scarcity thinking we are rejecting.

### Host storage

- A **word** is a host `i64` holding the plain integer value in balanced range.
  Add, subtract, and compare are native host operations; wrap back into balanced
  range afterward. Correct and fast for free.
- A **product** needs `i128` intermediates (3⁵⁴ ≈ 5.8 × 10²⁵ overflows `i64`).
  This is the one real cost of choosing 27 over 18, and on a modern host it is
  negligible.
- A **tryte in memory** is a host `i16` (±9,841 fits easily).
- **Digit form** — needed only for shifts, tritwise logic (min/max/consensus),
  and display — comes from a lookup table over the 3⁹ tryte values, or from a
  positive-mask/negative-mask bitmask pair.

> **Never** represent a number as an array of one trit per byte. That decision is
> unrecoverable without a rewrite, and it is the most common way these projects
> die.

### Text

One **word per character**. 3.8 × 10¹² possible values against Unicode's
1.1 × 10⁶ code points, so every scalar value fits with room to spare.

Native strings use no UTF-8, UTF-16, surrogate pairs or variable-length
decoding: a string is an array of words, indexing is O(1), and length in scalar
values equals length in words. Explicit boundary helpers convert external UTF-8
octets to and from native scalar words.

(For reference: 13 trits would already cover all of Unicode. We use 27 because
uniformity is worth more to us than the space.)

---

## 3. Machine model

### Registers

**27 general-purpose registers**, each one word, indexed by a 3-trit field
(3³ = 27 — the field size and the register count match exactly, so no encoding
space is wasted and none is missing).

- `r0` reads as zero, writes discarded.
- `r1`–`r26` general purpose; calling convention set by the assembler, not by
  the hardware.
- Separate: `PC` (one word), plus a small set of system registers for traps.
- **No flags register.** See §1.

### Address space

An address is a full word: **3²⁷ ≈ 7.6 × 10¹² addressable trytes**. Not a
constraint we will ever hit.

Physical RAM is a launch-time parameter, sparsely allocated by the emulator.
Default: **3¹⁶ = 43,046,721 trytes** ≈ 82 MiB of host memory. Raise it freely.

Memory is **tryte-addressed**, and **unaligned access is permitted** —
alignment requirements exist to simplify hardware, and we have no hardware.

### Instruction encoding

Fixed width, one word (27 trits) per instruction. Three formats — the encoding
of record is `spec/isa.toml`, and `docs/ISA.md` is generated from it:

```
R:  [ opcode 6 ][ rd  3 ][ rs1 3 ][ rs2 3 ][ imm 12 ]      = 27 trits
L:  [ opcode 6 ][ rd  3 ][ imm 18 ]                        = 27 trits
B:  [ opcode 6 ][ rs1 3 ][ off- 6 ][ off0 6 ][ off+ 6 ]    = 27 trits
```

All three put the opcode in trits 21–26 and a register in 18–20, so a decoder
reads both before it knows the format.

`B` exists because the three-way branch needs three targets in one word, which
neither of the other formats can carry. Six trits each gives ±364 words of
reach; `JMP`'s 18-trit immediate covers anything further.

- opcode space: 3⁶ = **729 instructions** (we will use perhaps 60; the room is
  free)
- short immediate: ±265,720
- long immediate: ±193,710,244 — a full-sized constant in a single instruction,
  no `LUI`/`ADDI` pair needed

### Instruction set sketch

To be pinned down in `ISA.md`. Shape:

- arithmetic: add, sub, mul (low/high), div-rem (round-to-nearest), neg (free)
- tritwise: min, max, consensus, any, invert, shift, rotate
- memory: load/store tryte, load/store word; sign extension is a no-op
- control: **3-way branch** on compare, call, return, trap
- system: trap entry/return, three privilege levels (one trit: user /
  supervisor / machine), MMU control

---

## 4. Emulator

**Language: Rust.**

- native `i128` (MSVC C has no `__int128`, which rules out the obvious C path)
- compiles to WASM — the ternary machine runs in a browser tab, which is by far
  the best demo this project can have
- `winit` + `softbuffer`, or SDL2, for the framebuffer window
- the borrow checker is worth having on a project measured in years

Simple interpretive dispatch. **No JIT, no threaded code, no clever dispatch
tricks** until a profile proves they are needed. Target ~10–100 M
instructions/sec, which is more than enough to run a GUI.

### Debug facilities — built early, not bolted on

This is where being on a modern PC pays off most:

- full instruction trace to disk, with symbol annotation
- machine-state snapshot / restore, and **reverse execution** by replaying from
  the last snapshot
- a gdb remote-serial-protocol stub, so a real debugger drives the machine
- watchpoints on any address range
- a differential test harness: a slow, obviously-correct reference
  implementation of every operation, checked against the fast path over random
  inputs

---

## 5. Devices

Memory-mapped register blocks. **Build the boring devices early** — they are
small, and each one unblocks a large amount of work above it.

| Device         | Notes                                                         |
|----------------|---------------------------------------------------------------|
| serial console | first device; "hello world" depends on nothing else           |
| timer          | nanosecond resolution, periodic interrupt                     |
| **blitter**    | src, dst, dimensions, raster-op → host does the copy natively |
| framebuffer    | see below                                                     |
| keyboard       | delivers word-sized Unicode scalars directly                  |
| mouse          | absolute position + buttons                                   |
| block device   | disk image, tryte-addressed sectors                           |
| RTC            | wall clock                                                    |
| host bridge    | debug-only: printf, exit, breakpoint into the host            |

The **blitter is not optional**. Without it, every window drag and glyph render
runs as an emulated software loop and becomes the bottleneck of the entire
system. With it, fonts and window movement are fast from day one. This is also
historically honest — the Amiga and the Atari ST both did exactly this.

### Framebuffer

- **6 trits per channel** = 729 levels each; **18 trits (2 trytes) per pixel**
- 729³ ≈ 387 million colours — finer than 24-bit RGB, downsampled to the host's
  8 bits per channel on output
- default resolution **1280 × 720**, configurable; costs 1,843,200 trytes
  ≈ 3.5 MiB of host memory, which is nothing
- optional indexed mode: 1 tryte per pixel, 19,683-entry palette

Note the contrast with scarcity-minded design: 3 trits per channel (27 levels,
19,683 colours) would "work". We take 6 because we can.

---

## 6. Toolchain

**Develop on the desktop, verify both toolchains.** The host assembler and
compiler are Python. Their guest counterparts and the image writer run on T27;
the full verification suite requires the guest to reproduce a freshly built
host system byte for byte. Self-hosting is implemented, but is not a prerequisite
for editing the OS.

The original options below explain the starting point. The implemented choice
is the small imperative language in [LANGUAGE.md](LANGUAGE.md), with assembly
output and a compiler in each environment.

Original alternatives:

1. **Assembler in Python** — fast to write, trivial to iterate on while the ISA
   is still moving.
2. **A systems-language backend** targeting our ISA, run on the desktop. Zig, or
   a small purpose-built language in the Pascal/Modula tradition; **not C**,
   which assumes `CHAR_BIT`, two's complement, and byte addressing throughout.
   **Do not retarget LLVM** — the same trap as QEMU, a binary-word-shaped IR all
   the way down.
3. **Forth, optionally, as a bring-up tool only.** An interactive shell on the
   target for poking memory and testing traps, the MMU, and device registers
   before a real compiler exists. Roughly two weeks of work. It is *not* the
   foundation of the OS — past ~10–20k lines a Forth codebase is safely
   editable only by its author, which is a poor basis for a GUI system.

Scale reference: Wirth's complete single-user workstation system — windows,
mouse, text editor, compiler, filesystem, network — is about 10,000 lines total.
This is a tractable project.

---

## 7. Why not QEMU

Asked and settled. QEMU's value is TCG, which translates guest operations into
*host binary* operations, plus its device models and block layer. A ternary
target gets almost none of it: every ternary op becomes a call to a helper we
wrote ourselves, so we would pay a brutal frontend learning curve for a JIT that
cannot help. TCG's IR is binary-word-shaped at every level.

A standalone emulator with a serial console is ~1,500 lines. The QEMU-ish
conveniences we actually want — disk images, a framebuffer window, a gdb stub —
are a few hundred lines each, and we want them custom anyway.

---

## 8. Milestones

See **`ROADMAP.md`** for the epoch plan — this section is deliberately a pointer
rather than a second list, so the two cannot drift.

The short version: eleven epochs, each freezing a specific set of contracts and
each ending in something runnable. E0 to E4 are done.

| # | Epoch             | Ends when you can…                           |
|---|-------------------|----------------------------------------------|
| 0 | Vertical slice    | print "hello world" from guest code          |
| 1 | The Machine       | trust the CPU completely                     |
| 2 | Ergonomics        | attach a debugger and boot from a disk image |
| 3 | Escaping assembly | stop writing assembly                        |
| 4 | The Kernel        | run isolated processes from disk             |
| 5 | Machine finished  | see a screen and be seen typing at it        |
| 6 | A system to use   | **sit down and use it**                      |
| 7 | On a screen       | use the same system in a window              |
| 8 | Window system     | move, resize and close several windows        |
| 9 | A desktop         | **use it the way you use a small Linux one**  |
| 10 | Habitability     | —                                             |

---

## 9. Decisions, and where they were made

Every question this section opened is now closed. They are kept rather than
deleted, because what was decided matters less than what it was decided
*instead of*.

| Question | Answer | Where |
|---|---|---|
| Opcode assignment and mnemonics | 35 instructions, three formats | E1, `spec/isa.toml` |
| Trap model | one entry point and a cause register, not a vector table | E1, `spec/traps.toml` |
| MMU page size | 3⁹ = 19,683 trytes; three levels of 729 | E4, `spec/mmu.toml` |
| Calling convention | six arguments in registers, frame on the stack | E1, `spec/abi.toml` |
| Compiler backend | a small language of our own, not a retarget | E3, `docs/LANGUAGE.md` |
| Floating point | **none** | E5, below |

### No floating point

Nothing between here and a desktop needs it. Coordinates, colours, timings and
layout are integers; where a fraction turns up — a scale factor, a ratio — a
27-trit word holds ±3.8 × 10¹², which leaves room for a fixed point wherever
one is wanted.

Against that: balanced-ternary floating point would need its own normalisation
and rounding rules, with no prior art to check them against and nothing for the
differential fuzzer to check them *with* — the two things that made the integer
arithmetic trustworthy both fail here. It would also be a library with no
callers, since the language has no float type and giving it one was work E3
deliberately did not do.

The opcode block stays reserved, so this is reversible the day something needs
it. Nothing has.
