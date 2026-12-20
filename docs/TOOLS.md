# The tools on this computer

`docs/USING.md` is the system from inside — the shell, the programs, the keys. This is the other side of the glass: the task runner that builds it, the emulator that runs it, the debugger, and how to hand the whole thing to somebody who has none of this repository.

Three native binaries do everything the machine needs. Python builds the disk and gets out of the way before the first instruction executes.

| | |
|---|---|
| `t27` | the machine, on this terminal |
| `t27-gui` | the machine, with a screen, a keyboard and a mouse |
| `t27-copy` | files, to and from a running machine over the network |
| `do.py` | a task runner that builds all of the above and the disk they take |

Built binaries land in `build/rust/release/` (and `build/rust/debug/`, which `do.py run` and `do.py gui` use). Nothing is ever written beside its source.

---

## 1. What you need

A Rust toolchain supporting edition 2024, and Python 3.10 or newer to run
`do.py`. Install `pytest` for tests and `Pillow` for images/screenshots; Python
3.10 also needs `tomli`. Full verification additionally needs Node.js and
`rustup target add wasm32-unknown-unknown`. Graphical tests need a desktop or
an Xvfb display on Linux. The first emulator build downloads Cargo dependencies.

Inside this checkout `do.py` insists on one of two named conda environments, because every interpreter on that machine belongs to a conda install and picking the wrong one is a real mistake. On a computer with no conda, any Python 3.10 or newer will do and nothing complains.

---

## 2. `do.py`

`python do.py` with no arguments lists every command with its first line of help. A command appears only when an epoch needs one, so this list grows; below is all of it today, grouped by what the commands are for.

### Building and running

| | |
|---|---|
| `do.py asm <program>` | compile and assemble one program, or the whole system from `sw/kernel` |
| `do.py run <program>` | build it and boot it on this terminal, from a fresh image every time |
| `do.py gui <program>` | the same, in a window |
| `do.py boot` | the whole system, on this terminal, with a disk that keeps your files |
| `do.py boot --screen` | the same system in a window |
| `do.py boot --fresh` | throw that disk away and start from the built one |

`<program>` is a directory of sources or a single file: `do.py run sw/hello`, `do.py asm sw/app/paint`. Building `sw/kernel` builds an operating system — the kernel plus every program under `sw/user` and `sw/app`, laid out on a disk by `tools/mkimage`.

`run` and `gui` start a freshly built image every time, which is what a test wants. `boot` keeps one disk in the drive (`build/disk.timg`) and writes it back when the machine stops, so a file written in one session is there in the next. The kernel and the programs on that disk are *not* kept: they are reinstalled from the build on every boot, because a disk quietly running last week's kernel is how a fixed bug came back.

### Checking it

| | |
|---|---|
| `do.py test fast` | generated specifications and Rust/Python unit tests |
| `do.py test integration` | fast checks plus conformance, screen, network, guest reliability, RSA/P-256 vectors, independent compiler semantics, guest workstation/recovery, power interruption, assembler/compiler comparison, and image tests |
| `do.py test full` / `do.py test` | integration plus WASM execution, compiler self-hosting, and strict full-system reproduction |
| `do.py soak` | one host-wall-hour of mixed workloads, guest development, editor latency and reboot checks; fixed source hash and JSON report |
| `do.py conformance` | guest programs, compared against their expected output exactly |
| `do.py screen` | graphical cases, read back off the pixels by matching each cell against a glyph |
| `do.py network` | two machines on one segment, and what each of them said |
| `do.py fuzz [rounds] [seed]` | the differential fuzzer: the generated decoder against the fast one |
| `do.py check` | are the generated tables still what `spec/` says — what CI runs |
| `do.py gen` | regenerate them |

### The machine checking itself

| | |
|---|---|
| `do.py assembler [program]` | assemble a program on the machine, compare every tryte with the host's |
| `do.py compiler [program]` | compile one on the machine, compare every character of the assembly |
| `do.py selfhost` | the machine compiles and assembles its own compiler; the result must be the program it was given |
| `do.py image` | the machine lays out a disk, compared byte for byte with `mkimage`'s, and then booted |
| `do.py rebuild` | every program and the kernel, rebuilt on the guest onto a blank disk, which is then booted and used |

