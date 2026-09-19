# Roadmap — Epochs


The desktop foundation is recorded in [GUI.md](GUI.md); the panel, icons and
wall-clock refinement is tracked in [DESKTOP_SHELL.md](DESKTOP_SHELL.md).
Bird's-eye plan. Companion to `PROJECT.md` (what and why) and `LAYOUT.md`
(where things live).

The E17 platform milestone [PLATFORM.md](PLATFORM.md) completed on 2026-09-19:
language and SDK, resource scalability, application cooperation, session
management, and document interoperability. Its verification record includes
full guest system reproduction. Everyday applications remain deferred for a
separate discussion of their purpose and scope.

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
E7  Files, properly    ── paths, descriptors, pipes ──┐
                                                      ▼
E8  On a screen        ── the same system, windowed ──┐
                                                      ▼
E9  Window system      ── compositor, WM, routing ────┐
                                                      ▼
E10 A desktop          ── toolkit, panel, apps ───────┐   the destination
                                                      ▼
E11 Where programs come from ── /system, /apps, install ┐
                                                      ▼
E12 The network        ── a link, frames, datagrams ──┐
                                                      ▼
E13 Pictures           ── inflate, PNG, a viewer ─────┐
                                                      ▼
E14 A file manager     ── the toolkit grows up ───────┐
                                                      ▼
E15 A text editor      ── display lines, dialogs ─────┐
                                                      ▼
E16 Making it quick    ── the emulator, three times ──┘

E17 Habitability       ── ongoing, never "done"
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
| 7 | Files, properly   | **XL** | keep work, in a tree, and join programs up    |
| 8 | On a screen       | **L**  | use the same system in a window               |
| 9 | Window system     | **L**  | move, resize and close several windows        |
| 10 | A desktop        | **XL** | **use it the way you use a small Linux one**  |
| 11 | Programs' origin | S      | install one without rebuilding the system     |
| 12 | The network      | **L**  | make two machines talk, in guest code         |
| 13 | Pictures         | M      | read a PNG anybody else could read            |
| 14 | A file manager   | **L**  | work in a window without being told how        |
| 15 | A text editor    | M      | write a file without being shown a key first   |
| 16 | Making it quick  | M      | watch it fill a window without noticing        |
| 17 | Habitability     | ∞      | —                                             |

E0 to E6 are done: there is a machine, a language, a kernel, and a prompt you
can sit down at.

The heavy ones from here are 7 and 10, and they are heavy for the same reason:
both are the difference between a demonstration and a system, and that
difference lives entirely in the parts nobody watches. E10 is the destination —
a desktop someone who has used a small Linux one can sit down at.

E7 was not in the original plan. It exists because E6 shipped a filesystem that
is honest about what it does and far too small to build a desktop on, and
because finding that out after the file manager was written would have meant
writing it twice.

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

## E5 — The machine, finished ✅

**Goal:** every device the design ever promised, and every front end. After
this the hardware is done, and nothing below the operating system changes
again.

**Freezes:** framebuffer, blitter, keyboard and mouse register layouts — the
last unfrozen device interfaces. The snapshot format. The instruction set, for
good.

**Build:**

| # | Step |
|---|------|
| # | Step | State |
|---|------|-------|
| 1 | framebuffer device — 18-trit pixels, 1280×720          | done |
| 2 | the blitter: fill, copy, colour-keyed copy             | done |
| 3 | keyboard and mouse                                     | done |
| 4 | `hw/frontend-gui` — an actual window                   | done |
| 5 | `hw/frontend-wasm` — owed since E0                     | done |
| 6 | snapshot and restore, to a file                        | done |
| 7 | close the floating-point question                      | done |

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

**Exit criteria — all met:**
- every device in `PROJECT.md` §5 exists, works, and is documented — nine of
  them, and slots 9..26 still free
- one disk image boots headless, windowed, and under WebAssembly, producing the
  same console output and the same pixels in all three
- a snapshot taken headless restores in the window, byte-for-byte the same
  screen
- the instruction set is declared complete: 35 instructions, and floating point
  closed as *no* rather than left open

**Found by building it:** run-length encoding a snapshot made it *larger*, not
smaller. A painted screen stores two different trytes per pixel, so every run
was length one and each cost sixteen bytes to say so — 29MB for a machine whose
state is a few hundred kilobytes. Chunks now come in two kinds, told apart by
the sign of the count, and the same snapshot is 0.2MB.

The WASM build is checked by running it under Node against the same ROM and
disk the native build uses, not by observing that it compiled. `cargo build
--target wasm32-unknown-unknown` is the whole build — no bindgen, no npm, no
second toolchain to keep working.

---

## E6 — A system you can use ✅

**Goal:** stop being a demonstration. Somebody sits down at this machine and
uses it, doing things nobody wrote a demo for.

This is the epoch the old roadmap did not have. It went from a kernel straight
to graphics, and nothing in it ever made the machine *interactive* — there was
no plan, in any mode, that produced a prompt. That was the gap.

**Freezes:** the console abstraction. *Not* the on-disk filesystem or the
process API, whatever this section said while it was being written — E7 replaces
both, and freezing a format that cannot express a subdirectory would have been
the worst of the outcomes available.

**Build:**

| # | Step | State |
|---|------|-------|
| 1 | interactive input: stop draining stdin, deliver keystrokes as they arrive | done |
| 2 | a keyboard driver and a line discipline — echo, backspace, editing | done |
| 3 | the console as an *abstraction*, with a serial back end | done |
| 4 | a writable filesystem: allocation, directories, create/read/write/delete | done |
| 5 | the process API: spawn, wait, exit status, kill | done |
| 6 | a shell — parsing, arguments, exit status, redirection | done |
| 7 | utilities as ordinary programs: `ls`, `cat`, `echo`, `cp`, `rm`, `ps`, `kill` | done |
| 8 | `docs/USING.md`, written for someone using the machine, not building it | done |

**What it turned out to rest on**, none of which was in the plan:

- **The filesystem is one table whose entries are signed.** `0` free, `+n` the
  next sector, `-1` the end. Allocation and chaining are the same structure
  because the sign already tells them apart — no bitmap beside it, no
  end-of-chain value carved out of the range of real sector numbers.
- **`RX_READY` became a trit.** `+1` a character is waiting, `0` none yet,
  `-1` none ever again. Without that third state a piped script can never end,
  and a binary console has to invent a sentinel or a second register to say it.
- **`DIV` rounds to nearest and `REM` is centred**, which is right for pages
  (a page is centred on its address) and wrong for counting through a file.
  Entry 5 of 9 belongs to sector 0, and nearest-rounding puts it in sector 1.
  Anything that indexes needs `floor_div`; anything that maps does not.
- **A program image is copied as one contiguous physical run**, so every page
  it needs is allocated before any of them is mapped — `map_page` allocates a
  page table the first time it needs a level, and mapping as it went used to
  put one between the two halves of an image. That was invisible until a
  program grew past 9841 trytes.
- **The timer is acked last, not first.** The ack arms the next period, so
  doing it on entry charges the context switch against the slice it starts.
  E3 found this in one program; here it stopped the whole system before the
  first process ran an instruction.
- **Zeroing pages is assembly.** The compiler's loop cost about forty
  instructions a word, which made starting a program cost a million. Four
  instructions a word makes it a hundred thousand.

**The console is an abstraction from the start, and that is the load-bearing
decision of this epoch.** Terminal mode is not the "real" mode with graphics
layered on later; it is the first of two back ends behind one interface. Build
it any other way and E8 becomes a bolt-on, which is exactly the outcome being
avoided.

**Demo:** a prompt. You list files, write one, run a program, and kill it.
`python do.py boot` — and the disk is still there next time.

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

## E7 — Files and processes, properly ✅

**Goal:** the filesystem and the I/O model stop being the smallest thing that
worked. Everything a desktop is made of — a file manager, an editor, a settings
program whose setting is still there tomorrow — is an application waiting on
this. Building them first would mean building them twice.

**Why this epoch exists at all.** E6 produced a real allocator and called it a
filesystem. What it is not, stated plainly:

- one directory. No paths, no `.` or `..`, no working directory.
- no seek, no append, no truncate. A file is read from its start or written
  from its start, and that is all.
- no rename.
- no timestamps, on a machine that has had a clock on slot 3 since E2.
- a directory entry with all 27 of its words spent, and `KIND` a trit with all
  three of its values spent. A subdirectory has no value left to be. That is
  precisely the economising `PROJECT.md` §0 forbids, committed in the same file
  as a comment about how the format leaves room.
- redirection is a field on `spawn` rather than a descriptor a child inherits,
  so a pipe cannot be expressed at all.
- eight open files machine-wide and eight processes, on 43 million trytes.
- no consistency story. A crash between two writes leaves a chain half linked
  and nothing ever notices.

**Freezes:** the on-disk format — properly this time — the descriptor model,
and path syntax.

**Build:**

