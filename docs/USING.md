# Using T27

This is for sitting down at the machine. Nothing here is about building it —
that, the emulator's own options, the debugger and packaging are in
`TOOLS.md`.

## Turning it on

```
python do.py boot
```

You get a prompt, which is the directory you are in:

```
T27. `help` for what there is.
/ $
```

The disk stays in the drive between sessions: a file you write now is there
next time, with the date you wrote it on.

The *system* does not stay. Every boot reinstalls the kernel and every program
from the build, because in this project all of them are rebuilt from source and
a disk keeping its own copy is a disk quietly running last week's kernel. Your
files are what persists; `ls` is not. `python do.py boot --fresh` throws the
files away too.

`python do.py run sw/kernel` also boots the system, but with a fresh disk every
time, no writing back, and a clock that starts at the epoch. That is what the
tests use.

## On a screen

```
python do.py boot --screen
```

opens the system on a screen of its own. Not a different build and not a
different disk: the kernel asks whether anything is showing the screen, comes
up on it if so and on this terminal if not, and every program above that
question is the same program. `sh`, `ls`, `ed` — the bytes on the disk are the
bytes that run either way.

The guest draws the text from native font data on disk: proportional Inter for
interfaces and Noto Sans Mono for documents and terminals. The bitmap `screen`
font remains available for rescue. The host does not render interface text.

Use **Page Up** and **Page Down** to review the terminal's last 120 lines.
While you read, new output leaves the view in place. When the oldest visible
line falls out of history, the view advances just enough to show the oldest
remaining line. Type a key or scroll back to the bottom to follow live output.
Full-screen programs such as the pager handle their own paging keys.

The wheel scrolls whatever is under the pointer, whether or not it has the
keyboard: a terminal's scrollback, a list, a page of text, a picture larger
than its window. A window that draws its own contents is told about the notch
and decides what it means.

Drag across text with the left button to select it, and click the middle button
to type it back in — the same gesture as an X terminal, and for the same reason:
the system keeps a grid of which character is in which cell, so a dragged
rectangle can become something you can paste.

### The desktop

Graphical boot opens the desktop directly. **Applications** (or **Alt+Space**)
opens a searchable menu with app icons, descriptions, Settings and Shut down.
**Terminal** (or **Ctrl+Alt+T**) opens a shell; **Files** opens the file manager.

Running windows have stable positions in the panel. Click a task to bring it
forward; click the focused task again to minimize it. **More** reaches additional
windows. On the right, the bell recalls the latest notification, the monitor
symbol toggles Show Desktop, and the sliders open Settings. Show Desktop restores
only the windows it hid, leaving previously minimized windows alone.

The clock shows real UTC time and the date. It advances independently of emulated
CPU speed in an interactive native graphical session. A timezone selector is not
yet available. Scripted runs use a fixed epoch unless another time is supplied.

The launcher discovers runnable programs with adjacent `.desktop` entries in
`/apps` and `/system`. Each entry supplies a friendly title and description;
search matches both. The main menu itself is not saved in a workspace.

`files` browses, opens, renames, removes and makes directories. Opening a text
file starts `write`, which is an editor in a window; it reads and saves through
the same calls `ed` uses from a terminal, so a file saved there is the file
`cat` prints here. Selected documents use the path-bound broker; the editor
cannot open neighboring files. Settings sends shared preferences to the session
service, which owns `/settings/desktop` and applies it at startup.

Removing something in `files` asks first, by running `ask`. That is a program:
it puts up a window with two buttons and exits 0 or 1. Nothing in the window
system knows what a dialog is, and anything that wants to ask a question can
run it.

The kernel holds the desktop clipboard after the sender exits. Restricted
applications use a private clipboard shared only by processes in their authority
domain; its storage is reclaimed when the last process in that domain exits.

A name in a list says what it is: a folder, a file, or something that runs.

