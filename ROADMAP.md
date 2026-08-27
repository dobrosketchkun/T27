# Roadmap — Epochs

Bird's-eye plan. Companion to `PROJECT.md` (what and why) and `LAYOUT.md`
(where things live).

---

## How to read this

Two rules govern the whole plan, and they are what make it a plan rather than a
list of wishes.

**1. Each epoch freezes a set of contracts.** A contract is anything two pieces
of the system must agree on: instruction encodings, the calling convention,
device register layouts, the page-table format, the syscall numbers. Contracts
change *freely inside* an epoch and are *frozen at its boundary*, with a version
bump in `spec/`. The reason multi-year projects die is churn — rewriting drivers
because a register moved, rewriting guest code because an opcode changed. This
structure exists to make churn impossible rather than merely discouraged.

**2. Each epoch ends with something runnable.** No epoch delivers only
infrastructure. If an epoch has no demo, it has no exit criterion, and work
without an exit criterion expands until motivation runs out.

Effort is given as relative weight, not calendar time, because that depends
entirely on how many evenings a week this gets.

---

## The bird view

```
E0  Vertical slice     ── word format, instr format ──┐
                                                      ▼
E1  The Machine        ── full ISA, ABI, traps ───────┐
                                                      ▼
E2  Ergonomics         ── devices, image formats ─────┐
                                                      ▼
E3  Escaping assembly  ── language, codegen, runtime ─┐
                                                      ▼
E4  The Kernel         ── MMU, syscalls, processes ───┐
                                                      ▼
E5  Machine finished   ── screen, input, front ends ──┐   hardware done
                                                      ▼
E6  A system to use    ── console, files, shell ──────┐   usable
                                                      ▼
E7  On a screen        ── the same system, windowed ──┐
                                                      ▼
E8  Windows            ── compositor, apps ───────────┘

E9  Habitability       ── ongoing, never "done"
```

| # | Epoch             | Weight | Ends when you can…                            |
|---|-------------------|--------|-----------------------------------------------|
| 0 | Vertical slice    | XS     | print "hello world" from guest code           |
| 1 | The Machine       | **L**  | trust the CPU completely                      |
| 2 | Ergonomics        | M      | attach a debugger and boot from a disk image  |
| 3 | Escaping assembly | **XL** | stop writing assembly                         |
| 4 | The Kernel        | **L**  | run isolated processes from disk              |
| 5 | Machine finished  | M      | see a screen and be seen typing at it         |
| 6 | A system to use   | **XL** | **sit down and use it**                       |
| 7 | On a screen       | **L**  | use the same system in a window               |
| 8 | Windows           | **XL** | use several programs at once                  |
| 9 | Habitability      | ∞      | —                                             |

E0 to E4 are done: there is a machine, a language, and a kernel. Nothing yet
that a person can interact with, which is what E6 is for.

The heavy ones from here are 6 and 8. E6 is heavy because a system that only
does what its demo does is not a system, and the difference is all in the parts
nobody watches.

---

## E0 — Vertical slice ✅

**Goal:** prove the entire pipeline end to end with the smallest possible
version of every part. This is not a prototype to be thrown away; it is the
skeleton everything else grows on.

**Freezes:** trit/tryte/word representation. Instruction *format* (the two
27-trit layouts). Repository layout. `do.py`. Nothing else — the instruction
*set* stays wide open.

**Build**, in order:

| # | Step | State |
|---|------|-------|
| 1 | `git init`, `.gitignore`, `.gitattributes`            | done |
| 2 | name the architecture — **T27**                      | done |
| 3 | `spec/isa.toml`, `spec/devices.toml`                  | done |
| 4 | `spec/generate.py` + `do.py` with the conda guard     | done |
| 5 | `hw/core` — word type, balanced arithmetic, encode/decode | done |
| 6 | `hw/emu` — fetch-execute loop, flat memory            | done |
| 7 | serial device + `hw/frontend-cli`                     | done |
| 8 | `tools/tas` — minimal assembler                       | done |
| 9 | `sw/hello/hello.tasm` → run it                        | done |

**Demo:** `python do.py run sw/hello` prints `Hello, world`.

**Exit criteria:**
- the above works from a clean clone
- round-trip tests pass: integer → balanced trits → integer, across the full
  word range and both wraparound edges