| # | Step |
|---|------|
| 1 | directory entry v3: 81 words — kind, mode, both timestamps, owner, and room left over |
| 2 | descriptors: a table per process; 0 in, 1 out, 2 errors; inherited across `spawn` |
| 3 | one stream interface — a console, a file and a pipe are the same thing to a reader |
| 4 | `spawn` takes the three descriptors its child starts with, so redirection stops being a special case |
| 5 | pipes, and `\|`, `<` and `>>` in the shell |
| 6 | subdirectories, absolute and relative paths, `.` and `..`, a working directory per process |
| 7 | seek, append, truncate, rename |
| 8 | `mkdir`, `rmdir`, `mv`, `pwd`, `cd`, `df`, `stat`, `wc` |
| 9 | an editor — a system whose only way to write a file is `echo >` is not one |
| 10 | a write order that survives the power going out, and an `fsck` that checks it held |

Every one of them is done, and `ed`, `stat`, `df`, `wc`, `fsck`, `pwd`,
`mkdir`, `rmdir` and `mv` are on the disk beside the E6 ones.

**What it turned out to rest on**, none of which was in the plan:

- **Three silent miscompilations, from one compiler bug.** A second `var` of a
  name already local to a function overwrote its entry without growing the
  frame, so the *next* variable declared got the same offset and the two shared
  a slot. The shell was reading a pid where it wanted an exit status. `tcomp`
  now refuses a repeated local, and refusing it found two more in kernel code
  that had been there since E4 — one of them live, in the truncate path.
- **The command line was landing inside the shell's own globals.** `args_base`
  was page 2, chosen when "no program of a sane size reaches page 2" was true.
  The shell reached 44469 trytes and the kernel wrote its arguments into the
  middle of it. Now page 5, with four clear pages beneath.
- **A program image is copied through the page tables**, one translation per
  page and then a straight copy. It used to be copied into a contiguous
  physical run, which was faster and true only while `alloc_page` was a bump
  allocator. E7 made processes give their pages back, and the first program
  started after a pipeline faulted on its own first instruction.
- **`free_tree` walked two of three levels**, freeing the leaf tables as though
  they were data and leaking the data itself.
- **`STATE_DIRTY` is -1 and so was "this is not our disk".** A disk that needed
  checking looked exactly like a disk that could not be read, which is what
  every trit-valued field costs if the error path shares the range.
- **The clock did not count.** The RTC held one number and never moved it. It
  now advances with the machine's own time — still deterministic — and the
  front end says what it starts at, so a test run begins at the epoch and a
  person's session begins today.

**Demo:**

```
$ mkdir notes
$ cd notes
$ ed letter
$ ls .. | wc
$ cat letter >> ../log
```

**Exit criteria:**
- a file can be made, found by path, appended to, renamed and deleted
- two programs joined by a pipe, neither of them knowing it is in one
- every utility works in descriptors, and none of them knows what a console is
- `fsck` on a disk interrupted mid-write says what is wrong and repairs it
- adding a field to a directory entry costs a generator run, not a version bump
- the E6 demo still works, unchanged, through the new model

**Dominant risk:** doing half of it. A descriptor model that files use and the
console does not, or paths that `open` understands and `spawn` does not, is
worse than either alone — every program then has to know which half it is in.
This changes everywhere at once or it does not change.

That risk did not land: the change did go in everywhere at once. `SYS_LIST` was
deleted rather than kept working, `sh` and every utility were rewritten against
descriptors, and no program in `sw/user` contains the word console.

---

## E8 — The same system, on a screen ✅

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

**What it turned out to rest on**, none of which was in the plan:

- **The font is a file, drawn rather than tabulated.** `sw/font/screen.tfont`
  is 95 glyphs as pictures, five by seven in a cell of six by ten, compiled by
  `tools/tfont` into a `.tfont` on the disk. A pixel is a *trit*: ink, paper,
  or nothing-here. Nothing uses the third value yet; a binary font would have
  needed a second plane or a colour key the day something did.
- **The glyph cache is the atlas.** Every glyph is painted once at boot into an
  off-screen strip, at the size it will be used, and a character is then one
  rectangle copy. A second row holds the same glyphs with ink and paper
  swapped, which is the whole of how selected text is drawn.
- **A monitor is a thing that can be unplugged.** Every machine has the
  framebuffer device; only a front end with a window sets `ATTACHED`. That one
  register is what chooses between the screen and the serial line, and it is
  why one disk image serves both.
- **The mouse is polled while idle, not only on a timer.** The timer interrupts
  a *process*; waiting at a prompt is exactly the state where nothing else
  would ever look at the mouse again. It was written the obvious way first and
  the pointer did not move.
- **Letting go of the mouse is not "type this now".** Taking a selection and
  delivering it are different events, and conflating them pasted everything
  twice -- once on release and once on the middle click.
- **Every rectangle a program asks for is clipped by the kernel.** The blitter
  takes an address, so an unclipped fill from user code would be a way to write
  anywhere in physical memory. The MMU protects processes from each other and
  does nothing about a device handed bad numbers.
- **The machine was five times slower than anyone had measured.** A window
  makes that impossible to ignore -- a terminal prints a line and waits, while
  a screen redraws. `field()`, which pulls a run of trits out of a word, built
  a 27-element vector to do it, and decoding one instruction calls it five or
  six times: about a million instructions a second, on a project that had
  justified building a blitter with the figure of twenty million. It is
  arithmetic now, the MMU has a TLB, and the step loop no longer asks nine
  devices for their opinion on every instruction. 1.4M/s to 6.7M/s.
- **Idling is a yield, not a sleep.** `HOST_IDLE` slept a millisecond inside
  the machine's own step loop, so a front end could not look at the keyboard
  until the guest had spent its whole budget of steps -- and at a prompt the
  guest spends that budget entirely on idling. A second a frame, which is what
  "extremely unresponsive" turned out to mean. The machine stops instead, and
  how long to wait is the front end's business.
- **The screen is read back to test it.** `tools/tfont/reader.py` matches each
  cell against the glyph that would have drawn it, so a graphical case says
  what the machine *said*. Checking a screen by looking at it is not checking
  it, and `--mouse` scripts a drag the way piped input scripts typing.

**Demo:** one disk image. `--graphical` gives a windowed console running the
shell; headless gives the same shell on stdout; neither is the special case.

**Exit criteria:**
- the shell binary is byte-identical in both modes, and so is every utility
  — it is one disk image, and `boot` and `boot --screen` differ only in which
  front end opens it
- a program can draw without knowing which mode it is in — `sw/user/draw`
  contains no test for a window, and its conformance case runs headless
- terminal mode loses nothing — no feature exists only on the screen

---

## E9 — The window system ✅

**Goal:** the mechanism. Several programs on screen, each owning a rectangle,
none able to draw over another.

**Freezes:** the window protocol, the compositing model, event routing.

**Build:**

| # | Step |
|---|------|
| 1 | a compositor: windows own buffers, the compositor owns the screen |
| 2 | a window manager: decorations, move, resize, raise, close |
| 3 | event routing — keyboard to the focused window, mouse to the one under it |
| 4 | the terminal from E8 becomes an ordinary window |
| 5 | damage tracking, so a blinking cursor does not repaint the screen |

**Demo:** three terminals open at once, movable and resizable, each running its
own shell, and closing one does not disturb the others.

**Exit criteria:**
- a program does not know how large the screen is or where it sits on it
- a program that stops responding does not freeze the desktop
- redraw is proportional to what changed, not to the screen

This epoch is the plumbing. It is not yet a desktop, and pretending otherwise
is how the next one gets skipped.

**What it turned out to rest on**, none of which was in the plan:

- **A window is a descriptor.** `window()` returns a file descriptor, so
  `term` is four lines: ask for a window, `spawn` a shell on it, wait, close.
  The shell it starts reads 0 and writes 1 exactly as it does on a serial line
  and never learns a window exists. Anything less than a descriptor would have
  meant a second way to write text.
- **The window record has no position in it, on purpose.** `WINDOW_INFO`
  reports size, focus and how many columns and lines fit; where the window sits
  is the window manager's business and a program that could read it would start
  to depend on it. `SCREEN` reports the *window's* size to a program that has
  one, because the surface it draws on is its window.
- **A contiguous run of pages is not something a free list can promise.** The
  window buffers and the scrollback rings are flat blocks, and the page
  allocator hands back freed pages in whatever order processes ended. The first
  window worked and every later one was scrambled. Reservations now come off
  the bump end and are recycled by handing the block to the next window rather
  than the page to the allocator. E7 learned the same thing about program
  images; it did not generalise, because nothing else asked for a run.
- **So the kernel had to be told how much memory there is.** A reservation that
  can fail needs to know when it has failed, and an OS cannot work out where
  memory ends -- probing means writing somewhere to see whether it answers, and
  if it answers, something has just been destroyed. Hence a `machine` device
  with one register. Every real machine says this somehow.
- **The pointer is not part of any window.** The compositor paints the screen;
  the pointer sits on top of it. Painting a window over the pointer without
  taking it off first left `pointer_shown` set with the pixels behind it stale,
  so the pointer vanished for the rest of the session and every later hide
  smeared old pixels into a window. It is taken off before anything paints and
  put back at the flush.
