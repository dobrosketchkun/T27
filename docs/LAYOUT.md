# Repository Layout

How the emulated hardware, the software that runs on it, and the host-side tools
coexist in one repository. Companion to `PROJECT.md`.

---

## 1. Four zones, not three

The obvious split is *hardware / software / tools*. That is one zone short, and
the missing one is the important one.

| Zone     | What it is                    | Runs on            | Written in       |
|----------|-------------------------------|--------------------|------------------|
| `spec/`  | **the contract**              | nothing — it's data| TOML + generator |
| `hw/`    | the emulated machine          | the host PC        | Rust             |
| `tools/` | toolchain, image builders     | the host PC        | Python (→ more)  |
| `sw/`    | guest code: boot, OS, apps    | **the machine**    | ternary asm, then a compiled lang |

`spec/` holds everything both sides must agree on: opcode encodings, device
register maps, MMIO addresses, trap numbers, the ABI, the executable header
format. It is the reason this works at all — see §2.

`docs/` and `tests/` sit outside the four as cross-cutting.

---

## 2. The dependency rule

This is the whole point of the layout, so it comes before the tree.

```
            spec/                     depends on nothing
           /     \
        hw/       tools/              each depends on spec/ only
           \     /
             sw/                      built by tools/, runs on hw/,
                                      reads addresses from spec/
```

**`hw/` and `tools/` must never depend on each other, in either direction.**

The reason is not tidiness. If the assembler imported the emulator's instruction
decoder, then a wrong opcode table would be *self-consistent*: the assembler
would emit exactly what the emulator expects, both would be wrong together, and
nothing would ever fail. Two independent implementations of one written spec
catch each other's mistakes. That redundancy is the single most valuable
property of this repository and it is worth some duplication to keep.

The language split helpfully enforces it — Rust in `hw/`, Python in `tools/`
cannot share code by accident.

`tests/` is the one zone permitted to reach into everything, because checking the
two implementations against each other is precisely its job.

---

## 3. The tree

```
trinary/
├── README.md               what this is, and how to run it
├── do.py                   task runner — the only entry point you need
│
├── docs/                   ── PROSE ───────────────────────────────
│   ├── PROJECT.md          charter, design principles
│   ├── LAYOUT.md           this file
│   ├── ROADMAP.md          the epoch plan, and what each one froze
│   ├── USING.md            the system from a terminal and a screen
│   └── ISA.md, ABI.md, DEVICES.md, ... — generated from spec/
│
├── spec/                   ── THE CONTRACT ─────────────────────────
│   ├── isa.toml            opcodes, formats, operand kinds, semantics
│   ├── devices.toml        MMIO base addresses + register layouts
│   ├── traps.toml          trap/interrupt numbers and entry conventions
│   ├── abi.toml            register roles, calling convention, stack layout
│   ├── formats.toml        object / executable / disk-image headers
│   ├── network.toml        what is in a frame -- the one contract whose two
│   │                       parties are different machines
│   └── generate.py         emits the Rust tables, Python tables, doc tables
│
├── hw/                     ── THE MACHINE (Rust workspace) ─────────
│   ├── Cargo.toml          workspace root — repo root stays language-neutral
│   ├── core/               trit/tryte/word types, balanced arithmetic,
│   │                       instruction encode+decode -- twice: once from the
│   │                       generated tables, once written out for speed, with
│   │                       a test that compares them. No I/O, no allocation
│   │                       policy, no device knowledge. WASM-clean.
│   ├── emu/                CPU loop, memory, traps, the device bus and the
│   │                       devices themselves, reverse-execution history
│   ├── debug/              breakpoints, watchpoints, the debugger
│   ├── copy/               this computer as a machine on a T27 segment, so a
│   │                       file can be moved in or out. Host-side, but Rust
│   │                       and in this workspace — see below
│   ├── frontend-cli/       headless: serial → stdout. The test target.
│   ├── frontend-gui/       winit window, real framebuffer + input
│   └── frontend-wasm/      browser build
│
├── tools/                  ── HOST-SIDE ONLY ───────────────────────
│   ├── pyproject.toml
│   ├── tas/                assembler:      .tasm → .tobj
│   ├── tld/                linker — reserved; spec/formats.toml [tobj]
│   ├── tdump/              disassembler / object+image inspector
│   ├── mkimage/            .texe + files   → .timg disk image
│   ├── tfont/              host font       → guest glyph tables
│   ├── budgets.py          what each screen case needs, measured
│   └── tcomp/              the language everything above assembly is written
│                           in. A stack machine on paper, with enough peephole
│                           work that a simple operand never reaches the stack
│
├── sw/                     ── RUNS ON THE MACHINE ──────────────────
│   ├── boot/               first-stage, hand-written assembly
│   ├── lib/                kernel-side runtime: memory, strings, devices
│   ├── ulib/               user-side runtime: system calls, line editing
│   ├── wlib/               widgets, for programs that draw their own window:
│   │                       widget.t27 holds the state, views.t27 what a list
│   │                       grew into -- scrolling, trees, columns, menus --
│   │                       and an area a program draws inside itself
│   ├── font/               fonts, as pictures, compiled by tools/tfont
│   ├── pictures/           what the build ships to look at
│   ├── system/             plain text the system reads -- which program opens
│   │                       which kind of file, and a source to assemble
│   ├── kernel/             traps, scheduler, MMU, filesystem, and the
│   │                       window system: the screen is a resource, so
│   │                       whatever hands it out is the kernel
│   ├── user/               one directory a program, linking ulib
│   └── app/                the same, linking wlib as well -- `ls` has no use
│                           for a button and should not carry the code for one
│
├── tests/                  ── MAY DEPEND ON EVERYTHING ─────────────
│   ├── conformance/        guest programs + expected output/final state
│   ├── screen/             what is on the screen, read back off the pixels
│   │                       by matching each cell against a glyph
│   └── network/            two machines on one segment, or one machine and
│                           this computer: a network cannot be tested with
│                           one machine
│
└── build/                  all artifacts. gitignored. Nothing is ever
                            written next to its source.
```