The pointer changes shape over what it is on: an arrow, a bar over text you can
select, and a cross over the corner you resize by.

A window with nothing happening in it costs nothing: a program waits for its
next event rather than asking whether one has arrived, and draws the part of
itself that changed rather than all of it. `do.py screen` measures
that -- a case can say how many instructions a frame it is allowed, and one
does.

The panel is fastened to the top of the screen: it keeps that edge, is drawn in
front of everything, and never takes the keyboard. Windows are laid out in what
is left. Any program can ask for a window like that -- what makes the panel a
panel is the asking, not who it is.

### More than one of them

The system comes up with one window, and `term` opens another:

```
/ $ term &
```

The `&` matters. `term` asks the kernel for a window, gets a descriptor back,
and starts a shell with that descriptor as its input, output and error --- then
waits for it. Without the `&` the shell you typed at waits for `term`, which
waits for the new shell, and you have two windows and one of them is busy.

The new shell is an ordinary `sh`. It reads descriptor 0 and writes descriptor
1, exactly as it does on a serial line, and nothing in it knows a window exists.
That is the point of the window being a descriptor.

What you can do with a window:

| | |
|---|---|
| click it | brings it to the front and gives it the keyboard |
| drag its title bar | moves it |
| drag its bottom-right corner | resizes it; the text reflows to fit |
| click the square at the right of its title bar | closes it |

Closing a window ends the program that asked for it and everything that program
started --- a terminal's shell goes with its terminal --- and leaves every other
window alone.

Typing and Page Up go to the window at the front. Each terminal has its own
scrollback. Starting a selection in another terminal clears the previous
highlight. Selected cells follow the text as it scrolls through the view.

Files written in a window are there in the terminal and the other way round.
It is one disk.

Both `boot` and `boot --screen` run the optimised emulator, because somebody is
sitting at them. `do.py run` uses the debug build, which is slower and says
more when something goes wrong.

## The prompt

Type a program's name and it runs. `ls` shows what is here:

```
/ $ ls
run  5346    cat
run  5832    cp
dir  0       notes
     29      note
```

The first column says what it is: `run` a program, `dir` a directory, blank an
ordinary file. Then its size in words, then its name.

Four things the shell does itself, because they would be meaningless in another
process:

| | |
|---|---|
| `cd <dir>` | go somewhere. With no argument, go to `/` |
| `exit` | stop, and put the disk down properly |
| `kill <pid>` | end a process |
| `help` | the short version of this page |

The **up and down arrows** walk back through what you have typed -- the last
two dozen lines, and each program keeps its own, so the editor's history is not
full of shell commands. `clear` gives you a clean page without throwing the
scrollback away.

Everything else is a program name followed by its arguments.

## Putting programs together

```
/ $ cmd < file        read from a file instead of the keyboard
/ $ cmd > file        write to a file, replacing what was in it
/ $ cmd >> file       write to the end of a file
/ $ one | two         send the output of one into the input of two
/ $ cmd &             start it and do not wait
```

None of the programs know. A program reads what it is given and writes where it
is pointed, and whether that is the screen, a file or another program is
decided by whoever started it:

```
/ $ ls | wc
18      309
```

`[1]` after a command is its exit status. The shell only prints one when it is
not zero, so silence means it worked.

## Files

Files live in directories, directories live in directories, and `/` is the one
at the top.

```
/ $ mkdir notes
/ $ cd notes
/notes $ echo the disk remembers > note
/notes $ echo and again >> note
/notes $ cat note
the disk remembers
and again
/notes $ cd ..
/ $ cat notes/note
the disk remembers
and again
```

A path is absolute if it starts with `/` and relative to where you are if it
does not. `.` is here and `..` is above.