- **Closing a window is a compositing event, not a window event.** What shows
  through a hole is the desktop and whatever was underneath, and only the
  compositor knows that. Marking the screen dirty was not enough: the closed
  window's pixels sat there, and every reading taken afterwards was of a screen
  that no longer matched the window table.
- **Damage is a rectangle, and it has to contain everything the repair draws.**
  A flag per window means one character repaints a whole window. A rectangle
  means one character costs one cell -- but a rectangle that reaches into a
  frame makes the repair draw that frame whole, outside the rectangle, on top
  of the window in front. The rectangle grows to hold any frame it touches.
- **A screen case needs a way to spend a frame without saying anything.** Keys
  arrive one a frame, so a case that clicks partway through its typing cannot
  pad with blank lines: which window they land in depends on how fast the
  machine was that run, and the expected text moves with it. A backspace at the
  start of an empty line is nothing, in any window.

---

## E10 — A desktop ✅

**Goal:** it looks and behaves like a simple Linux desktop. Not a demonstration
that graphics work — a place someone could plausibly do something.

The bar is a person who has used XFCE or a minimal GNOME sitting down and
finding everything where they expect, without being told what to click.

**Freezes:** the widget toolkit, the application launch protocol, the
clipboard, the file dialog.

**Build:**

| # | Step |
|---|------|
| 1 | a widget toolkit: buttons, labels, text fields, lists, scrollbars, menus |
| 2 | a panel — open windows, a clock, a launcher |
| 3 | a launcher that lists **what is on the disk**, not a compiled-in menu |
| 4 | right-click context menus, and dialogs that are windows like any other |
| 5 | a file manager: browse, open, rename, delete, create a directory |
| 6 | a text editor that opens and saves real files |
| 7 | a settings program that changes something and makes it stick |
| 8 | wallpaper, icons, a cursor that changes shape over what it is on |
| 9 | a clipboard, so the applications can pass text between them |

**Demo:** open the file manager, find a file, open it in the editor, change it,
save it, see the change in a terminal in another window.

**Exit criteria:**
- **the launcher shows a program that was added to the disk after the desktop
  was built** — the same test E4 used for the kernel, and the sharpest one
  there is for whether this is a system or a set piece
- someone familiar with a small Linux desktop can use it without instruction
- every application is an ordinary program: nothing the desktop offers exists
  because the window system special-cases it
- the terminal, the file manager and the editor agree about the filesystem,
  because there is only one
- nothing is arranged for a screenshot

**Dominant risk:** this is the epoch where a demonstration is easiest to
mistake for a system. A desktop that opens two applications the author chose,
showing files the author placed, is a screenshot. The launcher criterion above
exists to make that failure impossible to pass.

**What it turned out to rest on**, none of which was in the plan:

- **Text had to come from somewhere.** The console draws through an atlas
  rendered in two fixed colours, which cannot serve a program that wants its
  own, and a desktop wants several. `TEXT` draws from the font itself: a
  rectangle per lit font pixel, thirty-five a character against one. The font
  stays a system resource, because handing every program a rasteriser and an
  atlas costs pages apiece to say the same thing and lets two windows disagree
  about what a letter looks like.
- **A dialog is a program.** `ask` puts up a window with two buttons and exits
  0 or 1; the file manager runs it and reads the status, the way a shell script
  would. The alternative was a toolkit with opinions about modality, and every
  program that wants to ask something carrying the code for windows it does not
  otherwise need.
- **`cp` could not copy a program.** There was no way to set a permission, so
  the copy of a program was a file that would not run -- which meant the system
  could not add a program to itself, which meant the launcher criterion could
  only be met from outside. `MODE` is one call and it is what makes that
  criterion answerable from inside the machine.
- **`/` could not be opened.** Every path reached its parent and then its last
  component; the root has no parent, so the one path that names it failed. `ls`
  worked because it was always given `.`.
- **The loader mapped the image but copied whole sectors.** A program whose
  length finished near a page boundary had its last sector written past the
  last mapped page, and the short copy was blamed on whoever called `spawn` --
  so opening the file manager killed the shell. The detector added a week
  earlier is what turned that into a sentence instead of a mystery.
- **Digits are not division.** `/` rounds to nearest and `%` is centred, so
  25 / 10 is 3 and 25 % 10 is -5: the launcher's first attempt at a count said
  "3+ programs". Every place that takes a number apart has to use the floor
  versions, and the runtime carries them for exactly this reason.
- **Counting things is a bad test.** Three cases asserted how many programs
  were on the disk and broke every time one was added, which says nothing about
  whether the launcher works. They assert the first few rows now -- which is
  also why the launcher sorts, since the order a directory holds files in is an
  order only the disk knows.

- **There was nothing to wait on.** `EVENT` answers straight away and says
  "nothing" if there is nothing, which is the right shape for a program with
  other work to do and the wrong shape for every program written against it:
  they asked, found nothing, yielded, and asked again. A yield with one process
  runnable returns immediately, so each of them spent every instruction the
  machine had discovering that nothing had happened -- 478,000 a frame, the
  whole budget, per window. Two windows open and the compositor got what was
  left, which is why redrawing looked slow and a backlog of events looked like
  a window redrawing without end. `WAIT_EVENT` blocks until something happens
  or a deadline passes; the same dialog now costs 13,000 a frame.

  Found by watching it, not by testing it. A screen case can now say how many
  instructions a frame it is allowed to use, and one does -- because a program
  that answers correctly while burning a processor passes every test that only
  looks at what is on the screen.

- **Drawing the whole window is drawing too much.** The toolkit blanked the
  window and drew every widget for every change, and the comment above it said
  that was cheap because the compositor only puts a window on the screen once.
  It does not: the timer flushes the screen as well, so a repaint that starts
  by erasing has a moment in it where the window is empty, and that moment
  reaches the screen. Choosing a row in a list flickered the whole window for
  that reason. It draws the two rows that changed now, and a widget is only
  repainted if it actually looks different -- a list does not look pressed, so
  pressing one costs nothing to draw. Ten selections: 47,800 instructions a
  frame before, 15,900 after, which is what the window costs untouched.

- **The screen cases opened windows on a real desktop.** A key pressed for
  another window, or a pointer passing over one of them, went into the guest --
  so the same suite gave twenty-three passes one minute and seven failures the
  next, with a stray space in the middle of a typed command. A run driven by
  `--frames` is a script now, and ignores real input for the whole of it. This
  had been true since E8 and looked like ordinary flakiness, which is what
  makes it worth writing down: a test that fails for reasons nobody can see
  teaches people to re-run it.

- **A held button is not a drag, and a repaint is not free.** The compositor
  sent an event every time it looked at the mouse, whether or not it had moved,
  and the toolkit repainted the whole window for every event it received. Both
  now ask whether anything actually changed.

**What it took a second pass to get right.** The first version of this was
marked finished with the desktop as a program you had to know to start, and the
note here said the rebasing it would cost belonged to E11. That was the wrong
call, and looking at a screenshot of it settled the matter: the panel was an
ordinary window in the cascade, so the first terminal anybody opened covered it
up, and every window piled into the top-left corner of an otherwise empty
screen. It did not read as a desktop because it was not one.

- **A window can be fastened to an edge.** `DOCK` -- see spec/windows.toml --
  gives a window an edge, puts it in front, and keeps the keyboard away from it.
  Ordinary windows are then laid out in what is left. It is not a special kind
  of program: any program may ask, and what makes the panel a panel is that
  call rather than who is making it.
- **The kernel starts the session on a screen.** It knows there is one; the
  shell does not. What it starts is an ordinary program, and if that program is
  missing the machine still comes up with a shell in a window, which is what a
  session failing should look like.
- **Idling stopped the clock.** Time advances a fixed amount per instruction --
  deliberately, because that is what makes a run reproducible -- so a machine
  with nothing to do stopped time, and a panel that asked to be woken in a
  quarter of a second waited for as many instructions as a quarter second would
  have taken. The clock never moved and the taskbar never noticed a window
  opening. A front end that waits now says how long it waited; determinism
  survives because what is charged is a fixed amount per idle turn.
- **Closing a window handed the keyboard to the taskbar.** Focus went to the
  topmost remaining window, and after docking the topmost is the panel. It goes
  to the topmost that is not a dock.
- **A screen case says which window it reads, not which pixels.** The layout
  moved twice and each move meant rewriting coordinates in twenty places. The
  rule lives in `do.py` now, and cases say `window = 2`.

**A third pass, on how it looks and whether it can be used.** Reported as
"everything is ugly, nothing is usable, nothing is intuitive", which was fair,
and looking at it settled every part of it:

- **The title on a window frame was copied out of the console's atlas**, which
  is rendered in the console's two colours -- so a title was a slab of console
  pasted on the title bar, white on black inside a blue frame. It is lettered
  on now, in a colour, with room at the left. The close box was a blank square;
  it is a cross.