- the generator produces both the Rust and the Python tables, and CI fails if
  regenerating yields a diff

**Retires the risk:** "is a host `i64` in balanced range actually the right
representation?" Answered in a weekend rather than discovered in month six.

---

## E1 — The Machine ✅

**Goal:** a complete, correct, *frozen* CPU. This is the epoch that gets
skipped, and skipping it is why emulator projects collapse in month eight —
**you cannot debug an operating system on a CPU you do not trust.** Every bug
left here is later misattributed to the kernel, three abstraction layers away.

**Freezes:** the full ISA at **v1.0**. The ABI — register roles, calling
convention, stack layout. The trap and interrupt model.

**Build:** every instruction, with the edge cases actually thought through —
multiply high/low, division rounding to nearest, shift semantics, tritwise
consensus, trap-on-what. A slow, obviously-correct reference implementation of
each operation. A differential fuzzer running fast path against reference. A
conformance suite of guest programs with expected final states.

| # | Step | State |
|---|------|-------|
| 1 | decide overflow, trap model, 1.0 scope        | done |
| 2 | `spec/isa.toml` — 35 instructions, 3 formats  | done |
| 3 | `spec/traps.toml`, `spec/abi.toml`            | done |
| 4 | `hw/core/reference` — the trit-vector oracle  | done |
| 5 | `hw/emu/alu` + all 35 instructions, traps     | done |
| 6 | differential fuzzer, `do.py fuzz`             | done |
| 7 | `tas`: ABI names, pseudo-instructions         | done |
| 8 | conformance coverage of every opcode          | done |
| 9 | symbol-annotated trace a human can read       | done |
| 10 | soak clean, then stamp ISA 1.0               | done |

**Demo:** a non-trivial pure-computation program — a ternary-native
arbitrary-precision routine, or a small interpreter — running correctly and
provably.

**Exit criteria — all met:**
- every opcode exercised by the conformance suite — enforced by `do.py
  conformance`, which counts executions and fails on any instruction nothing
  reaches
- differential fuzzing clean over ~10⁹ random operations — 1,050,605,430
  across two seeds, no disagreement
- `spec/isa.toml` stamped `1.0`
- an instruction trace a human can read — `t27 --trace --symbols`, naming
  locations as `putnum+6` and registers by their ABI roles

Still owed from this epoch, carried into E2: the emulator does not yet refuse
an image built against a different ISA version, because images have no header
to put the version in. E2 designs the executable format and that check lands
with it.

**Dominant risk:** declaring this done early because it isn't fun.

---

## E2 — Ergonomics ✅

**Goal:** make the machine pleasant to develop on, before there is much to
develop. Cheap now, priceless later.

**Freezes:** device register layouts for serial, timer, block, RTC, and the
host bridge. Interrupt delivery. The `.tobj` / `.texe` / `.timg` formats.

**Build:** the device bus, interrupts, executable and image formats, a boot
ROM, multi-file assembly, and the debug stack.

| # | Step | State |
|---|------|-------|
| 1 | decide linking scope, debugger kind, boot model    | done |
| 2 | `spec/devices.toml` — five devices, slots reserved | done |
| 3 | `spec/traps.toml` — interrupts, IE/PIE/IP          | done |
| 4 | `spec/formats.toml` — `.texe`, `.timg`, memory map | done |
| 5 | `hw/emu/devices` — the slot bus and five devices   | done |
| 6 | interrupt delivery, priority, IE discipline        | done |
| 7 | `tas` multi-file, `sw/lib`, `.texe`/`.timg`        | done |
| 8 | `sw/boot/rom.tasm` — boot from the disk            | done |
| 9 | `hw/emu/history` — reverse execution               | done |
| 10 | `hw/debug` + the interactive debugger             | done |
| 11 | source line tables, break on a line               | done |

Two departures from the original plan, both deliberate:

- **No `tld` and no `.tobj`.** tas assembles several files as one unit with
  shared labels, which is what a guest library actually needs. A relocation
  format designed before any compiler exists to use it would be guesswork;
  `spec/formats.toml` reserves it for E3.
- **No gdb stub.** gdb's remote protocol is byte-addressed and binary
  throughout, so a 27-trit tryte-addressed machine would have to misrepresent
  every value it reports — the same trap §7 describes for QEMU and LLVM. The
  native debugger shows `sp = 699  0t+00-0-0`, which is the thing most worth
  seeing here and exactly what the protocol cannot carry.