| | |
|---|---|
| `ls [dir]` | what is in a directory |
| `cat <file>...` | show a file. With no file, copy what comes in |
| `cp <from> <to>` | copy one |
| `mv <from> <to>` | rename or move one |
| `rm <file>...` | remove one |
| `mkdir <dir>` | make a directory |
| `rmdir <dir>` | remove an empty one |
| `pwd` | where you are |
| `stat <file>` | everything the directory knows: size, permissions, dates |
| `wc [file]` | count lines and words |
| `asm [--flat] <source.tasm>... <name>` | assemble; the result is a program you can run |
| `comp <source.t27>... <out.tasm>` | compile the language into assembly |
| `mkimg <kernel.texe> <file>...` | lay out a disk on the second drive |
| `df` | how much room is left |
| `echo <words>` | print its arguments |
| `clear` | a clean page |
| `term` | a new window with a shell in it (on a screen; use `&`) |
| `seam` | checks that the kernel copies a word across a page boundary |
| `panel` | application menu, task switching, notifications, Show Desktop, Settings and UTC clock |
| `launcher` | what there is to run, read off the disk |
| `files [dir]` | a file manager, starting where you say |
| `write` | a text editor in a window |
| `view <picture>` | look at a PNG or a JPEG |
| `paint` | draw one |
| `share` | send and fetch files over the network |
| `net` | what the machine can see on the wire |
| `settings` | appearance, interface text size, background, workspace save and shutdown |
| `ask <question>` | a yes/no window; its exit status is the answer |
| `demo` | one of every widget, for looking at |
| `tasks` | what is running, and a way to stop it |

## Writing a file

`ed` is a line editor. It is not much, but it is a way to write a file rather
than a way to write a line:

```
/ $ ed letter
letter: 0 lines. `a` to add, `p` to print, `w` to write, `q` to quit
: a
written with the editor
.
: p
1    written with the editor
: w
letter: 24 words
: q
```

| | |
|---|---|
| `a` | add lines at the end, until a line with just `.` |
| `i <n>` | add lines before line n |
| `d <n>` | delete line n |
| `p` | print, with line numbers |
| `w` | write the file |
| `q` | quit |

It saves in place: the file is opened without being emptied, written from the
start, and then cut to the new length. There is no moment where it is empty,
which matters when the thing that stops the machine is not you.

On a screen there is `write`, which is the editor somebody who has used Notepad
expects: a window, a caret you put where you like with the mouse, a selection
you drag, and both scrollbars.

| | |
|---|---|
| `ctrl+s`, `F2` | save |
| `F3` | find the same thing again; the edit menu is where you say what |
| `F4` | open |
| `ctrl+z`, `F5` | undo |
| `ctrl+x`, `ctrl+c`, `ctrl+v`, `ctrl+a` | cut, copy, paste, select all |
| `file`, `edit`, `view` | new, save as, cut, copy, paste, select all, go to line, wrapping |

Wrapping is on to start with, so a line longer than the window folds instead of
running off it; turning it off makes the page slide sideways instead, with a
bar along the bottom to slide it by. Undo takes back a whole run of typing, a
paste or a deleted selection rather than a letter at a time.

Open and save do not have dialogs of their own: they run `files` with
`--choose`, so the browser somebody already knows how to use is the one that
opens a file here. What that means from a terminal is that `files --choose
open` prints nothing, puts what was chosen on the clipboard and exits 0, or
exits 1 if nobody chose anything.

## Looking at a picture

```
/ $ view /system/testcard.jpg &
```

`view` opens a window the size of the picture, up to what the screen holds, and
the arrow keys or the wheel scroll a picture larger than that. It reads PNG and baseline
JPEG -- the files any other computer writes, decoded here rather than converted
anywhere: the decoders are `sw/app/view/png.t27` and `sw/app/view/jpeg.t27`, and
nothing on the host takes part.

Which one runs is decided by what the file begins with, not by what it is
called. A JPEG that is progressive, lossless or arithmetic coded says so and
stops, because half decoding one would show a picture that was half right.