- **A name in a list said nothing about what it was.** A folder, a program and
  an ordinary file were three identical rows of text. There are icons now --
  eight rows of eight, drawn the way the font is -- and the file manager and
  the launcher say which is which.
- **Labels were drawn outside the things they belong to.** "new directory" was
  written on a button somebody had guessed 140 pixels wide, and spilled out of
  both ends. A button can size itself to its label, nothing is drawn past the
  edge of what it belongs to, and the gaps are a constant rather than a number
  chosen in the moment.
- **The palette was picked one colour at a time**, and the focused frame was
  the same blue as a selected row, so a window with something chosen in it had
  two things shouting equally.

**What it still leaves behind**, and this is later epochs' by the roadmap's own
words: networking, and more applications than a desktop needs to be called one
-- an image viewer, more than one setting to change. What is here is a taskbar, a launcher that reads the disk, a file
manager, an editor, settings that stick, and dialogs. That is a small desktop,
not a full one.

---

## E11 — Somewhere for programs to come from

**Goal:** the answer to "did this come with the system?" lives on the disk, and
adding a program does not mean editing the build.

Small, and in front of the network on purpose: fetching a program is not worth
building until there is somewhere to put one.

- `/system` is the build's and is replaced wholesale on every boot — the same
  reasoning that already applied to the kernel, and for the same reason: a
  program kept on a disk is last week's program. `/apps` is never touched by a
  rebuild.
- The search path is `.`, `/apps`, `/system`, written down in
  `spec/filesystem.toml` because the kernel, the shell, the launcher and the
  installer all have to agree about it. Added before system, so replacing one
  of ours is done by installing a program with the same name and nothing else.
- From inside the machine, installing is `cp /system/echo /apps/greet`. From
  the host, `do.py install`, which also lists and removes.
- The launcher reads both directories in the kernel's order and marks them
  apart.

---

## E12 — The network

**Goal:** two machines on one segment, and everything above a frame written in
guest code.

The rule that shapes the whole epoch is `CLAUDE.md`'s: *never fake the
machine's work on the host*. A host TCP stack behind an MMIO address would have
been a fortnight's less work and would have proved nothing. So the hardware
carries frames and has never heard of an address, a checksum or a connection —
all of which are in `sw/kernel/net.t27`, in the guest, where they are real.

**Done:**

- A link device on slot 10 (`spec/devices.toml`): a frame in, a frame out, an
  MTU, an address, and a count of what it lost. It is a shared segment, so a
  machine that does not want a frame drops it itself.
- A wire made of sockets. `--net <port> --net-peer <host:port>` on either front
  end; a peer may be on another computer, because a segment whose machines must
  all be on one computer is an arrangement of processes, not a network.
- `spec/network.toml` — what is in a frame. The only contract in this project
  whose two parties are different machines, which may be running builds from
  different days.
- Sockets as descriptors: `NET_OPEN` gives one back, `close` closes it, a child
  inherits it. Datagrams have calls of their own because a datagram has a
  sender and `read` would lose it. `NET_RECV` blocks in the kernel like every
  other wait, so a program listening to the network costs nothing.
- `net` from a prompt, `chat` in a window.

**Moving a file**, which is the thing above datagrams that had to exist before
the network was worth having, and is `spec/transfer.toml`:

- Every exchange is one question and one answer, and the *asking* side retries.
  That puts every timeout in one place and leaves the program on the machine --
  the one that must stay small -- as a loop that reads a request and answers
  it. It keeps no timers and cannot tell a retry from a first attempt.
- `share` on the machine, in a window when there is a screen and on the
  terminal when there is not. `t27-copy` on this computer, which is `hw/copy`:
  a machine on the segment that happens to be a native binary. It reads its own
  directories and opens its own files at the far end; this is the other end of
  a conversation, not the host doing the machine's work.
- It is Rust rather than Python because it has to ship. `do.py package` makes
  an archive for somebody with no toolchain, and a machine in that archive can
  now talk to the computer it is running on.
- A repeated write is answered and not written twice, which is the whole of
  what makes the asker's retries safe.
- Tested by sending a real picture up, reading it back, and comparing bytes.

**Left, and named rather than implied:**

- Nothing resolves a name. Machines are numbers.
- No routing: one segment, and every machine on it hears everything.
- Nothing moves a *directory*, only a file at a time.

---

## E13 — Pictures

**Goal:** the machine reads a picture file that every other computer also
reads, and shows it.

The tempting version of this epoch is a picture format of our own: an
afternoon's work, and the machine could then look at pictures it had made and
nothing else. So it is PNG, which means DEFLATE, which means Huffman codes and
back-references written out in guest code.

- `sw/app/view/inflate.t27` — DEFLATE, following the shape of `puff`: a bit at
  a time, no lookup tables. There is no AND, no OR, and `<<` shifts by threes
  because a trit is not a bit, so every shift is a multiply or a floor divide
  and every mask is a `modulo`. It is base two carried out in base three rather
  than pretended.
- `sw/app/view/png.t27` — chunks, the palette, and the five row filters.
  Eight bits a channel and no interlacing; anything else is refused by name
  rather than decoded wrongly.
- `SBRK`, at last. It had been a number in `spec/syscalls.toml` since E4 with
  nothing behind it. A decoder cannot know how much memory it needs until it
  has read the header, and `alloc` now grows instead of printing "out of
  memory" and stopping.
- `IMAGE`: a block of pixels the guest worked out, moved into its surface in
  one call. Every other drawing call says *what* to draw; this one says
  nothing. It exists because a picture is a third of a million pixels and a
  system call each would be a minute a frame — the work is still the guest's,
  only the handover is not.
- The file manager opens a `.png` with the viewer and everything else with the
  editor.
- A screen case that checks pixels rather than text, because a picture has no
  text in it and a case that read the window's title would pass whether or not
  anything had been drawn.

The bug worth remembering: `/` on this machine rounds to *nearest*, so the
length table's `(i - 4) / 4` landed on a half at every fourth code and went
wherever rounding sent it. The picture then decoded to the wrong size rather
than to nonsense, which is a much quieter kind of wrong.

**Left when this was written:** JPEG, which is a discrete cosine transform and
a different epoch. Nothing writes a PNG yet, so `draw` cannot save what it
drew.

**JPEG, afterwards.** The ask was for a viewer that reads PNG *and* JPEG, and
the second half arrived after E14. It is the same shape of job and almost none
of the same work: no filters and no zlib, but Huffman tables the file makes up
as it goes, coefficients in a zigzag, an inverse cosine transform, and three
planes that can each be at a different sampling and have to be stretched back
together. Baseline sequential only -- the one a camera writes -- with 4:4:4,
4:2:2 and 4:2:0, greyscale, and restart markers. Progressive is refused by
name: it is the same coefficients in a different order, and a decoder that half
understood it would show a picture that was half right.

The transform is the straightforward sixty-four multiplications per row and
column rather than a fast one, because it should be checkable against the
formula. What it does have is the shortcut that matters: a row or a column that
is all zeroes above its first term comes out constant, which is most of them in
most pictures, and that alone more than halved the time to show one.

Which decoder runs is decided by what the file starts with, not what it is
called. `sw/pictures/testcard.jpg` is the same test card as the PNG, saved
the way a camera would, and the screen case checks it inside the flat areas
where a JPEG is faithful.

---

## E14 — A file manager, and the toolkit under it

**Goal:** a window somebody who has used Explorer or Finder can work in without
being told how.

The ask was for a proper file manager. Most of the work turned out to be
underneath one: the toolkit had a list you could choose a row in, and no way to
scroll but the keyboard, no second column, no tree, no telling one click from
two, and no menu when you asked for one. That is what made every window here
look like a toy, and it was one widget away from all of them.

**The input that was missing.** The mouse had no wheel — no register, nothing
in the emulator, nothing in an event. Slot 8 has one now, `--mouse` scripts take
a fourth field so a case can scroll, and the right button reaches a program
instead of being swallowed. `TICKS` gives milliseconds, because `NOW` gives
seconds and a second cannot tell one click from two.

**The toolkit.** Still one list widget: a list with none of this set behaves
exactly as it did, which is why the launcher, `tasks` and `chat` gained a
scrollbar and a wheel without being touched. On top of that it can now have a
depth and an open mark a row (a tree), two more columns (details), several
items across (icons), and it reports what happened rather than only that
something did — chosen, opened, asked, dropped, twisted.

**The file manager.** A tree down the left, an editable path and a search box
across the top, the folder filling the rest, in details or icons. One click
chooses, two open, the right button asks, the wheel scrolls, and something
dragged onto a folder moves into it. Copy, cut and paste are on the menu.

- What opens a file is `/system/openwith`, and a copy called `openwith` in the
  root overrides it. Adding a program and making it open a kind of file is a
  line of text, not a rebuild.
- Copying, moving, deleting and making a folder run `cp`, `mv`, `rm` and
  `mkdir` — the programs somebody would have typed. A file manager with its own
  idea of what copying means is a second implementation to keep in step.

**Three things it got wrong first, all reported by somebody using it.**