Unit tests live inside their own Rust crates and Python packages as usual;
`tests/` is only for the cross-zone kinds that have nowhere else to go.

**Why `hw/copy` is not in `tools/`.** It is host-side, so by the description
above it belongs with the toolchain. It is here instead for one reason: it has
to ship. `do.py package` produces an archive for somebody with no Python, and a
file-moving tool written in Python cannot go in it. It was Python first, in
`tools/`, and worked, and could not be handed to anyone.

The zone rule in §2 is about dependencies, and this does not bend it: `hw/copy`
depends on `t27-core` for the tables generated from `spec/`, on nothing in
`tools/`, and on nothing in `hw/emu`. What it agrees with the guest about is
written down in `spec/network.toml` and `spec/transfer.toml`, and the two
independent implementations that check each other are this one and the guest's
— which is the arrangement §2 exists to produce.

---

## 4. Generated code

`spec/isa.toml` is the single source of truth. `python do.py gen` produces:

```
spec/isa.toml ──┬──> hw/core/src/generated/isa.rs      opcode consts, decode table
                ├──> tools/tas/generated/isa.py        mnemonics, operand shapes
                ├──> sw/user/asm/isa.tasm              the same, for the guest
                ├──> sw/user/comp/spec.tasm            the names, for its compiler
                └──> docs/ISA.md                       the tables in the prose doc
```

The third one is the odd member and worth a word: `sw/` is where generated code
would normally be out of place, and this is the exception the assembler on the
machine makes necessary. It is assembly rather than the language because the
tables are arrays of names, a name has to be an address, and an array
initialiser in the language cannot hold one.

**Generated files are committed**, so a fresh clone builds without running the
generator, and every generated file carries a `DO NOT EDIT — generated from
spec/isa.toml` header. CI regenerates and fails on any diff.

Note what is *not* generated: instruction **semantics**. The generator emits
names, encodings, and operand shapes — the tables that must match on both sides.
The actual behaviour of each instruction is hand-written in Rust in `hw/emu/`,
and the assembler never needs it. This keeps the independence of §2 intact.

---

## 5. Artifact flow

```
sw/hello/*.tasm ─┐
                 ├──tas──> build/hello.texe ──> build/hello.timg
sw/lib/*.tasm ───┘              │                      │
                                └── .tsym, .tline      │  the boot ROM
                                    for the debugger   │  reads it
                                                       ▼
sw/boot/rom.tasm ──tas──> build/rom.bin ──> hw/frontend-cli runs both
```

There is no separate link step: tas assembles a program and the runtime as one
unit with shared labels. `spec/formats.toml` `[tobj]` records why, and what
would have to be decided before a real linker exists.

Extensions are deliberately unusual so nothing else in the ecosystem claims
them:

| Ext     | What                                                    |
|---------|---------------------------------------------------------|
| `.tasm` | ternary assembly source                                 |
| `.tobj` | relocatable object                                      |
| `.texe` | linked executable, with a header                        |
| `.timg` | disk / boot image                                       |
| `.tsym` | symbol file: `address name` per line                    |
| `.tline`| line table: `address file:line` per instruction         |
| `.ttrace`| recorded execution trace                               |

