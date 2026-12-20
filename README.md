# Prelude

So, this is kind of a continuation of what I've already done once – [brisk](https://github.com/dobrosketchkun/brisk), but now I stepped my game up a little – it's about an OS, not a programming language. But making it on the nose was too boring, so I decided to make it for a theoretical ternary computer.

Again, it was made fully via AI, just with my directions and a lot of capslock.

---

# T27

A computer with no bits in it, and the system that runs on it. Three states to a trit, nine trits to a tryte, twenty-seven trits to a word: balanced ternary all the way down, so a word holds any number from −3812798742493 to +3812798742493, negation costs nothing, and there is no sign bit to forget about.

Everything in the pictures below was written for this machine — the emulator, the assembler, the compiler, the kernel, the window system and the programs. The machine now builds all of it itself.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/files.png" alt="The file manager showing /system"><br> <sub><b>The file manager.</b> History, bookmarks, multiple selection, recoverable Trash and checked file operations.</sub></td>
<td width="50%"><img src="docs/screenshots/write.png" alt="The text editor with a paragraph typed into it"><br> <sub><b>The editor.</b> Document tabs, line numbers, recovery, undo and atomic saving.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/paint.png" alt="The paint program with two strokes and a filled selection"><br> <sub><b>The paint program.</b> The picture lives in the program's memory; the fill stopped at the selection because a selection is a region, not a mode.</sub></td>
<td width="50%"><img src="docs/screenshots/view.png" alt="A 950 by 700 PNG open in the image viewer"><br> <sub><b>The image viewer.</b> PNG and JPEG decoded by the guest, with fit, zoom, rotation and folder navigation.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/launcher.png" alt="The panel with the launcher open over a picture"><br> <sub><b>The panel and the launcher.</b> Windows are composited by the kernel; a program only ever draws into its own surface.</sub></td>
<td width="50%"><img src="docs/screenshots/browse.png" alt="A Gemini capsule open in the browser"><br> <sub><b>The Gemini browser.</b> A reproducible local test capsule: the guest resolves its name, negotiates TLS, parses the page and draws it.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/calc.png" alt="Calculator evaluating a square root"><br> <sub><b>Calculator.</b> Checked expressions, scientific functions, reusable history and balanced-ternary results.</sub></td>
<td width="50%"><img src="docs/screenshots/archives.png" alt="Archive Manager with archive and folder selectors"><br> <sub><b>Archive Manager.</b> Inspect, create and extract native archives, with cancellation and checked destinations.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/shell.png" alt="A shell window: the assembler running on the machine"><br> <sub><b>And its own assembler.</b> <code>asm</code> is the same assembler as the one on the host, ported to the language the system is written in.</sub></td>
<td width="50%"><img src="docs/screenshots/settings.png" alt="Appearance settings on the graphical desktop"><br> <sub><b>The desktop.</b> Light and dark appearance, readable guest-rendered fonts, persistent window geometry and keyboard navigation.</sub></td>
</tr>
<tr>
<td colspan="2"><img src="docs/screenshots/doom.png" alt="DOOM running in a maximized T27 window at the start of Hangar"><br> <sub><b>DOOM.</b> The T27 guest loads your IWAD, runs the game and draws the scene. See <a href="docs/DOOM.md">how to play with your own WAD</a>.</sub></td>
</tr>
</table>

## What is in it

**The machine** — `hw/`, Rust. Thirty-five instructions, a memory management unit, traps, and the devices a system needs: timer, framebuffer, keyboard, mouse, disk, serial line, and a link that puts two machines on one segment. The instruction decoder is written twice, once generated from the specification and once by hand for speed, and a differential test makes them agree.

**The toolchain** — `tools/`, Python. An assembler, a compiler for a small imperative language, and a program that lays out a disk image. Their tables and the emulator's are generated from the same files in `spec/`, and the two sides are not allowed to depend on each other: two independent readings of one written specification are what catch each other's mistakes.

**The system** — `sw/`, about thirty-five thousand lines in that language. A preemptive kernel with processes, pipes and a filesystem; a window system with a compositor and a widget toolkit; a terminal and a shell; a file manager, a text editor, an image viewer, a paint program, Calculator, Archive Manager, offline Help, a chat that runs between two machines, and a Gemini browser.

**And it reaches the internet.** The machine has a modem — dial an address, carry bytes — and everything above that is guest code: its own DNS, its own TLS 1.3 (X25519, ChaCha20-Poly1305, HKDF, SHA-256, RSA-PSS and ECDSA P-256 signatures), its own certificate memory, its own Gemini client. On a machine whose logic is min, max and consensus, every exclusive-or in that stack is a table lookup and every rotation is a division. It is slow, and it is the machine's.

**And it builds itself.** The assembler, the compiler and the image writer have all been ported to the machine's own language and run on the machine. `do.py rebuild` compiles and assembles every program and the kernel on the guest — all system images from the current source tree — lays them onto a blank disk, and boots it. The disk that comes out is byte for byte the one the host build produces, and that comparison is part of the test suite.

## Developing inside it