`rebuild` takes minutes. It constructs a fresh host reference, builds the system
on the guest from source, requires byte-for-byte disk equality, and boots the
result. It is mandatory in `test full`; smaller groups print what was not
requested. A missing Node executable fails the WASM check rather than silently
omitting execution. CI runs Windows/Linux unit checks, Linux integration checks,
and weekly or manually requested full verification.

### Files, pictures and packages

| | |
|---|---|
| `do.py install <program\|file>` | put something on the disk `boot` keeps, without rebuilding |
| `do.py install --list` / `--remove <name>` | what has been added, and taking it out again |
| `do.py copy <from> <to>` | move a file to or from a running machine (§6) |
| `do.py shots [name]` | take the screenshots in `README.md` again |
| `do.py package` | one directory with everything needed to run T27 and nothing else (§7) |
| `do.py wasm` | build for WebAssembly, check it under node, lay out a page |
| `do.py clean` | remove `build/` |

`install` writes to `/apps`, which no build touches; everything the build produces lives in `/system`, which is replaced wholesale on every boot. That is the whole difference between a program that came with the system and one somebody added, and the disk records it rather than a list anybody maintains.

---

## 3. `t27` — the machine on a terminal

```
t27 --rom rom.bin --disk disk.timg
```

The ROM is loaded at address 0 and started there; it finds the kernel on the disk and boots it. Everything the guest writes to its console comes out on stdout, and what you type goes in.

| | |
|---|---|
| `--rom <file>` | boot ROM, loaded at address 0 and started there |
| `--disk <file>` | the `.timg` in the block device |
| `--disk-out <file>` | persist the disk on guest sync and shutdown using atomic replacement |
| `--blank <sectors>` | put a blank disk in the second drive |
| `--blank-out <file>` | persist the second drive using atomic replacement |
| `--load <file>` | a flat image at 0, started there, with no ROM |
| `--time <seconds\|now>` | what the clock starts at (default: the epoch) |
| `--ram <trytes>` | RAM size (default 3^16 = 43,046,721) |
| `--max-steps <n>` | give up after n instructions (default 10,000,000; `0` for no limit) |
| `--stats` | instruction count and final registers, to stderr |
| `--coverage` | which instructions ran, and which never did |
| `--trace` / `--trace-from <n>` | every instruction as it runs, to stderr, optionally only from step n |
| `--symbols <file>` / `--lines <file>` | the `.tsym` and `.tline` a build writes, so traces name things |
| `--snapshot <file>` / `--restore <file>` | write the whole machine out when it stops; start from one |
| `--debug` | stop at the first instruction and take commands (§5) |
| `--history <n>` | instructions to remember, for the debugger's `back` (default 200,000) |
| `--net <port>`, `--net-peer <where>`, `--net-address <n>` | the link between machines (§6) |
| `--seed <n>` | use deterministic test randomness; unsuitable for real TLS connections |

Run `tools/bench_codegen.py` with the project interpreter to measure the
kernel and all installed programs. Pass directories such as `sw/user/comp`
and `sw/app/view` to measure just those targets. Each run creates an isolated
`build/codegen_*/codegen.json` with executable sizes, compilation and assembly
times, instruction counts by opcode and source, and temporary pushes
(`stw a0, sp, 0` in generated code). The repeated source count sums the
instructions attributed to each file beyond its largest single copy.
The [static linking study](STATIC_LINKING.md) explains the `linkage`
comparison, including which repeated functions match after relocation.
These counts describe potential build reuse. A static executable still
contains the runtime functions it calls.
Each host compiler worker keeps up to 16 parsed files of at most 65,536
characters each. A hit requires identical text and filename and the same
results for every lookup of an incoming constant, record or type binding.
Each cached tree also keeps the frame size, local count and eligible
register candidates with their use counts for each function. A new parse
discards that analysis. The compiler replays declarations, checks calls
and constants, and emits instructions and debug records in the current
unit. The cache lasts only for the life of the worker.

The `source_times` entries split parsing (including tokenization) and
function generation by source. A repeat visit is any compilation of the
same path after the first in this run. Each unit can have different names
and constants in scope, so repeated time is an upper bound on potential
savings. Timings exclude branch relaxation and assembly from both phases.

The `data` section measures generated globals and literal pools in trytes.
The unreferenced count checks direct instruction operands only. Inspect
assembly and indirect uses before treating storage as removable.