- The programs it ran -- `cp`, `mv`, `rm`, `mkdir` -- inherited the shell's
  console, so `rm: no such file` appeared in whatever terminal the manager had
  been started from, with no hint of where it came from, while the status line
  said nothing. They now write down a pipe and what they say goes in the status
  line, which is where somebody is looking.
- Rename and new folder took the name from the search box, on the grounds that
  there was already a box. That made one box do two jobs and neither of them
  obviously: typing a new name into the thing that filters the list, and being
  told to in a status line that ran underneath a button. A box now appears when
  a name is wanted. F2 renames and F7 makes a folder, because a manager whose
  only way to make one is a menu is one somebody has to be shown.
- A label drew to the edge of the window whatever was next to it.

**Two bugs worth keeping.** A held-and-moved mouse was falling through into the
press path, so a drag was read as a double click and dragging a file opened it.
And division rounds to *nearest* here, so `(y - top) / cell_h` put a click in
the lower half of a row onto the next row down — which chose `cut` when the
hand was on `copy`. Both were in the toolkit, so both were wrong everywhere at
once.

---

## E15 — A text editor

**Goal:** a program somebody can write a file in, rather than one that
demonstrates that a file can be written.

The old `write` was the second kind. It held one screen of text, opened only
what the command line named, saved with a key nobody was told about, and had no
selection, no clipboard, no scrolling that was not a page at a time, and no
idea what to do with a line longer than the window. Every one of those is
missing the same thing: an editor is not a program that displays text, it is a
program that displays a *view* of text, and none of the view existed.

**Display lines are the whole design.** A document line and a line on the
screen are not the same thing once wrapping is on, so the editor keeps a table
of display lines -- which document line each one shows, and which column of it
starts there -- and rebuilds it when the text or the width changes. The caret,
the selection, the mouse, the scrollbars and page up all work in display lines,
so turning wrapping off changes one flag and nothing else: with it off a
display line is a document line and the page slides sideways instead.

**The dialogs are the file manager.** `write` does not browse the disk. It runs
`files --choose open` or `--choose save`, which is the same file manager with
the same tree and search box, and which puts what was chosen on the clipboard
and stops. Two file browsers in one system are two to keep in step, and the
second one is always the worse. `--choose` cost the manager about thirty lines.

**What the toolkit was still missing.** A list is not enough for a program that
draws its own content: the editor needed a rectangle it could paint itself and
be told about presses, drags, releases and the wheel inside. That is `ui_area`,
and it is what anything that is not a list will want -- a drawing program, a
picture viewer, a plot. The scrollbar drawing came out of the list at the same
time (`ui_bar`), because the editor's two bars would otherwise have been a
third and fourth implementation of a trough with a block in it.

**The mark follows the caret.** Reported later, and worth writing down because
of how it hid: pressing Enter made a new line and then the next character typed
took it away again. A selection here is a mark and a caret with the text
between them, so there is no separate "is anything selected" flag -- and
`split_line` moved the caret to the new line while leaving the mark on the old
one. That is a selection spanning the newline, and the next character replaces
a selection. Enter worked perfectly if you typed nothing afterwards, which is
exactly what a test that types one line does. Delete and backspace had it too.

**Undo, out of four primitives.** Everything that changes the text goes
through exactly four operations -- put a character in, take one out, split a
line, join two -- and each is reversed by another of the four. So the journal
is four kinds of entry, five words each, and undoing is walking it backwards.
Entries carry a group number and one press takes back a whole group, because
undoing a paste a character at a time is not undoing a paste; a run of ordinary
typing is one group too, ending at a space, so `hello world again` goes back to
`hello world ` rather than to `hello world agai`.

Finding it was worth an afternoon on its own, because the same question --
*what else has never been pressed?* -- turned up two more. Nothing had ever
selected text with the mouse and chosen cut or copy: `borrowed text` pastes
what a terminal put on the clipboard, so paste had a case and the other half of
the clipboard had none. And the scripted keyboard could not press home, end or
delete at all -- the front end had no escape sequence for them, so three keys
the editor handles were reachable only by a person with a real keyboard. Both
are fixed, and `cut and put back` drags across three characters, cuts them,
clicks past what is left and pastes.

The battery those came out of found one more thing, in the same family as the
mark: `select all` and `find` leave a selection without ending the run of
characters being typed, so the next character joined the group before it and
one undo took back the replacement *and* what it replaced.

**Drawing is the expensive thing, so an edit draws what it changed.** Typing a
character repainted every row on the page -- twenty lines of glyphs, one pixel
block at a time in the kernel, to make nineteen of them look exactly as they
already did. An edit now repaints the display lines of the document line the
caret is on, plus the row it came from, and the whole page only when the layout
moved under it: a different number of display lines, a scroll sideways or down,
a selection on the screen before or after, or a different document altogether.
On a wrapped paragraph that saves little, because the paragraph really does
reflow; on line-oriented text it is one row drawn instead of twenty.

**A window says what it is showing.** `WINDOW_RENAME` exists because a title
that says `write` while three of them are open is a title that says nothing.
It shows the path, and a `*` while there is something unsaved.

**The bug worth keeping.** The first version declared the document as
`var text[LINES * COLUMNS]` -- 177,147 words, larger than the program image
could hold. Nothing said so: the image was written truncated, and the program
ran off the end of its own code into its own text, which surfaced as an
unexplained trap 427 somewhere unrelated. The document is now asked for with
`alloc` at startup, which is what a variable-sized thing should always have
been, and the image went from 1.37 MB to 304 KB. A build that silently ships
less than it was asked to is worth a check of its own.

**One from the test harness, not the system.** The screen case that pastes
across programs held a key down to pass the time between clicks, and the
editor -- correctly -- closes an open menu when a key arrives. The case had
been failing for the reason the editor was right. Filler keystrokes are not a
way to wait; frames are.

---

## E16 — Making it quick

**Goal:** the machine on a modern computer should feel like a machine, not like
a machine being described.

Somebody watching it said everything was slow -- a list filling, a window
redrawing, a picture appearing -- and asked why, on a computer that can do a
billion things a second. The answer was that the emulator was doing about eight
million guest instructions a second, which is far below what a plain
interpreter manages, and nothing above it could be quick while that was true.

**Where it had gone.** Nothing exotic, and none of it where it looked:

- **Decoding.** Every instruction walked the whole instruction table comparing
  opcodes, then set its operands by *matching on their names as strings*, then
  pulled each field out with a division by a power of three it was handed at
  run time. The table is now indexed by opcode, the fields come out with
  positions known at compile time so each division is a multiply, and decoded
  instructions are kept in a cache keyed by the word itself -- a loop decodes
  its body once. `the_fast_decoder_agrees_with_the_tables` keeps the fast path
  honest: the field positions are written down twice, and a test decodes every
  instruction both ways and compares.
- **Interrupts.** With interrupts enabled the machine asked every device
  whether it was asserting, on every instruction. Now a device says whether a
  tick could have changed its mind, and everything else that could -- a
  register read or written, the host reaching in to push a key -- says so too.
  Worth a third of the speed on its own.
- **Memory.** A word is three trytes and each was translated separately: three
  walks of the TLB and three bounds checks to load one word. One translation
  now serves all three, except for the one word in every 6,561 that straddles a
  page boundary, which still goes the slow way because it must. The page
  instructions are coming from is remembered, so a fetch is usually an array
  read.

Together: **eight million instructions a second to twenty-eight**, with the
same instruction counts to the digit -- which is the check that none of it
changed what the machine does.

With the compiler below doing 48% less work per program, the two multiply:
decoding the test card went from 5.3 seconds to 0.8.

**And the compiler.** The other half of "why is this slow" was underneath all
of it: `tcomp` compiled every expression through the stack. `a + b` was work
out a, push it, work out b, pop a, add -- five instructions of stack traffic
around one add -- and almost every b in this language is a variable, a
constant or a literal, which can be loaded straight into the other register
while a sits where it is. Adding a literal is now one `addi`, multiplying by a
power of three is a `shfi` (which is what a shift *is* here, and `a[i]` is
`a + i * 3`, so that is every array access there has ever been), an argument
that needs no work goes into its own register rather than through the stack,
and a store puts its value in the second register. `raw + y * (stride + 1) * 3`
went from twenty instructions to eight.

Nothing was reordered and no register was allocated: this is peephole work on
one expression at a time, which is why it could be done at all in an afternoon.
A real register allocator is still ahead of it.

Decoding a PNG went from 42.6 million instructions to 22.1 -- **48% of the
work simply not done** -- and every program got smaller with it.

**And what the guest was spending.** Text was drawn from the font, a rectangle
per lit pixel, thirty-five fills a character. The note next to it said that if
this ever stopped being fast enough the answer was "more atlas rows, not a
different contract", and that is what it got: a row of the glyph atlas per ink
colour, rendered once, on a key colour the blitter skips. Paper is one fill
under the whole run, and text with no paper -- an editor's three-coloured line
-- costs nothing extra. Typing into a page of text went from 71 million
instructions to 41.