The guest includes `project new`, `project build`, source diagnostics and maps,
and local package export, installation and rollback. In the guest shell, run `project new /hello`, `cd /hello`, then `project run`. The workflow,
contracts and current limits are in [docs/APPLICATIONS.md](docs/APPLICATIONS.md).
Guest instruction debugging, recoverable editor buffers, coordinated saves,
shell environments and package lifecycle work are tracked in
[docs/MATURITY.md](docs/MATURITY.md).
Application confinement and quotas, explicit storage-failure handling,
versioned system updates with rescue boot, and ABI compatibility are covered in
[docs/DEPENDABILITY.md](docs/DEPENDABILITY.md). Use `sandbox` or `pkg run` for
restricted launches and `bootctl` for guest system updates.
Desktop launch manifests, private application state, cancellable copies,
resumable filesystem checks, source-level debugging, journal recovery and
verified release bundles are tracked in [docs/DAILY_USE.md](docs/DAILY_USE.md).
`do.py soak` checks repeated guest work and editor responsiveness for one host
wall hour, including reboot verification after every batch.
Records, namespaces and local arrays, scalable process/stream resources,
independent modem connections, descriptor delegation, session restoration,
larger documents and UTF-8 import/export are tracked in
[docs/PLATFORM.md](docs/PLATFORM.md). Native text remains one character per word;
Files can search document contents in a separate terminal.
The [desktop milestone](docs/GUI.md) adds direct graphical startup, a searchable
launcher, shared appearance settings, window snapping and a consistent toolkit.
Use Alt+Space for Applications and Ctrl+Alt+T for Terminal. The panel includes
app icons, window switching/minimizing, notification recall, Show Desktop,
Settings, and a real UTC clock with date.
Only current contracts are supported. Rebuild obsolete disks, executables,
packages and snapshots rather than retaining migration or compatibility modes.

## Running it

Needs a Rust toolchain supporting edition 2024 and Python 3.10 or newer.
Install `pytest` and `Pillow` for verification (also `tomli` on Python 3.10).
Full verification needs Node.js and the `wasm32-unknown-unknown` Rust target.
Developed and tested locally on Windows; the CI configuration also checks Linux.

```
python do.py boot --screen    # the system, in a window
python do.py boot             # the same system, on this terminal
python do.py test fast        # specifications and unit tests
python do.py test             # full verification, including WASM and guest rebuild
python do.py shots            # take the pictures above again
```

Interactive boot validates cached program images against their source files,
shared libraries and toolchain. It reinstalls a changed system while keeping
user files. `boot --fresh` resets the persistent disk. Set `T27_JOBS=1` to
compile serially or `T27_TIMINGS=1` to print boot timings. Verification builds
still compile from source.

Run `python tools/bench_boot.py --screen` for a separate test disk, one cold
guest build and five warm preparations. Each run creates a new folder under
`build/` containing `boot-results.json`. Omit `--screen` to skip the native
window. The first guest frame measures presentation. Applications can take
longer to become interactive.

Use `python tools/bench_boot.py --workloads` for a broader release build
benchmark. It checks the CPU conformance workload, six graphical cases
and at least 208 keystrokes in Write while filesystem checks and disk
writes run in the guest. The JSON report separates host elapsed time,
framebuffer work, guest redraw time and host presentation latency.
Per-target language and assembly timings are worker durations and can
overlap. Use the overall preparation time for wall-clock comparisons.

Add `--rebuilds` to repeat three cache-miss scenarios for Write alone,
every program using `urt.t27`, and the entire system. This invalidates
records in the benchmark's private build directory, leaves source files
alone and verifies each disk against the initial SHA-256. These timings
measure recompilation of unchanged inputs. Use `--runs` to set the repeat
count (default 5).

`do.py` is a task runner, not part of the machine. Python compiles `sw/` into a disk image and has finished before anything starts; what runs the computer is a native binary that takes a ROM and a disk:

```
t27-gui --rom rom.bin --disk disk.timg --disk-out disk.timg   # in a window
t27     --rom rom.bin --disk disk.timg                        # on a terminal
```

`do.py package` puts those two, the ROM, an image and a script to start them in one directory for somebody who has none of this repository.

## Reading it

| | |
|---|---|
| [docs/PROJECT.md](docs/PROJECT.md) | what is being built, and the decisions that are not up for revisiting |
| [docs/WORKSTATION.md](docs/WORKSTATION.md) | the guest development milestone and its validation |
| [docs/DEPENDABILITY.md](docs/DEPENDABILITY.md) | the application isolation and recovery milestone |
| [docs/RELIABILITY.md](docs/RELIABILITY.md) | earlier reliability work, checks, and measured limitations |
| [docs/LAYOUT.md](docs/LAYOUT.md) | the four zones of the repository and the rule that keeps them apart |
| [docs/ROADMAP.md](docs/ROADMAP.md) | the plan, epoch by epoch, and what each one turned out to teach |
| [docs/USING.md](docs/USING.md) | the system itself: the shell, the programs, the keys |
| [docs/DOOM.md](docs/DOOM.md) | running DOOM, transferring your own IWAD, controls and saves |
| [docs/LANGUAGE.md](docs/LANGUAGE.md) | the language everything above the ROM is written in |
| [docs/TOOLS.md](docs/TOOLS.md) | this side of the glass: `do.py`, the emulator's flags, the debugger, packaging |
| [docs/ISA.md](docs/ISA.md), [docs/ABI.md](docs/ABI.md), [docs/DEVICES.md](docs/DEVICES.md) | the contracts, with their tables generated from `spec/` |

Terminal workflows, command reference, full-screen editing, backups and shell
automation are documented in [Working in the terminal](docs/TERMINAL.md).

Desktop document workflows, Trash and recovery, Gemini saved pages, image viewing,
Calculator, Archive Manager and offline Help are documented in
[Working with desktop applications](docs/GUI_APPLICATIONS.md).

### Moving files between Windows and T27

Open **File Transfer** in the guest launcher, then double-click **transfer.cmd** in the checkout (or **t27-transfer.exe** in the packaged system). Use native Windows pickers to add files and folders from different locations to a package, then click **Send package**. Receiving has its own tab. `do.py transfer` opens the same app. See [the transfer guide](docs/FILE_TRANSFER.md) for text conversion, cancellation and limits.