The Forth bring-up shell was not built. The debugger covers what it would have
been for, and E3 no longer needs it.

**Demo:** boot from a disk image, take a timer interrupt, break on a source
line, step backwards over it. All four work.

**Exit criteria — all met:**
- guest code loads from a disk image rather than being injected — a ROM in
  guest assembly reads sector 0, checks the magic, copies the payload and jumps
- a breakpoint can be set on a source line and registers inspected —
  `break selftest.tasm:63`, and every value shown in decimal and trits
- device layouts documented in `docs/DEVICES.md` and not touched again

Also settled here, carried from E1: `.texe` records the ISA version it was
built against, and the loader refuses what it cannot run.

**Dominant risk:** treating the debugger as optional. It is the single highest
leverage thing in the repository from E3 onward.

---

## E3 — Escaping assembly ✅

**Goal:** stop writing assembly. The largest epoch, with the least visible
output per hour, and the one that determines whether the GUI ever exists.

**Freezes:** the source language. The codegen contract. The runtime startup
convention and the guest standard library's shape.

**Build:** a compiler for a language of our own (`tools/tcomp`), emitting
`.tasm` rather than an image so everything E2 built keeps applying. A guest
runtime written in that language.

| # | Step | State |
|---|------|-------|
| 1 | decide the language, its ternary-ness, its allocator | done |
| 2 | `.line` in tas, so compiled code maps to its source  | done |
| 3 | lexer, parser, syntax tree                           | done |
| 4 | code generation: expressions, calls, frames          | done |
| 5 | control flow, including `branch` → one BR3           | done |
| 6 | arrays, pointers, strings, globals                   | done |
| 7 | `sw/lib/rt.t27` — the runtime, in the language        | done |
| 8 | conformance written in the language                  | done |
| 9 | `docs/LANGUAGE.md`                                   | done |

**Departure from the plan:** no existing compiler was retargeted. Zig, LLVM and
gcc all assume an eight-bit unit of memory throughout, so retargeting means
fighting that assumption everywhere — the third instance of the lesson QEMU
(§7), LLVM (`PROJECT.md` §6) and gdb (E2) each taught. Writing one turned out
smaller than winning that fight, and it is about 1,400 lines.

**Demo:** `sw/lang` — recursion, arrays, pointers, sorting, the tritwise
operators and the three-way branch, compiled and booted.

**Exit criteria — all met:**
- new conformance tests can be written in the high-level language — `sw/lang`
  and `sw/gcd` are conformance cases written in it
- the compiler's own test suite is a compiled program
- assembly appears only where it must: the boot ROM, the stack and heap
  storage, one interrupt handler's save/restore, and `sw/selftest`, which is
  deliberately assembly because its job is to execute every instruction
  including the ones the compiler never emits

**Found by building it:** `sw/timer` livelocked once `putnum` became compiled
code. The handler acknowledged the timer on entry, which arms the next period
immediately; when the handler was three instructions long that was harmless,
but once it was hundreds the next interrupt was already pending on return and
the interrupted instruction never ran. Acknowledging last fixes it. A real
concurrency bug, and one that only appeared because something got slower.

---

## E4 — The Kernel ✅

**Goal:** multiple isolated programs, loaded from disk, preempted.

**Freezes:** the MMU and radix-3 page table format. The syscall interface. The
process model. The filesystem layout.

**Build:** the MMU, privilege, a scheduler, a filesystem, and a kernel written
in the language E3 produced.

| # | Step | State |
|---|------|-------|
| 1 | `spec/mmu.toml` — pages, levels, entry format       | done |
| 2 | translation and privilege in `hw/emu`               | done |
| 3 | `spec/syscalls.toml`, `spec/filesystem.toml`        | done |
| 4 | `tools/mkimage` — kernel plus programs on one disk  | done |
| 5 | `sw/kernel/entry.tasm` — the trap stub              | done |
| 6 | `sw/kernel/kernel.t27` — loader, scheduler, syscalls | done |
| 7 | `sw/ulib` — a user runtime that goes through traps  | done |
| 8 | three user programs, one of which misbehaves        | done |

**No new instructions.** The MMU is driven entirely through system registers,
so ISA 2.0's major bump is not about anything being added: `RDSYS` and `WRSYS`
changed meaning, faulting in user mode. That is what a major version is for.