**The flicker, third time.** Somebody watching a list scroll still saw it
blink, and a measurement caught it: spinning the wheel over a directory, nine
frames in a row showed the well filled and two rows in it. What that took to
fix was understanding what a damage rectangle is *not*.

A rectangle says where a window changed. The compositor then copies whatever is
in the surface **when it runs** -- so a rectangle recorded while the picture was
whole is copied after the program has started the next redraw, and what lands
on the screen is a cleared list. Waiting for the program to say it had finished
did not help either, for the same reason: by the time the tick came round, it
had started again.

So a program's drawing now damages a box of its own, that box crosses to the
compositor's when the program presents, and **the composite happens there and
then** -- inside the call, with the program stopped and its surface known to be
a whole picture. The kernel's own drawing, which is complete when it is made,
still goes up on the tick as before.

Two things came with it. The kernel adds up wheel notches that are still
waiting, because a hand spins a wheel faster than a window redraws and thirty
queued redraws are thirty chances to be caught mid-picture. And `ui_what` was
not being cleared when a wait ran out, so a program that asked "was that a
scroll?" outside the branch that had just handled one saw every timeout as
another notch -- which is its own kind of flicker, and was there all along.

**The flicker, and a fix that was not one.** Compositing already waited for a
tick rather than happening on every draw, and the measurement says that is
enough: a window of thirty-seven files is empty at frame 24 and complete at
frame 25, with no state in between. There is a case for it now.

A window was also marked "being drawn" from its first draw call until its
program said it had finished, so the compositor would skip it. That was written
to fix the flicker and it did not: with it removed the list still arrives in
one frame. What it *did* do was stop a window that draws for a long time from
ever reaching the screen again -- a picture redrawn after scrolling had its
damage skipped every time, because the timer always landed mid-redraw. The
picture viewer's arrow keys and wheel both looked broken for exactly as long as
that mark existed. It is gone: a change with no measured benefit, holding a
real bug.

**Asked again: this is a small picture.** Twelve times faster still meant half
a minute for 950 by 700, on a computer that does a billion things a second.
That was fair, and the answer was in three more places:

- **The step loop asked three devices whether anything had happened, on every
  instruction.** Now a device says when it next wants attention -- a timer
  knows its own deadline -- and is left alone until then, or until the guest
  touches one of its registers. Worth 55% on its own. The clock went the same
  way: time is a fixed amount per instruction, so it is multiplied out when
  somebody asks rather than added up when nobody is.
- **Every local lived in the frame.** There are eight callee-saved registers
  and nothing was using them; the busiest few locals in a function go in them
  now. It costs two instructions a call to save and restore one, so a name has
  to be mentioned four times to earn one -- otherwise a helper called a million
  times gets slower for the sake of tidiness. Slightly *more* instructions,
  a third less time: a load through the MMU is not a register move.
- **The decoder itself was written the way the rest of this repository is
  written**, which is to say clearly: a loop over bytes asking which of five
  filters this row uses, `modulo` called to bring a sum of two bytes under
  256, a function call per bit and two more per symbol. It is now a loop per
  filter, a subtraction instead of a division, a table for the 256 possible
  byte-to-level conversions, and the bit fetch written out inside the Huffman
  loop -- the one place in that file where a call is spelled out instead of
  made, with a comment saying why.

Measured against the morning's build, on the same machine, from the same
command -- the old tree checked out beside the new one and both run:

| | before | after |
|---|---|---|
| 160x120 PNG | 4.9 s, 42.5M instructions | 0.19 s, 9.0M |
| 160x120 JPEG | 7.9 s, 68.5M | 0.70 s, 37.6M |
| 950x700 PNG | **160 s**, 1,352M | **3.8 s**, 229M |
| a loop of arithmetic | 8.7M instructions a second | 86M |

Six times less work, seven times quicker at doing it, and the picture somebody
called small now takes four seconds instead of two and a half minutes.

**A scroll is not a redraw.** The viewer painted its whole window for every
notch of the wheel -- most of a million pixels, copied a row at a time through
a strip in the program's memory, through a system call each, to show a picture
that had moved by forty-eight rows. Two things fixed it. The window now gets
the whole visible block in one call, at a negative x when the picture is wider
than the window, because the drawing call already clips a block that starts off
the left edge and works out what landed. And a scroll copies what the window
already holds and draws only the strip that came in from off the edge, which is
the blitter doing in one operation what the guest was doing in half a million.

That copy needed the blitter to survive its source and destination overlapping,
which is a device change, not a shortcut: a copy now reads backwards when the
destination lies after the source, so it behaves as though the whole source
were taken first. `spec/devices.toml` says so. Twenty notches used to need two
hundred and sixty frames after the spin to catch up; they now finish inside the
forty frames the spin itself takes, and the screen case that measures it is
three hundred and twenty frames shorter.

**What is still slow, and honestly.** The interpreter does 86 million
instructions a second on arithmetic in registers and about 50 on real work,
which is 35 to 60 host cycles an instruction: there is a decode cache, but no
basic-block cache and no compilation, and the MMU is walked in software on a
miss. `tcomp` still has no register allocator worth the name -- it keeps the
busiest few locals in registers and spills the rest, and it never keeps a value
between statements. A 950 by 700 picture takes about six seconds to decode, which is
better than three minutes and is not fast. Scrolling it, at least, is now free.

---

## E17 — Habitability

Never finished, and that's correct. More applications. Better tooling.
Documentation. Self-hosting, *if* you decide you want the machine to feel
alive — see `PROJECT.md` §6; it remains an aesthetic choice, not an
engineering requirement.

---

## E18 — The machine assembles its own programs

Decided rather than planned, and started from the end that has an oracle.