A 160 by 120 picture appears in about a fifth of a second, and a 950 by 700 one
in about four. Nearly all of that is in the guest: the decoders are written to
be read, with the two or three loops that actually cost something written out
the long way and a comment saying why.

Double-clicking a picture in `files` does the same thing. What opens what is a
file: `/system/openwith`, one rule a line, and a copy called `openwith` in the
root is yours and is read first.

## Building a program on the machine

```
/ $ asm /system/hello.tasm hello
/ $ ./hello
hello from the guest
```

`asm` is the assembler, running here rather than on the computer that built the
disk. It takes any number of assembly files, lays them out as one unit sharing
one address counter and one symbol table -- so a label in any of them is
visible to all -- and writes the last name you gave it as a program, marked
runnable.

It is the same assembler as `tools/tas` in the sense that matters: both read
their encodings out of `spec/`, and `do.py assembler` assembles a source both
ways and compares every tryte. Every program in the system passes, the file
manager included, which is 19,652 lines of assembly and takes about seven
seconds here.

With `--flat` it writes the image on its own -- no header, starting at address
zero -- which is what the boot ROM is, since the first code to run has nothing
to read a header with. `do.py assembler` checks that one too.

`/system/hello.tasm` is on the disk so there is something to try it on.

## Building the compiler with itself

`comp` is the compiler for the language everything above assembly is written
in, and it runs here too:

```
/ $ comp a_state.t27 b_text.t27 ... k_main.t27 self.tasm
/ $ asm self.tasm spec.tasm urt.tasm comp2
```

Those two lines are the whole toolchain. Given its own source, `comp` writes
the assembly for a compiler, `asm` turns that into a program, and the program
that comes out is byte for byte the `comp` that was running -- 367,416 bytes,
about sixteen seconds, and `do.py selfhost` checks it every time the suite
runs. `do.py compiler` checks the easier half: that the assembly the machine
writes is the same, character for character, as the assembly the host writes
for the same source.

## Making a disk

```
/ $ mkimg /apps/kernel.texe echo /system/sh
```

`mkimg` writes a disk -- superblock, allocation table, directories and all --
onto the second drive. Not into a file: a disk and a disk image are the same
size, so the drive the machine is running from could never hold another one.
The emulator puts a blank one in that drive with `--blank <sectors>` and keeps
what was written with `--blank-out <file>`, and that file boots.

So the whole toolchain, on the machine, is three commands:

```
/ $ comp echo.t27 urt.t27 echo.tasm
/ $ asm echo.tasm urt.tasm echo
/ $ mkimg /apps/kernel.texe echo /system/sh
```

Compile, assemble, and lay out a disk with the program on it. The shell it
copies is the one it is running -- a program on a disk is a file like any
other. `do.py image` does exactly this and then boots the result.

And with the sources on the disk, that is a whole build: `do.py rebuild`
compiles and assembles every program and the kernel on the machine, lays them
onto a blank disk, and boots it. Thirty-eight images from eighty-five files of
source, about three and a half minutes, and what comes out is byte for byte
the disk the host build produces.

Cross-compiling from a desktop is still the fast path and is meant to stay
that way. What this buys is not speed: it is that nothing in the system now
depends on a computer that is not this one.

## Drawing

```
/ $ paint &
```

Five tools down the left, each with a picture of what it is: pencil, eraser,
fill, a dropper that takes a colour off the picture, and a dashed rectangle
for selecting. Their first letters -- **p e f k s** -- pick them from the
keyboard.

Along the bottom are twenty colours and a mixer: three strips, one a channel,
and clicking one says how much of that colour there is. The swatch marked
`ink` is what the pencil draws with and `paper` is what the eraser leaves;
clicking the paper swatch takes the current ink for it. The slider marked
`size` is how wide the pencil and the eraser are, anywhere from one pixel to
sixty-four; `[` and `]` step it.