**Demo:**

```
crasher running
counter 1
kernel: crasher died: bad address
ticker  1
counter 2
ticker  2
...
```

Three processes from a disk the kernel was not built with, preempted by the
timer, isolated by the MMU. The interleaving is exact because the machine is.

**Exit criteria — all met:**
- separation enforced by the MMU, verified by tests that try to violate it —
  eight of them, covering unmapped pages, read-only pages, kernel-only pages,
  system registers, `HALT`, and device addresses from user mode
- a program can be added to the disk image and run without rebuilding the OS —
  demonstrated with a byte-identical kernel and a program it had never seen
- syscall numbers frozen in `spec/syscalls.toml`

**The one surprising thing:** pages are *centred*, not aligned. Splitting a
balanced address into a page and an offset is exactly `DIV` and `REM`, so the
offset is signed and page *n* covers *n*·19683 ± 9841. Using the machine's own
arithmetic beats defining a second kind of division that exists only in the
MMU, and it costs half of page 0, which lies in device space anyway.

**Found by building it:** the first schedule ran each process to completion
instead of preempting. `TRET` restores `IE` from `PIE`, and `PIE` was never
set — so control passed to a process that could never be taken away from it.
One line in `activate()`.

---

## E5 — The machine, finished

**Goal:** every device the design ever promised, and every front end. After
this the hardware is done, and nothing below the operating system changes
again.

**Freezes:** framebuffer, blitter, keyboard and mouse register layouts — the
last unfrozen device interfaces. The snapshot format. The instruction set, for
good.

**Build:**

| # | Step |
|---|------|
| 1 | framebuffer device — 18-trit pixels, at a real resolution |
| 2 | the blitter: fill, copy, raster operations |
| 3 | keyboard and mouse, with an event queue |
| 4 | `hw/frontend-gui` — an actual window |
| 5 | `hw/frontend-wasm` — owed since E0; see below |
| 6 | snapshot and restore, to a file |
| 7 | close the floating-point question in `PROJECT.md` §9 |

**The blitter is load-bearing, not decoration.** 1280×720 is 921,600 pixels; a
software fill at five instructions each is 4.6M instructions per frame, which
on a plain interpreter is roughly four frames a second. That is not a slow GUI,
it is no GUI. Everything above depends on the blitter existing, which is why
`PROJECT.md` §5 asked for it and why it is not optional here.

**A debt, stated plainly.** The cross-cutting rules below have claimed since E0
that "the WASM build stays green from E0". It was never built at all, so that
rule was never true. It is scheduled here rather than quietly dropped, because
the alternative is a rule nobody believes.

**Demo:** the machine boots into a window, paints, and receives keystrokes and
mouse movement.

**Exit criteria:**
- every device in `PROJECT.md` §5 exists, works, and is documented
- one disk image boots headless, windowed, and in a browser
- a snapshot taken under one front end restores under another
- the instruction set is declared complete

---

## E6 — A system you can use

**Goal:** stop being a demonstration. Somebody sits down at this machine and
uses it, doing things nobody wrote a demo for.

This is the epoch the old roadmap did not have. It went from a kernel straight
to graphics, and nothing in it ever made the machine *interactive* — there was
no plan, in any mode, that produced a prompt. That was the gap.

**Freezes:** the console abstraction, the on-disk filesystem, the process API.

**Build:**

| # | Step |
|---|------|
| 1 | interactive input: stop draining stdin, deliver keystrokes as they arrive |
| 2 | a keyboard driver and a line discipline — echo, backspace, editing |
| 3 | the console as an *abstraction*, with a serial back end |
| 4 | a writable filesystem: allocation, directories, create/read/write/delete |
| 5 | the process API: spawn, wait, exit status, kill |
| 6 | a shell — parsing, arguments, exit status, redirection |
| 7 | utilities as ordinary programs: `ls`, `cat`, `echo`, `cp`, `rm`, `ps`, `kill` |
| 8 | `docs/USING.md`, written for someone using the machine, not building it |

**The console is an abstraction from the start, and that is the load-bearing
decision of this epoch.** Terminal mode is not the "real" mode with graphics
layered on later; it is the first of two back ends behind one interface. Build
it any other way and E7 becomes a bolt-on, which is exactly the outcome being
avoided.