**Why the assembler first.** Self-hosting is three programs — assembler,
compiler, and whatever builds a disk — and only the first of them can be
judged without argument. `tools/tas` and `sw/user/asm` take the same text and
must produce the same trytes; anything else is a bug in one of them, and there
is no third opinion to hide behind. So the test is not "the program it built
runs" — a program that runs differently satisfies that — but `do.py
assembler`, which assembles a source both ways and compares every tryte.

It passes for every program in the system: 335,000 lines of assembly across
thirty-five programs, the largest being the file manager at 19,652 lines and
6.9 seconds. `asm` assembles itself in 3.9 seconds, which is not yet the
bootstrap fixpoint — that needs the compiler — but is the half of it that can
exist today.

**What made it small.** Not the language, which has no records, no local
arrays and no function pointers; the shape of the problem. Three things helped
more than they should have:

- **Two passes over the text, and no list of parsed items.** The host keeps an
  `Item` for every instruction because Python makes that free. The guest reads
  the source twice instead, which costs a second scan and saves the whole data
  structure. A name is an address and a length into the text that is already
  in memory, so the symbol table stores five words a symbol however long its
  name is, and nothing is ever copied.
- **Encoding is addition.** Every format puts its fields in fixed places and
  the fields do not overlap, so the instruction is the sum of each value
  shifted up to where it lives: `opcode << 21` plus `rd << 18` and so on. In
  balanced ternary a negative field is a negative number times a power of
  three — there is no mask, no sign bit, nothing to clear. The host lays out
  twenty-seven trits one at a time and arrives at the same word.
- **`alloc` bumps a pointer and `free` does nothing**, which has been called a
  simplification waiting to be fixed since E4. For a compiler it is the right
  allocator: a batch process that exits does not need its memory back.

**Where the tables come from.** `spec/generate.py` now emits a fifth kind of
output — `sw/user/asm/isa.tasm`, the first generated file in `sw/` — with the
instruction encodings, the register names and all 360 constants spec/ defines.
Assembly rather than the language, because a name has to be an address and an
array initialiser in the language cannot hold one. Guest code spells out no
opcode and no device address, exactly as `CLAUDE.md` requires of the other two
zones.

**Two things it found.** A guest program that writes a program has to check
its writes: the first version filled the disk and wrote a truncated image in
silence, which is the same short-count-nobody-checked shape as the E7 loader
bug. And a `.texe` on a disk is not the `.texe` in `build/` — the header lives
alone in its first sector, so the loader and the boot ROM can read a program a
sector at a time. The assembler pads to match, and the comparison is against
what `mkimage` would have installed rather than against the raw file.

**Then the two things that would have bitten on the first day of the
compiler.**

`asm --flat` writes the image with nothing wrapped round it, starting at
address zero, and that is the boot ROM — the first code to run has nothing to
parse a header with. It needed no origin flag in the end: `rom.tasm` says
`.org ROM_BASE` itself, and whatever the origin skipped comes out as the zeros
in front of it, which is what the host's `to_image` does too. `do.py
assembler` checks the ROM as well as a program now, and the machine's
`rom.bin` is the same 1,998 bytes as the build's.

And **a three-way branch reaches 364 words**, which is a lot of code until you
write the one function that decides what to do with thirty kinds of node.
`tcomp` now measures its own output: where an arm cannot reach, the branch goes
to a `jmp` standing beside it and the jump — eighteen trits — goes the whole
way. Only the arms that need it pay, arms of one branch that share a target
share the jump, and a rewrite moves everything after it so the pass repeats
until it settles.

The fix belongs in the compiler rather than the assembler, and that is the
interesting part. An assembler *can* relax a branch by inserting the jump and
moving everything after it — but there are two assemblers now, and they would
have to do it identically forever. Relaxation is exactly the sort of thing two
implementations drift on. In the compiler there is one of them.

---

## E19 — The machine builds its own compiler

`sw/user/comp` is the compiler, in the language it compiles, running on the
machine. It is the same compiler as `tools/tcomp` and not a different one that
happens to agree: same passes, same peepholes, same register plan, same label
numbering. Where the host uses a dictionary this uses parallel arrays, and
where it recurses over dataclass fields this walks fixed slots, and those were
the only differences allowed.

**The fixpoint.** `do.py selfhost` runs the whole loop on the guest: `comp`
compiles the compiler's own source, `asm` assembles what it wrote, and the
program that comes out is compared with the one the build shipped. 367,416
bytes, identical, in about sixteen seconds and 900 million instructions. That
is the test the assembler could not have on its own, and the reason for
building the compiler second.

Before that, `do.py compiler` compares the *assembly* character for character,
which is where a difference is legible: a compiler that emits `addi a0, a0, 3`
where the other emits `shfi` has one bug, and finding it in a diff of text
takes a minute where finding it in a diff of trytes takes an afternoon. Every
program passes, including the editor -- nine files, 5,300 lines of source,
532,905 characters of assembly, the same to the character.

**What the port cost.** About 2,600 lines, and four kinds of work:

- **The tree.** No records, so a node is a kind, a line, a file and eight
  slots. What mattered was not the shape but the *order*: the register planner
  walks the tree and hands registers out in the order it meets names, so a
  node's children have to be visited in the same order as the host's dataclass
  fields. One `child(node, k)` function, so the three passes that walk a
  function cannot disagree about it.
- **Two answers from one word.** `small_constant` returns a value *and*
  whether there was one; the host returns `None`. A global says which.
- **Labels.** A label is a number and the word in front of it, packed into one
  word, so a loop can keep two of them for `break` and `continue` to find.
- **Growing pools that move.** The branch pass reads the old lines while
  writing new ones, and writing can move the pool they are both in. Everything
  in that pass is an index; the one place that held a pointer across a write
  was the bug that took longest to find.

**And a kernel bug of the usual family.** The command line a program is given
was copied out with a hardcoded 64-word limit while the buffer holding it was
128 -- so `comp` handed nine files silently read four, and then complained that
a function it had never been shown was not defined. The limit is now one
constant, as long as the shell's own line. Twelve files fit; sixty-four
characters did not.

---

## E20 — The machine makes a disk

`sw/user/mkimg` lays out a disk the way `tools/mkimage` does: the kernel in
the sectors before the superblock, the superblock, the table, then the root
directory and everything under it, all out of `spec/filesystem.toml`. `do.py
image` compares the disk the machine writes with the one the host writes from
the same pieces -- 9,565,938 bytes, identical -- and then boots a disk built
from source and runs a program off it.

**Where it writes, and why that needed hardware.** A disk and a disk image are
the same size, so the drive a machine is running from can never hold another
one; there is no room for the file and never was going to be. So the block
device grew a `DRIVE` register and the emulator a second drive, the CLI a
`--blank` to put an empty disk in it, and the kernel two system calls --
`DRIVE_SECTORS` and `DRIVE_WRITE` -- which are raw sectors and no filesystem.
Nothing in the kernel knows what goes on that disk. That is the point: a
program that lays out a disk decides its layout, and a kernel that helped
would be deciding it instead.

It is the same argument as everywhere else in this project. The emulator could
have written the file. Then the machine would not be able to make a disk, and
the tests would say it could.

**The whole toolchain, in one run:**

```
comp src0.t27 src1.t27 echo.tasm
asm echo.tasm urt.tasm echo
mkimg /apps/kernel.texe echo /system/sh
```

Compile, assemble, lay out a disk, and the disk boots and runs what is on it.
The shell it copies is the one it is running -- a program on a disk is a file
like any other.

**And then the disk was too small, which was not a fact about disks.** The
first version of this section said a full rebuild would not fit: the sources,
the assembly of whatever is being built, and every program built so far come to
about thirteen thousand sectors, and a disk was 6,561. That is a number, not a
constraint. It was 3^7 until E10 and 3^8 until now, and each time it was sized
against what happened to be on it rather than against what somebody would want
to do with it.

A disk is 3^9 sectors now -- 19,683, about five million words -- and the two
boundaries in front of the data moved with it: the kernel gets 1,200 sectors
instead of 600 (it is using 427), and the table has room to reach 243 sectors,
which is a disk of 3^10, without anything else moving. A disk that cannot hold
a build of itself is too small, whatever else fits on it.

**`do.py rebuild`.** Every program and the kernel, compiled and assembled on
the machine and laid onto a blank disk: 38 images from 85 files of source,
11.4 billion instructions, about three and a half minutes. What comes out is
byte for byte the disk this build produces -- 28,697,814 bytes -- and it boots.

Two things were wrong on the way, and both are the kind only a strict
comparison finds:

- A command line was cut at 243 characters, because that is what the shell's
  buffer was. `mkimg` handed thirty-seven programs and six files runs to about
  three hundred and fifty, and the name it was cut in the middle of simply
  could not be found. The line is 729 words now, in the shell and in the
  kernel's copy of it.
- Every data file on the built disk came out marked as a program. A permission
  is a *trit* -- +1 yes, -1 no, 0 nobody has said -- and asking whether it was
  not zero turned every refusal into a yes. The disk booted perfectly well;
  the picture of a testcard was executable and nobody would ever have run it.

---

## A paint program, and what it found in the window system

`sw/app/paint`: a pencil and an eraser from one pixel wide to sixty-four, flood
fill, a dropper, twenty colours and a mixer, a selection that can be cut,
copied, pasted, moved and stretched, a canvas resized by dragging its corner or
by typing two numbers, and a crop to the selection. One step of undo, kept as a
whole picture -- a stroke touches an unpredictable set of pixels and copying
half a megaword once is cheaper than working out which. It saves a PNG.

The picture lives in the program's own memory and is copied into the window.
That is not a detail: a window is uncovered, resized and composited by the
kernel, and a program whose only copy of anything is on the screen loses it the
first time somebody drags another window over it.

**What it found.** A mouse that reports where it is *now* loses what happened
while nobody was looking. The paint program redraws for a tenth of a second at
a time, and in that time the button came up and went down again -- so the
kernel, polling once a tick, saw a drag where there had been a release and a
press, and went on dragging something the hand had let go of. The device queues
samples now, as the keyboard queues keys, and the kernel takes them all
(`spec/devices.toml`, the mouse's `NEXT`). Motion merges into motion so a long
drag stays one entry; a press or a release never merges into anything, because
where it happened is part of what happened -- the first version of that merged
a press into the move that followed it, and a drag then began somewhere nobody
had clicked. The window queue does the same thing again on the other side of
the kernel, for the same reason.

Three of the bugs in the program itself were the same shape as ever: a list is
given an array of *addresses* and was handed the text instead, so the first
letter of "undo" was read as a pointer and faulted at address 111; the carried
selection was drawn a pixel at a time, which is twenty thousand system calls
for one drag; and a permission is a trit, so asking whether it was not zero
made every refusal a yes.

**What the second pass found.** Everything a person said about it the first
time was about the parts that were quick to build rather than right: letters on
the tools instead of pictures, four nib sizes instead of a number, three canvas
sizes instead of two fields, undo on F5, and a selection that stopped meaning
anything the moment the tool changed.

- A selection is a region of the picture, not a mode of one tool. It stays
  until it is deselected, and while it is up the pencil, the eraser and the
  fill stop at its edge. That is one clipping rectangle in `b_canvas.t27` and
  it is what the word "selection" means everywhere else.
- Sliders went into the toolkit rather than into the program
  (`sw/wlib/widget.t27`, `KIND_SLIDER`), because the answer to "three versions
  of a size" is a number, and every program that wants one wants the same one.
- Control and a letter now arrive with the key. The keyboard has reported
  which modifiers are held since E5 and nothing passed them on, so every
  program had reached for the function keys instead. The kernel sends them
  with the event; `ui_control()` reads them; `paint` and `write` both answer
  ctrl+z, ctrl+x, ctrl+c, ctrl+v, ctrl+a and ctrl+s.
- A wide nib was slow because a stroke stamped one at every pixel of the line
  and asked, per pixel, whether that pixel was allowed. It stamps every four
  pixels now and clips the square once. Fifty times less work for the same
  picture.

**And a compiler bug, found by looking at the screen.** A layout constant came
out a hundred pixels along from where it was written. `const MIX_X = PAL_X +
PAL_COLS * SWATCH + 14` folded strictly left to right in `constant_expression`
-- `(6 + 10) * 18 + 14` -- while the same expression in a function respected
precedence. Two readings of one expression, in a compiler that has parsed a
million trytes of its own source without either of them mattering. Fixed in
both compilers, `tools/tcomp` and `sw/user/comp`, which is what the self-hosting
oracles are for: the guest and the host have to agree about the new answer as
exactly as they agreed about the old wrong one.

Scripting the front end grew two things while testing this: a key can be typed
with control held (the byte a terminal sends), and a NUL in the typed stream
waits a frame. Without the wait there was no way to script opening a menu and
clicking in it -- the next key closed the menu first.

---

## The internet, and a browser for it

`gem gemini://geminiprotocol.net/` prints the page. Everything above "put
these bytes on the wire" is the machine's: the DNS query it wrote, the TLS 1.3
handshake it performed, the ChaCha20-Poly1305 records it sealed and opened,
the certificate it remembered, and the `text/gemini` it rendered into a window
with links you can click.