With the selection tool, drag to select a rectangle. It stays until you
deselect it, and while it is up it is the whole of the picture as far as
drawing is concerned: the pencil, the eraser and the fill stop at its edge and
nothing outside it changes. Dragging inside it moves what is under it, and
dragging the handle in its corner stretches it -- the pixels come with it, and
what they leave behind is paper. Escape puts a selection down, and so does
`deselect` in the `edit` menu.

| | |
|---|---|
| `ctrl+z` | undo, and undo again to put it back |
| `ctrl+x`, `ctrl+c`, `ctrl+v` | cut, copy and paste the selection |
| `ctrl+a` | select the lot |
| `ctrl+s` | save |
| `escape` | deselect |
| `[`, `]` | a narrower or a wider nib |

`image` asks how big the picture should be -- two numbers, not a menu of
sizes. `canvas size` keeps the picture the size it is and changes what is
around it: bigger fills the rest with paper, smaller cuts from the right and
the bottom. `stretch to` scales the picture itself. `crop to selection` cuts
the picture down to what is selected. The picture also has a handle at its own
bottom right corner, which changes the canvas size by dragging.

Saving writes a PNG, which `view` opens and so does every other computer. The
pixels are not compressed -- deflate has a "stored" block for exactly this --
but the two checksums are real, and CRC-32 on a machine with no bitwise
exclusive-or is a table this program builds for itself.

## The internet

The machine has a modem: it dials an address and a port and carries bytes.
Everything above that is guest code, including the part that finds out what an
address is.

```
/ $ dial --send GET\s/\sHTTP/1.0\r\nHost:\sexample.com\r\n\r\n example.com 80
example.com is 172.66.147.243
HTTP/1.1 200 OK
...
```

`dial` resolves a name, opens a connection and prints what comes back, with
`--send` for a line to send first (`\r`, `\n`, `\t` and `\s` are escapes, because the
shell splits arguments on spaces). Which resolver to ask is a line in
`/system/resolver` -- an address, and a port after a colon if it is not 53 --
and a copy at `/resolver` is yours and is read first.

Names are resolved by the machine: it writes the DNS query, sends it over TCP
to the resolver, and reads the answer apart. The emulator has never heard of a
name.

## Gemini

```
/ $ gem gemini://geminiprotocol.net/
```

fetches a page and prints it; `browse` does the same in a window, with links
you click, an address bar, history and scrolling.

Gemini is TLS-only, and the TLS is the machine's own: a ClientHello it wrote,
X25519 it computed, ChaCha20-Poly1305 records it sealed and opened, and a
CertificateVerify signature and Finished it checked. There are no certificate authorities in this system.
A capsule is trusted the first time it is seen and remembered by the SHA-256
of its certificate, in `/known-hosts`; if it shows a different one later,
nothing is loaded and both programs say so. Delete its line when a capsule
really has changed its key.

| | |
|---|---|
| `gem <url>` | fetch and print; the body goes to the output, everything else to the error stream |
| `browse [url]` | the same in a window |
| `/known-hosts` | one line a host: its name, and the fingerprint that was there |
| `/resolver` | where to ask about names |

**It is not fast.** Every exclusive-or on this machine is a table lookup, so
the cipher costs about seven thousand instructions a byte: a two-kilobyte page
takes a few seconds, most of it the key exchange, and a hundred-kilobyte one
takes twenty. That is the price of doing it on the machine instead of asking
the host, and it is the whole point.