The `runtime` section counts functions in `sw/ulib` and `sw/wlib`. Starting
from all non-library code and data, it follows operands that name library
functions, including transitively referenced helpers. The unreferenced count
is an estimate. Computed targets and expressions can hide references, and
even an unreachable application routine contributes its references. No code
is removed by this analysis.

Use `--coverage` on a guest workload to count instructions actually executed.
The graphical frontend includes per-opcode counts in `--stats`. The
`graphics` entries from `tools/bench_boot.py --workloads` save these as
`opcodes`. Their sum can be below the step count because a step may
handle an interrupt or fault before reaching a decoded instruction.

For an instrumented terminal build, run
`cargo build --release -p t27-cli --features profile` from `hw/` and invoke
the resulting `t27` directly with `--stats`. It reports successful instruction
fetches, code page hits, decode misses, TLB hits and misses, and interrupt
checks and rescans. Every 1,009th fetched PC contributes a sample. The
report lists the 20 busiest sampled addresses and counts samples dropped
after 32,768 distinct sites. Supply `--symbols` for kernel labels. User PCs
are grouped by page table root, which may be reused during a long run.
Counters belong to the host and continue across snapshot restores. Use
the default build for timing comparisons.

Run `tools/bench_view.py` with the project interpreter to profile the
picture wheel test. It builds the GUI with the same sampling feature in
`build/rust-view-profile/` and writes the disk, screenshots, raw samples
and `view.json` in a fresh `build/view_*/` directory. The report groups
samples by View function and kernel function or assembly label. Samples
count work at the current PC and exclude callees. The script identifies
View by samples in both the inflater and the scaled drawing loop. It stops
if the page table is ambiguous or samples were dropped.

Both runs open the same PNG, click 1:1 and run for the same number of
frames. The control omits wheel events. The difference in total guest
instructions estimates the extra work of scrolling, including scheduling
and repainting. Each screenshot checks the expected image boundary.

Run `tests/reliability/responsiveness.py --runs 6 --stagger` to vary key
timing during background checks and writes. The `injections` array in
`latency-result.json` pairs each guest delay with the execution mode and
program counter at key injection. Kernel samples also include a symbol.
This identifies work in progress when the key arrived. It does not attribute
the whole delay to that symbol.

Each key has three emulated timings from injection.

- `present_ms` ends at the first successful native presentation matching the
  final character cell. A deferred checkpoint can finish after this.
- `handler_return_ms` ends when Write returns from its production key handler.
  The fixture labels the return address without adding instructions. The GUI
  option `--trace-user-pc <pc>` logs guest nanoseconds and the page table root
  on arrival. Exactly one address space must match all 26 key intervals.
- `delay_ms` uses the subsequent `SYS_TICKS` sample, rounded down to whole
  milliseconds. This can appear earlier than the return. The existing
  `completion` summary retains this measurement for comparison.

`first_present_ms` and `first_handler_return_ms` summarize the initial key
across runs. The first presentation after that key must already contain the
character. `sustained_ms` summarizes C through Z, excluding worker launch
and the first key after launch. `host_present_ms` measures real elapsed
time, including host disk waits and tracing overhead.

Run `tools/bench_write.py` to compare opening the same document with
and without typing 54 characters. Both sessions run for the same frame
count and check the visible text. `build/write_*/write.json` records
instruction totals and per-function samples for the kernel and Write.
The difference includes editing, repainting and any extra scheduling.
The push counts sample the store in the compiler's temporary stack
push sequence. They exclude frame allocation and register saves.
Small sample differences can be noise. The script requires exactly one
user page table with samples in both buffer initialization functions.

Use `tools/bench_write.py --repaint` to measure 12 Select All and Right
Arrow cycles after warming the selection and normal glyphs. Both runs
end with the same caret position. The benchmark compares the complete
screenshots and reports the extra instructions for all 12 cycles.

Native runs use operating-system randomness by default. The raw WASM interface
has no system entropy source and refuses entropy reads unless explicitly seeded.
Snapshot format 2 records this mode; older snapshots are rejected. ISA 2.1 also
moves argument storage below the program entry so large programs cannot overlap it.