Everything lands in `build/`. Nothing is ever written beside its source — that
keeps `.gitignore` to one line and makes "clean" mean something.

---

## 6. Contract versioning

`spec/isa.toml` carries a version number. `tld` stamps it into every `.texe`
header, and the emulator **refuses to load an image whose version it does not
implement**, with a clear message.

This costs about twenty lines and prevents the worst debugging session this
project can produce: a stale binary silently executing under a changed opcode
table, failing thousands of instructions later for reasons that make no sense.
While the ISA is still moving, bump the version on every encoding change.

---

## 7. Build orchestration

### Python environment — mandatory

**Every Python process in this repository runs inside a conda environment.**
Never the base environment, never a bare `python` off `PATH`.

| Env              | Python  | Use                                              |
|------------------|---------|--------------------------------------------------|
| `general_env_2`  | 3.14.6  | **default for this project** — toolchain, `do.py` |
| `general_env_1`  | 3.10.6  | fallback when a dependency needs the older one    |

Pick by what the task needs; if nothing forces the choice, it is
`general_env_2`.

```powershell
# preferred — explicit, works non-interactively, no shell activation needed
& "C:\anaconda3\envs\general_env_2\python.exe" do.py build

# equivalent
conda run -n general_env_2 python do.py build

# only in an interactive shell you intend to keep
conda activate general_env_2
```

`do.py` **enforces this itself**: at startup it checks `sys.prefix` against the
two known environment paths and exits with a clear message otherwise. A rule
that lives only in a document is a rule that gets skipped on a tired evening;
this one fails loudly instead of producing artifacts built by the wrong
interpreter.

### The task runner

One entry point at the root: **`do.py`**. Python, because the toolchain already
requires it, so there is no extra install and it works identically in PowerShell
and bash.

```
python do.py gen              regenerate everything from spec/
python do.py asm sw/hello     assemble a program into a bootable image
python do.py run sw/hello     boot it from that image
python do.py conformance      run the conformance suite
python do.py test             spec checks, unit tests, conformance
python do.py network          two machines on one segment, both transcripts
python do.py install <file>   put a program or a file on the disk `boot` keeps
python do.py copy <from> <to> move a file to or from a machine running `share`
                              (a thin wrapper on hw/copy's t27-copy, which is
                              what the package ships)
python do.py package          the system, for somebody with no toolchain
python do.py fuzz [rounds]    soak the differential fuzzer
python do.py clean            rm -rf build/
```

The emulator itself needs none of this. `hw/` is a Rust workspace whose
generated tables are committed and which has no build script, so `cargo build`
produces it on its own; Python is the toolchain that turns `sw/` into a disk
image, and it has finished before the machine starts. `do.py package` gathers
what a person actually needs to run the system -- two binaries, a ROM and an
image -- into one directory.

Rust builds via a cargo workspace at `hw/Cargo.toml`, so the repository root
stays language-neutral rather than looking like a Rust project that happens to
contain other things.

---

## 8. Smell tests

Fast checks that the separation is holding:

- **A file in `sw/` that the host executes** → it belongs in `tools/`. Most
  likely a cross-compiler or metacompiler that drifted in next to the guest
  source it produces. This is how the "two Forths" confusion starts: the host
  metacompiler and the target kernel are different programs and live in
  different zones.
- **A device address, opcode number, or trap number written as a literal
  anywhere outside `spec/`** → bug, even if the value is correct. It will not
  be correct forever.
- **`hw/` importing from `tools/`, or the reverse** → the independence in §2 is
  gone and the cross-check is now theatre.
- **A guest artifact written next to its source** instead of into `build/`.
- **`hw/core/` gaining an I/O or device dependency** → it must stay pure so the
  WASM build and the differential tests can use it standalone.

---

## 9. Open decisions

- [ ] Architecture name — everything above uses a bare `t` prefix (`tas`, `tld`,
      `.tasm`). A real name would read better and is cheap to change now,
      expensive later.
- [ ] `.tobj` / `.texe` header layout → `spec/formats.toml`, `docs/FORMATS.md`
- [ ] Whether `tools/` eventually migrates from Python to Rust for speed. If it
      ever does, it must stay a *separate crate tree* with no dependency on
      `hw/` — the §2 rule survives the language, or the cross-check dies.
- [ ] `git init` (this is not yet a repository)
