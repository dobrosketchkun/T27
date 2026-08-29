# T27

A computer with no bits in it, and the system that runs on it. Three states to
a trit, nine trits to a tryte, twenty-seven trits to a word: balanced ternary
all the way down, so a word holds any number from −3812798742493 to
+3812798742493, negation costs nothing, and there is no sign bit to forget
about.

Everything in the pictures below was written for this machine — the emulator,
the assembler, the compiler, the kernel, the window system and the programs.
The machine now builds all of it itself.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/shell.png" alt="A shell window: the assembler running on the machine, then the program it produced"><br>
<sub><b>The assembler, running on the machine.</b> <code>asm</code> is the same
assembler as the one on the host, ported to the language the system is written
in.</sub></td>
<td width="50%"><img src="docs/screenshots/files.png" alt="The file manager showing /system"><br>
<sub><b>The file manager.</b> A tree, a list, drag and drop, and a rule file
that says what opens what.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/write.png" alt="The text editor with a paragraph typed into it"><br>
<sub><b>The editor.</b> Wrapping, a selection, both scrollbars, undo, and a
save that never leaves the file empty.</sub></td>
<td width="50%"><img src="docs/screenshots/paint.png" alt="The paint program with two strokes and a filled selection"><br>
<sub><b>The paint program.</b> The picture lives in the program's memory; the
fill stopped at the selection because a selection is a region, not a
mode.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/view.png" alt="A 950 by 700 PNG open in the image viewer"><br>
<sub><b>The image viewer.</b> PNG and JPEG, decoded by the guest — deflate,
Huffman, IDCT and all — in about four seconds for this one.</sub></td>
<td width="50%"><img src="docs/screenshots/launcher.png" alt="The panel with the launcher open over a picture"><br>
<sub><b>The panel and the launcher.</b> Windows are composited by the kernel;
a program only ever draws into its own surface.</sub></td>
</tr>
</table>

## What is in it

**The machine** — `hw/`, Rust. Thirty-five instructions, a memory management
unit, traps, and the devices a system needs: timer, framebuffer, keyboard,
mouse, disk, serial line, and a link that puts two machines on one segment. The
instruction decoder is written twice, once generated from the specification and
once by hand for speed, and a differential test makes them agree.

**The toolchain** — `tools/`, Python. An assembler, a compiler for a small
imperative language, and a program that lays out a disk image. Their tables
and the emulator's are generated from the same files in `spec/`, and the two
sides are not allowed to depend on each other: two independent readings of one
written specification are what catch each other's mistakes.

**The system** — `sw/`, about thirty thousand lines in that language. A
preemptive kernel with processes, pipes and a filesystem; a window system with
a compositor and a widget toolkit; a terminal and a shell; a file manager, a
text editor, an image viewer, a paint program, a chat that runs between two
machines.

**And it builds itself.** The assembler, the compiler and the image writer have
all been ported to the machine's own language and run on the machine.
`do.py rebuild` compiles and assembles every program and the kernel on the
guest — thirty-eight images from eighty-five source files, a few minutes — lays
them onto a blank disk, and boots it. The disk that comes out is byte for byte
the one the host build produces, and that comparison is part of the test suite.

## Running it

Needs Python 3.10 or newer and a Rust toolchain. Developed on Windows; nothing
in it is Windows-specific, but nothing else has been tried.

```
python do.py boot --screen    # the system, in a window
python do.py boot             # the same system, on this terminal
python do.py test             # the machine, the tools, the screen, the lot
python do.py shots            # take the pictures above again
```

`do.py` is the only entry point; `python do.py` on its own lists what it can
do.

## Reading it

| | |
|---|---|
| [docs/PROJECT.md](docs/PROJECT.md) | what is being built, and the decisions that are not up for revisiting |
| [docs/LAYOUT.md](docs/LAYOUT.md) | the four zones of the repository and the rule that keeps them apart |
| [docs/ROADMAP.md](docs/ROADMAP.md) | the plan, epoch by epoch, and what each one turned out to teach |
| [docs/USING.md](docs/USING.md) | the system itself: the shell, the programs, the keys |
| [docs/ISA.md](docs/ISA.md), [docs/ABI.md](docs/ABI.md), [docs/DEVICES.md](docs/DEVICES.md) | the contracts, with their tables generated from `spec/` |

## Where it has got to

Not finished, and not a release. It is a project that grows in epochs, and the
current one is somewhere after "the machine compiles its own compiler" and
before whatever comes next. Nothing here promises to keep working across a
change: there are no users and no deployed binaries, every line of guest code
is rebuilt from source on every run, and a contract that turns out to be wrong
gets changed rather than deprecated.