**`--max-steps` will stop a long run.** Ten million instructions is a fraction of a second of guest time and plenty for a test; a session somebody sits in front of wants `--max-steps 0`. `do.py boot` passes that already, `do.py run` does not — anything after `--` on a `do.py run` or `do.py gui` line goes to the emulator, so `do.py run sw/hello -- --max-steps 0 --trace` is how those flags are reached without leaving the task runner.

The exit status is the guest's own, clamped to 0–255: a program that calls `exit(2)` makes `t27` exit 2.

A trace names what it can and shows what changed:

```
       1 rom._start         ldi s0, 270                s0 = 270 (0t+0+000)
       2 rom._start+3       ldi t0, 0
       7 rom._start+18      ldw t1, s0, 0              t1 = 21309111129 (0t+-00+0000+-0--0000+00+0)
      11 rom._start+30      br3 t3, +23, +0, +23
```

---

## 4. `t27-gui` — the machine with a screen

```
t27-gui --rom rom.bin --disk disk.timg --disk-out disk.timg
```

A window, 1280 by 720, with the guest's framebuffer in it. The keyboard and mouse go to the guest. Normal graphical boot opens the desktop; Ctrl+Alt+T opens Terminal and Alt+Space opens Applications. Rescue boot retains a direct shell. It takes the same ROM, disk, RAM, time, snapshot-restore and network options as `t27`, and these of its own:

| | |
|---|---|
| `--steps <n>` | instructions between frames (default 500,000) |
| `--frames <n>` | quit after this many turns of the loop |
| `--screenshot <file>` | write the last presented frame as a PPM and quit |
| `--mouse <script>` | drive the pointer: `x,y,buttons[,wheel];...`, one step a frame, buttons `l`, `m`, `r` or `-` |
| `--stats` | instructions and frames, to stderr |

On Windows, set `T27_START_MINIMIZED=1` in a test runner's environment
to start T27 minimized without taking focus. A runner can still request
screenshots and disk output. The window can be restored from the taskbar.
The default launch stays visible. The Windows front end uses
[ShowWindow](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-showwindow)
with `SW_SHOWMINNOACTIVE` for this mode.

**Scripting it.** With `--frames`, the run is fixed-length and reproducible: real keys and the real pointer are ignored, `--mouse` moves the pointer one step a frame, and whatever is on the standard input is typed one key a frame — control and a letter as the byte a terminal sends (26 is ctrl+z), and a NUL to wait a frame without typing anything. That is how `tests/screen` and `do.py shots` work, and `tools/screenshots.py` is a readable example of building such a script.

There is no `--snapshot` here: the window can restore a snapshot but not take one. Take it with `t27`.

---

## 5. The debugger

`t27 --debug` stops before the first instruction and prompts. Give it `--symbols` and `--lines` from the build and it names functions and source lines:

```
$ t27 --rom build/rom.bin --disk build/hello.timg \
      --symbols build/hello.tsym --lines build/hello.tline --debug
T27 2.0.0 debugger. `help` for commands.
  rom._start  (0)  rom.tasm:14
(t27) break puts
  breakpoint 0 at 19767
(t27) run
  breakpoint 0 at puts  (19767)  rt.t27:22  (step 403)
-> puts               addi sp, sp, -6
(t27) reg a0
  a0               20517   0t+00+0++0-0
```

| | |
|---|---|
| `run` | start, or continue after a stop |
| `step [n]`, `back [n]` | forward, or **backwards** — the emulator keeps the last `--history` instructions |
| `break <where>`, `delete <n>` | stop when execution reaches there |
| `watch <where> [words]`, `unwatch <n>` | stop when that memory changes |
| `info` | breakpoints and watchpoints |
| `reg [name]`, `sys` | registers, and system registers, in decimal and trits |
| `mem <where> [words]`, `dis [where] [count]` | memory, and disassembly |
| `where`, `labels [prefix]` | current location, and known symbols |
| `quit` | |

`<where>` is a label, `label+offset`, a decimal address, or `0t` notation. A source line works too, when `--lines` was given: `break gcd.t27:26`.

`do.py asm <program>` writes the `.tsym` and `.tline` beside the image in `build/`.

---

## 6. Two machines, and files across the wire

The link is a segment: each machine listens on a port and is told where the others are.

```
t27 --rom rom.bin --disk a.timg --net 9001 --net-peer 9002
t27 --rom rom.bin --disk b.timg --net 9002 --net-peer 9001
```