The peer must prove ownership of its private key with RSA-PSS/SHA-256 or
ECDSA P-256/SHA-256. Supported certificates use 2048-, 3072-, or 4096-bit
rsaEncryption keys with exponent 65537, or named-curve P-256 keys with
uncompressed points. Other key types are refused. TLS alert 40 means the server
rejected the handshake parameters
([RFC 8446, section 6.2](https://www.rfc-editor.org/rfc/rfc8446.html#section-6.2));
it is not a Gemini page status. This does not validate a CA chain,
certificate dates, or a hostname. First contact still relies on trust on first
use. A malformed or unwritable known-hosts file causes an explicit failure.
The ECDSA interoperability fix and verification are recorded in [TLS_ECDSA.md](TLS_ECDSA.md).

## Processes

`ps` shows what is running:

```
/ $ ps
pid  state  name
0    wait   sh
1    ready  ps
```

| state | |
|---|---|
| `ready` | running, or waiting only for its turn |
| `input` | blocked until something can be read |
| `wait` | blocked until another process ends |
| `done` | finished, and nobody has collected its status yet |

A trailing `&` starts a program without waiting for it:

```
/ $ echo one &
one
[1]
[1 done]
```

`one` arrives before the pid does, which is the point: the two were running at
the same time. The shell collects the finished job at the next prompt. `kill 1`
ends it early.

Twenty-seven processes can exist at once, the shell among them, and each can
hold twenty-seven open files.

## When something goes wrong

Nothing a program does can take the machine down. `crash` reaches for memory
that was never given to it:

```
/ $ crash
about to touch what is not mine
kernel: crash died: bad address at 1000002
[-1]
```

The hardware faults, the kernel ends that process, says what it touched, and
the prompt comes back.

If the machine stops without being told to, the disk says so and the kernel
checks it on the way up:

```
kernel: the disk was interrupted; checking
kernel: reclaimed 3 lost sectors, 0 shared
```

`fsck` asks the same question at any time, and `fsck repair` puts right what it
finds.

## Feeding it a script

Anything piped in is typed at the shell, and the shell stops when the input
runs out:

```
printf 'mkdir notes\ncd notes\necho hello > greeting\ncat greeting\n' |
    python do.py run sw/kernel
```

This is how the conformance suite drives the whole system, so it behaves
exactly the way it does when a person is at the keyboard.

## Current limits

- The shell has quoting, variables and pipelines, but no globbing, conditionals
  or command substitution. `search` finds literal native text; there is no
  regular-expression search, `sort`, `head` or `tail`.
- Application authority and quotas are enforced, but there are no separate user
  accounts. Filesystem hard links are not implemented.
- Saved workspaces reopen managed launch commands and restore window geometry
  and minimized/snapped state. They do not restore selections or unsaved buffers;
  use editor recovery checkpoints.
- There are nine consoles and twenty-seven windows. Window surfaces reserve
  their maximum size. Shell history and console scrollback are not persisted.
- Display glyphs cover ASCII/Latin-1. Unicode values survive editing and conversion,
  but complex shaping, bidirectional layout and input methods are not implemented.


## Session, search and external text

`sessionctl save` remembers managed desktop launches. A subsequent graphical
boot reopens them; `sessionctl restart-panel` restarts the panel while preserving
applications. Settings are shared through the session service. `sessionctl shutdown` saves the workspace and gives applications time to checkpoint before
closing the session. Saved launches do not include unsaved document contents;
Write's recovery files remain the source for those.

In Files, enter a literal query in the search field and press **find text**.
Results appear in a separate terminal; close it to cancel. From a shell use
`search /directory "text to find"`. Search reads native documents and is case
sensitive. In View, E opens the decoded picture in Paint, provided it fits Paint's
748 by 384 canvas.

Write allocates rows as needed and supports three buffers, each with up to 6,561
lines and 19,682 characters per line, subject to memory limits. Its File menu
imports and exports UTF-8; ordinary Open and Save use native character words.
From a terminal, `textconv import external.txt native.txt` and
`textconv export native.txt external.txt` perform the same boundary conversion.
Import/export preserves Unicode scalar values and rejects malformed encodings.
The current font displays ASCII and Latin-1; other characters are preserved but
display as question marks. See [APPLICATIONS.md](APPLICATIONS.md) for limits.

Terminal workflows, command reference, full-screen editing, backups and shell
automation are documented in [Working in the terminal](TERMINAL.md).