**Where the line went.** The link in slot 10 is a segment between machines and
carries frames. Reaching a computer that is not on that segment wanted
something else, so slot 11 is a modem: dial an address and a port, send bytes,
take bytes, hang up. It knows nothing above that -- not a name, not a
connection above one at a time, not a protocol, not a certificate. The
alternative was a device that spoke TLS and handed the guest plaintext, which
is the host doing the system's job and would have left the guest with the
boring half.

Slot 12 is an entropy source. A machine that gives the same answers every run
cannot generate a secret, and `--seed` makes it repeatable for a test.

**The cryptography** is `sw/clib`: SHA-256, HMAC, HKDF, ChaCha20-Poly1305 and
X25519, checked against the vectors in RFCs 4231, 5869, 7748 and 8439 by a
conformance case that prints hex rather than a verdict. All of it matched on
the first run, which is not what anybody expected of bit-twiddling on a
machine with no bits.

Making it fast enough was the other half of the work, and every win was in the
guest:

- A key exchange began at 109 million instructions and is 31. The conditional
  swap in the ladder was calling the bit library four times a limb -- thirty-one
  thousand instructions to exchange two numbers that arithmetic exchanges in a
  hundred and thirty -- and the carry loop was two function calls a limb where
  five instructions do. Squaring counts the products that appear twice once.
- Exclusive-or is a table. The small one is two hundred and fifty-six entries
  of nibble pairs and needs no heap; the big one is every pair of *bytes*, and
  a program whose runtime has room asks for it and gets one lookup instead of
  two and four divisions. That is two and a half times off every page fetched.
- Straight-line code lost to a loop. The same exclusive-or written out four
  times needs a dozen live values, eight registers exist, and the compiler
  has no spilling heuristic worth the name -- so the loop won by six per cent.
  Measured, then written down in the file, because the opposite is what
  everybody would assume.

It costs about seven thousand instructions a byte, so a page is seconds and a
big one is twenty. That is the price of the machine doing it, and the price is
the point.

**Four bugs, none in the arithmetic.** The AEAD fed Poly1305 a short block
where the standard pads to a full one, so every tag was wrong. A guard against
an oversized handshake rejected any handshake spanning two records, which is
every real certificate chain. Servers ask for a client certificate, and a
client without one still has to answer -- an empty Certificate message, or the
reply is "unexpected message" and nothing else. And the keys for after the
handshake come from the transcript up to the *server's* Finished; mine
included the client's own Certificate, so the handshake completed and then
encrypted the first request with keys nobody else had.

Each of those was found by looking rather than guessing: the server's own key
log, a proxy that printed record types and lengths, and a Python TLS server on
this computer that said what it disliked. The failures now carry a reason,
because "cannot reach it" is not an explanation when the wire was fine and the
answer was an alert.

**Trust is the certificate.** There are no authorities here: a capsule is
trusted on sight, remembered by the SHA-256 of what it showed, and refused if
it shows a different one later. CertificateVerify is now checked in guest code
using RSA-PSS/SHA-256 (2048-, 3072-, or 4096-bit rsaEncryption keys with
exponent 65537) or ECDSA P-256/SHA-256. Unsupported keys fail explicitly. Pinning is applied after
proof of private-key ownership; pinning alone never provided that proof.

---

## Cross-cutting rules

- **The conformance suite only grows.** Tests are never deleted, only added.
  It is the accumulated definition of what "correct" means for this machine.
- **Every epoch's demo keeps working forever.** `do.py run sw/hello` should
  still print `Hello, world` during E9. When it stops, something broke that you
  want to know about immediately.
- **Everything stays runnable headless.** Conformance depends on it, and a
  graphical system that cannot be driven from a script cannot be tested.
- **`spec/` versions bump at epoch boundaries.** Inside an epoch, break things
  freely. At the boundary, stamp it and stop.
- **The guest does its own work.** Nothing the finished system must do may be
  faked on the host to make a demo work — see `CLAUDE.md`, *Never fake the
  machine's work on the host*. It is most tempting exactly when the real
  version is hardest.
- **The WASM build stays green once E5 builds it.** Written as a rule from E0
  and never honoured, which is why it now names the epoch that makes it true.

---

## Risk register

Ordered by how much damage each does, worst first. Rewritten at E5: the risks
that dominated the first half were about trusting the machine, and those are
retired. What remains is about building a system rather than a showcase.

1. **Building what the demo needs.** A shell that handles the commands in the
   script; a filesystem that holds the files the demo opens; a desktop that
   launches the two applications the author chose. It looks finished and
   collapses the moment anyone does something unplanned. → E6 and E10 both have
   exit criteria about *unrehearsed* use, and E10's launcher must show a program
   added after the desktop was built.

   **This one landed.** E6 built a filesystem with one directory, no paths, no
   append and no rename — exactly the files its own demo opened — and froze the
   format around them. It passed every exit criterion in its section. E7 is the
   cost of that, and the lesson is that "unrehearsed use" has to be applied to
   the *format* as well as to the demo: not "does the script work" but "what is
   the next thing anyone will ask of this, and can it be said at all?"
2. **Graphical mode as a bolt-on.** If the console is not an abstraction before
   the framebuffer exists, E8 becomes a second implementation of everything and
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

**Closed at E10, after nine epochs.** Some guest code misbehaved depending on
where it landed in the image. It was one word.

A page is centred on its address, so it starts at a multiple of 19,683 less
9,841 -- and 9,841 is not a multiple of three. Word boundaries and page
boundaries therefore never line up: **in every page there is exactly one word
whose last tryte belongs to the next page.** The hardware handles it, because
it translates each tryte of a word separately. `words_left_in_page` counted
that word as fitting, so the kernel translated once and then moved whole words
through the result, and the last tryte landed in whatever frame happened to
follow physically.

Which is why it hid for so long. Inside a program's data the frames *are*
consecutive -- the allocator hands them out in order -- so the wrong
arithmetic gives the right answer. The one place it does not is a program's
first page boundary, where `load` allocates page tables between the first data
page and the second. So exactly one word of every program image was corrupt,
and what broke depended on which instruction landed there. In the shell it was
`stw a0, fp, -3` in `replace_line`, which became a NOP: the first parameter was
never saved, so `buffer` read back as whatever the stack held, and recalling a
line from the history dereferenced zero.

What actually found it, in order: making a bad address fatal instead of a
short count nobody checked; printing the instruction that faulted as well as
the address it wanted, and turning that into a source line with `build/*.tline`;
walking the frame chain to see which argument arrived wrong; and `--trace-from`,
which prints a window of instructions without the gigabytes that precede it.
The trace showed a `nop` where the assembly said `stw`, and after that it was
arithmetic.

`sw/user/seam` is the regression test, and it fails on the old kernel. It
compares a program's loaded code against the file it came from, because a
buffer cannot catch this -- only the first boundary of an image has a
discontinuity across it.

The earlier note here said a `tcomp` test that runs what it compiles would have
caught this sooner. It would not: the fault was never in the compiler, and the
emitted code was correct all along. Believing otherwise cost most of the time
spent looking, because it aimed the search at the one part of the system that
was working. The thing that would have caught it is the thing that eventually
did -- a kernel that says something when a copy it was asked to make did not
happen -- and that now exists.

---

## What happens next

The desktop, network stack, and self-hosting toolchain are implemented. The
latest completed milestone is [DEPENDABILITY.md](DEPENDABILITY.md): application
authority, resource isolation, storage failures, system rollback/rescue and ABI evolution.
The epoch notes above and [RELIABILITY.md](RELIABILITY.md) remain the development
history.

## Guest workstation milestone

The completed guest development milestone and acceptance tests are tracked in
[WORKSTATION.md](WORKSTATION.md); guest usage and application contracts are in
[APPLICATIONS.md](APPLICATIONS.md). Reliability history remains in RELIABILITY.md.

## Terminal maturity milestone

The three-stage terminal implementation is tracked in
[TERMINAL_MATURITY.md](TERMINAL_MATURITY.md). It adds checked command contracts,
text pipelines, full-screen terminal editing, directory/backup workflows and
shell automation. [TERMINAL.md](TERMINAL.md) documents the implemented commands,
syntax and limits. The application contract is now ABI 1.6.