`--net-address <n>` sets this link's address on the segment; without it, the listening port is used. `do.py network` starts exactly this pair and checks what each machine said; `sw/app/chat` is the program to run on both of them.

**The modem is a different thing.** The link above is a segment between
machines; slot 11 dials a computer that is not on it, and needs no options at
all — the guest asks it for an address and a port, and everything above that
is the guest's own DNS, TLS and protocol code. `gem` and `browse` inside the
machine are what use it (`docs/USING.md`), and the emulator neither knows nor
can be told what they are saying.

**File Transfer GUI:** open File Transfer in the guest launcher, then double-click `transfer.cmd` in the checkout or `t27-transfer.exe` in the package (`do.py transfer` also works). Use **Add files** and **Add folders** to select items in native Windows dialogs, then **Send package**. The Receive tab downloads guest selections to a folder chosen with a native picker. See [File Transfer](FILE_TRANSFER.md) for formats, cancellation and limits. Interactive graphical sessions configure the local link automatically.

`t27-copy` is the command-line client on that segment. Start a machine with `--net 9001 --net-peer 9002`, run `share` on it, and:

```
t27-copy notes.txt t27:/notes.txt        onto the machine
t27-copy t27:/system/testcard.png testcard.png      off it
t27-copy --list t27:/system              what is there
t27-copy --who                           which machines answer
```

`t27:` marks the side that is on the machine. It listens on 9002 and talks to 9001 unless `--port` and `--peer` say otherwise; `--machine <n>` picks one when several answer. `do.py copy` is the same thing for somebody working in the repository, who should not have to know where the build put the binary.

---

## 7. Giving it to somebody else

```
python do.py package
```

writes `build/package/t27/` and a `.zip` beside it. The uncompressed disk is
86,093,442 bytes; archive size depends on its contents:

```
t27-gui.exe          the machine, with a screen
t27.exe              the machine, on a terminal
t27-copy.exe         command-line file and folder transfers
t27-transfer.exe     Windows File Transfer desktop app
rom.bin              the boot ROM
system.timg          the disk: kernel, programs, font, pictures
run.bat / run.sh     what a person double-clicks
README.txt           the above, for somebody who has never seen this
```

The binaries are native, so an archive is for one kind of computer, not all of them. The emulator needs no Python or additional runtime. The Windows transfer UI uses the PowerShell and Windows Forms components included with Windows.

`system.timg` is never written to. The run scripts copy it to `disk.timg` the first time and use that from then on, so what somebody writes survives, and deleting `disk.timg` starts again from a clean system. That is also the whole recipe by hand:

```
copy system.timg disk.timg
t27-gui --rom rom.bin --disk disk.timg --disk-out disk.timg --time now
```

Interactive `t27-gui` defaults to the current host time and advances with real
elapsed time, independently of emulated instruction speed. `--time now` selects
this behavior explicitly. Numeric `--time` epochs remain deterministic; scripted
`--frames` runs default to epoch zero. Restored snapshots retain their saved,
deterministic timeline. The guest panel labels its time UTC and displays the date.
The terminal frontend retains its deterministic, emulated-time clock.

---

## 8. Where things end up

Everything generated goes in `build/` and nothing is written beside its source (`docs/LAYOUT.md` §5). After a full build it holds:

| | |
|---|---|
| `rom.bin` | the boot ROM, flat, loaded at address 0 |
| `<name>.timg` | a disk image: `kernel.timg` is the whole system |
| `<name>.texe` | one program, before it goes on a disk |
| `<name>.gen.tasm` | what the compiler emitted, which is worth reading when a program misbehaves |
| `<name>.tsym`, `<name>.tline` | symbols and source lines, for traces and the debugger |
| `disk.timg` | the disk `do.py boot` keeps between sessions |
| `rust/release/`, `rust/debug/` | the binaries |
| `package/`, `t27-<version>.zip` | what `do.py package` made |

`do.py clean` removes all of it. The generated tables under `hw/` and `tools/` are committed and stay — they are regenerated by `do.py gen` and checked by `do.py check`.