**Demo:** a prompt. You list files, write one, run a program, and kill it.

**Exit criteria:**
- a person can use the machine without being told what to type
- the shell and every utility are ordinary programs on the disk, with no
  kernel support that exists only for them
- nothing in the demonstration is special-cased
- it still runs headless, so conformance keeps working

**Dominant risk:** this is where a proper system is won or lost. The temptation
is to build exactly what the demo needs — a shell that parses the three
commands in the script, a filesystem that holds the four files it opens. That
produces a convincing demonstration and an unusable system, and the difference
only appears when somebody tries something unplanned.

---

## E7 — The same system, on a screen

**Goal:** graphical mode as a peer of terminal mode, not a layer over it.

**Freezes:** the font format, the drawing API.

**Build:**

| # | Step |
|---|------|
| 1 | font rasterising and a glyph cache |
| 2 | a framebuffer console behind the same abstraction the serial one uses |
| 3 | the same shell, unchanged, in a window |
| 4 | mouse cursor and text selection |
| 5 | a drawing API for programs that want pixels |

**Demo:** one disk image. `--graphical` gives a windowed console running the
shell; headless gives the same shell on stdout; neither is the special case.

**Exit criteria:**
- the shell binary is byte-identical in both modes, and so is every utility
- a program can draw without knowing which mode it is in
- terminal mode loses nothing — no feature exists only on the screen

---

## E8 — Windows

**Goal:** several programs on screen at once.

**Freezes:** the window protocol, the compositing model, event routing, the
widget toolkit's core.

**Build:** compositor, window manager, event routing to the focused window,
widgets, a desktop shell, and applications worth having rather than worth
demonstrating.

**Demo:** several windowed applications open at once, movable, focusable,
usable with the mouse — and the terminal is one of them.

**Exit criteria:** you would rather show someone this than explain it.

---

## E9 — Habitability

Never finished, and that's correct. Networking. More applications. Better
tooling. Documentation. Self-hosting, *if* you decide you want the machine to
feel alive — see `PROJECT.md` §6; it remains an aesthetic choice, not an
engineering requirement.

---

## Cross-cutting rules

- **The conformance suite only grows.** Tests are never deleted, only added.
  It is the accumulated definition of what "correct" means for this machine.
- **Every epoch's demo keeps working forever.** `do.py run sw/hello` should
  still print `Hello, world` during E8. When it stops, something broke that you
  want to know about immediately.
- **Everything stays runnable headless.** Conformance depends on it, and a
  graphical system that cannot be driven from a script cannot be tested.
- **`spec/` versions bump at epoch boundaries.** Inside an epoch, break things
  freely. At the boundary, stamp it and stop.
- **The WASM build stays green once E5 builds it.** Written as a rule from E0
  and never honoured, which is why it now names the epoch that makes it true.

---

## Risk register

Ordered by how much damage each does, worst first. Rewritten at E5: the risks
that dominated the first half were about trusting the machine, and those are
retired. What remains is about building a system rather than a showcase.

1. **Building what the demo needs.** A shell that handles the commands in the
   script; a filesystem that holds the files the demo opens. It looks finished
   and collapses the moment anyone does something unplanned. → E6's exit
   criteria are deliberately about *unrehearsed* use.
2. **Graphical mode as a bolt-on.** If the console is not an abstraction before
   the framebuffer exists, E7 becomes a second implementation of everything and
   the two modes drift apart. → the abstraction lands in E6, with only one back
   end behind it, on purpose.
3. **The blitter treated as optional.** Without it the GUI runs at about four
   frames a second, which is not a slow system but an unusable one, and the
   discovery comes late. → E5, and measured rather than assumed.
4. **Interactivity deferred again.** It has been deferred twice: the Forth
   shell dropped in E2, and never scheduled since. A machine nobody can type at
   is hard to stay interested in. → E6 exists.
5. **Device interfaces changing after drivers exist.** → freeze at E5, and
   design them more generously than seems necessary.
6. **Scope creep toward hardware realism** — gate-level simulation, buildable
   designs, cycle accuracy. → `PROJECT.md` anti-goals exist for this.
7. **Ternary decoration mistaken for progress.** → `PROJECT.md` §1.

---

## What happens next

E5, and then the machine is finished. See the table in the E5 section above.