The guest development workflow is documented in [APPLICATIONS.md](APPLICATIONS.md).
ISA 2.3 adds coordinated replacements, inherited environments, job groups and
guest debugging. Hardware contracts include a trap-entry temporary, user
single-stepping and modifiers captured with each queued keyboard event.
Maturity verification also exercises shell syntax/environment, crash reports,
terminal cancellation, editor recovery and safe filesystem repair.

ISA 2.4 adds separately versioned application ABI requirements, boot selectors
and an independent rescue switch. Both native frontends accept `--rescue` to
boot the original kernel/base without entering the selected candidate or
confirmed version. Use an existing backed image directly with the frontend for
guest updates; host install/remove/rebuild operations refuse images with live
boot selectors because repacking would invalidate their sector references.

The CLI's `--block-fault read:N`, `write:N` or `flush:N` injects a single failure
on the Nth matching primary-drive command after the first successful flush.
`persist:N` interrupts incremental persistence before the Nth dirty sector.
An identical write to a clean sector still counts for `write:N` and leaves
the `persist:N` counter unchanged.
`--power-cut` skips the final in-memory image export. All guests use ordered
sector persistence, and every filesystem image must contain the current journal.
See [the journal contract](../spec/journal.md) for the failure unit and recovery.
`--stats` reports physical persisted bytes. The GUI's `--input-trace` reports
scripted key injection times in emulated nanoseconds and host microseconds.
It also records [disk write and sync intervals](INPUT_RESPONSIVENESS.md).

The integration suite also exercises confined desktop applications, actual
multi-file debugging and repair, release upgrades and a complete guest work
session through a confirmed update and host termination. Set `T27_MIXED_CYCLES`
to 1–729 for a different mixed-workload batch size. `do.py soak` runs 27-cycle
batches for at least one wall hour and writes `build/soak-result.json`, with
separate host-wall and emulated-time measurements. Each batch restores its
memory baseline, reboots persisted work, and checks editor redraw latency.

Concurrent test jobs should set distinct `T27_BUILD_TAG` values (single directory
names). Generated assembly and guest disks then live under `build/<tag>/`;
Cargo output remains shared and locked by Cargo. The soak isolates its generated
artifacts automatically. Fixture output is retained alongside those artifacts.


## Platform text and image-building tools

`textconv import input output` decodes an external UTF-8 octet file into native
character words; `textconv export input output` performs the reverse. Both run in
the guest and replace the destination only after complete successful conversion.
`search directory query` recursively streams native documents and prints matching
`path:line` results. A terminal opened with `term /system/search directory query`
keeps the result visible until Enter; closing it cancels the worker.

The guest image builder accepts either `mkimg kernel.texe file...` or
`mkimg kernel.texe --manifest list`. A manifest contains one native pathname per
line, preserving spaces without shell quoting. Paths must fit the image builder's
239-character limit; at most 243 files can be included. The full guest rebuild
uses a manifest so the installed system is not limited by shell command length.

The current platform is ISA 2.6 / application ABI 1.7. The installed SDK adds
record/module/local-array language support, credentialed IPC and descriptor
passing, readiness sets, session/document clients, native pixel transfer and
UTF-8 boundary helpers. See [APPLICATIONS.md](APPLICATIONS.md) and
[LANGUAGE.md](LANGUAGE.md) for contracts and limits.

### Desktop verification

Scripted keys also accept `ESC[code;modifieru`: `code` is a Unicode scalar or a
negative guest key constant; `modifier` is 1 plus Shift=1, Alt=2, Control=4.
For example `ESC[116;7u` is Ctrl+Alt+T. Each complete escape consumes one frame.
`do.desktop_keys` and `do.desktop_mouse` add the shared desktop/Terminal startup
sequence used by existing shell-driven graphical tests.

`gui_core.py` checks guest font, fields and window contracts; `gui_workflows.py`
drives launch/edit/save, close decisions and appearance entirely through the GUI.
`session_graphical.py` checks panel restart and exact restored window geometry.
`gui_desktop.py` covers notifications, task overflow and failed-session recovery.
These fixtures live in `tests/reliability` and run in the integration suite.
Screen fixtures match both fixed-cell text and proportional native glyph coverage.
Cold boot ceilings and steady idle cost are checked separately. README screenshots
are full guest frames regenerated by `do.py shots`, including `desktop` and
`settings`. Font source licenses and regeneration instructions are in
`tools/assets/README.md`.
