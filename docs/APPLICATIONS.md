# Building and shipping guest applications

These are the implemented workstation contracts for ISA 2.6 and application
ABI 1.7. The machine is a development system with kernel-enforced application
confinement. Package files remain unsigned; installation is a trusted operation,
and dependency management uses exact direct versions.

## A project, entirely in the guest

In the guest terminal:

```
project new /hello
cd /hello
project run
project edit main.t27
project edit helper.t27 1
project build
project errors
project fix
resources
```

`new` refuses an existing destination and creates `main.t27`, `helper.t27`,
`Build`, and `Package`. The initial program calls a function in the second source
file. `project edit` opens the existing graphical editor; use `edit main.t27` at a terminal. Each editor window holds up to three independent buffers: Ctrl+N
creates one, Open uses a new one, Ctrl+Tab (or Ctrl+B) switches, and Ctrl+W closes
a saved buffer. Each preserves its caret, selection and undo history. Documents hold
up to 6,561 lines of 19,682 characters, subject to the application memory quota.
Rows grow on demand; opening a document stages its content before replacing the
current buffer. Ctrl+H replaces all literal matches after
checking every resulting line fits. Undo evicts complete oldest edit groups;
an individual action larger than the journal cannot be undone. Undo and bulk
selection replacement stage a copy; insufficient memory leaves the document and
its undo history intact, and may prevent undo until memory is available.

Unsaved buffers checkpoint to unused `/recovery/write-<pid>-<number>` files
after an idle second and before buffer changes. Open those files after a crash
and use Save As to restore them to their intended paths. Checkpoints preserve
text, not undo history or the original pathname. Changes since the last
successful checkpoint may be lost. A normal save removes its checkpoint.
`fix` opens the first compiler diagnostic location from `build.log`.

`Build` is a guest shell script. The supplied script compiles both sources with
`/system/urt.t27`, then assembles with `/system/urt.tasm`. The SDK also ships
`/system/files.t27`, the checked replacement/copy routines used by guest tools.
Add it to the compiler inputs when needed; it depends on `urt.t27`. The installed
SDK also includes `document.t27`, `session.t27`, `pixels.t27` and `utf8.t27`.
Their source counterparts and dependencies are in `sw/ilib`, `sw/slib`,
`sw/plib` and `sw/tlib`. Document/session helpers depend on `files.t27`;
pixel/UTF-8 helpers depend on the runtime.

`project build` captures both output streams in `build.log`. It removes a stale
`.next`, invokes `sh -e Build`, and commits `.next` as `app` only when every step
has succeeded. Compiler or assembler errors leave the old `app` intact. A failed
build does not run the old executable automatically; `./app` runs it explicitly.
`project run` first builds, then returns the application's exit status.

Build scripts must also produce `.next.map`. The executable and map are
validated and replaced together by REPLACE_FILES, then synced once. Missing
outputs, open targets, and invalid paths leave both old files intact. An abrupt
termination of a backed emulator recovers the complete old or new pair.

REPLACE_FILES accepts up to nine closed regular-file sibling replacements.
Names across a batch must be distinct. Validation failure returns -1 without
replacement; -2 means sync failed after replacement, so callers must report
uncertain durability. It is not a general directory transaction. The shared
file_save_pair routine stages two text files and uses this operation.

User allocation supports try_alloc(trytes), returning zero on exhaustion or
invalid size, and alloc(trytes), which exits on failure. free() coalesces released
blocks for reuse; free(0) is harmless. Other pointers must be live allocations.
Freed pages remain mapped until process exit. Failed kernel heap growth restores
the original mappings and break.

## Scripts and diagnostics

`sh -e filename` reads commands from a separate descriptor. Child programs
inherit the caller's standard input, not the remaining script. Blank lines and
lines beginning with `#` are ignored. Pipelines fail if any stage fails; missing
programs, failed redirections, and a failed `cd` stop the script. Background
commands are rejected. A failed script reports its path and line number.

The shell supports single/double-quoted words, empty quoted arguments, tabs,
and backslash escaping (literal inside single quotes). Operators inside quotes
or escaped with backslash are ordinary argument characters. Redirection paths
may be quoted, and arguments may follow redirections. Malformed quotes/escapes
fail before starting commands. Runtime arg()/word_of() decode the same syntax;
arg_tail() preserves spelling for forwarding. `set NAME value` and `unset NAME`
manage nine inherited variables (23-character names, 56-character values).
`$NAME` and `$?` expand outside single quotes; values remain literal arguments
and cannot introduce operators. Children receive independent environment copies.
The shell supports conditional chains, if/else blocks, while and for loops;
see [TERMINAL.md](TERMINAL.md) for syntax. Command substitution is not implemented. Quote paths containing
spaces in build scripts. Command lines
hold at most 728 characters, with at most nine pipeline stages. An overlong or
unreadable script line fails rather than executing a truncated command.

Compiler diagnostics use `comp: path:line: message`. `write --line N path` opens
a one-based source line, clamped to the document. The graphical editor supports
6,561 lines of up to 19,682 characters each and rejects files that exceed its
limits or available memory. Wrapped display layout holds up to 59,049 rows.
The full-screen terminal `edit` holds 531441 words and 81 undo edits. The
line-oriented recovery `ed` retains its 4000-word/400-line limit.

On a process fault the kernel reports the program name, fault, and instruction
address. Resolve the address using the map from the same successful build:

```
locate app.map 19716
project edit main.t27 3
```

`debug ./app arguments` launches a stopped child. Its prompt accepts `s` (one
instruction), `c` (continue), `r` (registers), `x address` (read a word),
`b address` (one one-shot breakpoint), and `q` (terminate the child). Use
`locate` to resolve reported PCs. Inspection is restricted to the debugger's
stopped children; exiting the debugger terminates traced children. Blocking
syscalls complete before a step stops again. This is an instruction debugger,
without expression evaluation, variable inspection, or reverse execution.

Foreground pipelines and descendants form a job group. Terminal Ctrl+C
terminates it and returns to the shell. Partial pipeline startup also cancels
started stages. Background jobs retain completion statuses for `jobs` and `wait`; there is
no suspend/resume job-control interface.

The address above is an example; use the actual address from the fault report.
`resources` reports free physical pages, page size, process/descriptor limits,
and each process's program/heap pages, descriptor count, parent and state.
States 1 through 6 mean ready, input, child wait, finished, event wait, and network wait.
State 7 means stopped by a guest debugger.
Program/heap pages exclude kernel page tables and display buffers. `ps` scans
the full process table. Process names in kernel diagnostics remain abbreviated.

## Executables and process I/O

- `.texe` headers must match the current ISA major/minor version, load at
  `PROGRAM_BASE`, contain a positive word-aligned payload fitting the file, and
  name an aligned entry point within that payload. The kernel rejects violations
  before allocation. The package manager independently checks its `app` payload.
- Arguments occupy the ABI's 729-word area below the program entry. `arg()` and
  `arg_tail()` read it. The shell preserves quoted words and escaped characters.
- Descriptors 0, 1 and 2 are input, output and diagnostics. `spawn()` inherits them
  unless explicitly redirected. `wait()` returns child status; zero is success.
- `read()` returns a word count, zero at EOF or a negative error. `write()` can
  return a short count. Check both. Files hold words, including character words,
  rather than host bytes. A process has 27 descriptors and the system 27 slots;
  query `RESOURCES` instead of baking these limits into applications.
- `OPEN_WRITE` truncates. For important files use the checked sibling replacement
  helpers, or perform complete writes, checked close, rename and sync yourself.
  The execute permission is enforced; other mode trits are not access isolation.

Specifications and generated [SYSCALLS.md](SYSCALLS.md), [FORMATS.md](FORMATS.md)
and [ABI.md](ABI.md) remain authoritative for numeric contracts.

## Saving, interruption and recovery

`cp` and `ed` share `files.t27`: stage a sibling, check every read/write/close,
preserve permissions, rename, then sync. Copying a file onto itself is safe.
The graphical editor follows the same replacement strategy with its line-based
document representation. A failed sync means persistence is unconfirmed even
if the new contents are visible in the current session. Abrupt termination can
leave unused temporary siblings; later saves choose an unused name.

With native `--disk-out`, the first sync establishes a backing image. A clean
in-place mount can verify and sync the existing file when it matches the
loaded image byte for byte. A different output path, a snapshot restore or
a sector change before the first sync requires a full atomic checkpoint.
Later syncs write dirty sectors and wait for the host ordering barrier.
Writing identical data leaves a sector's dirty state unchanged. The guest journal
handles interrupted sector writes. Without backing, sync is only an in-memory
operation. Unsynced changes may disappear on abrupt termination. Windows
does not provide this implementation's POSIX directory-flush guarantee.

After an unexpected stop, boot the backed image and run `fsck`. `fsck repair`
reclaims unreachable sectors only when structural checks pass; cyclic or shared
chains cause repair refusal. Traversal is bounded even for cyclic directories.
Make a host copy of the backing image
before repairing damage. Export projects regularly, and copy the archive off the
guest disk with the existing `share`/host `do.py copy` workflow. An archive on the
same disk is not an independent backup.

## Local packages and project backups

Edit `Package` before exporting. The first non-comment line is a package name
and version; subsequent lines declare files or exact dependency versions:

```
hello 1
file app
file app.map
file main.t27
file helper.t27
file Build
file Package
requires support 1
```

Omit `requires` when none are needed. Up to 27 files and nine dependencies are
supported. Names, versions and file leaves contain 1–23 ASCII letters, digits,
underscores, hyphens or dots, and cannot begin with a dot. File paths cannot
contain directory separators. Versions `current` and `previous` are reserved.
Every package must include an executable `app`.

```
project export /hello.pkg
pkg install /hello.pkg
pkg info hello
pkg run hello
pkg rollback hello
pkg remove hello
pkg unpack /hello.pkg /recovered
cd /recovered
project run
```

`project export` first builds. `pkg pack /backup.pkg` archives the manifest's
files without rebuilding, useful when preserving work alongside the last good
executable. `unpack` restores into a new directory without activating a package;
the destination must not exist. It does not require dependencies to be active.

Installation validates and extracts into a staging directory, checks the app,
and publishes `/packages/name/version`. Existing versions are never overwritten.
Only then does it replace `/packages/name/current`. An upgrade records the old
version in `previous`; rollback reactivates that version after checking its
dependencies. Interrupted installs can leave an unactivated version or staging
directory; the old active version remains usable. Such remnants consume space
and can be removed deliberately before retrying the same version.

`run` confines the application to the caller's working directory for user data
(or `/data/<package>` when launched from `/`) and gives the
application its installed absolute path as argument zero, followed by any
arguments after the package name. Bundled resources live beside that executable.
Installed versions are read-only to confined applications. The trusted
administrator can still modify them.

Removal deactivates the package and retains its versions for recovery; rollback
can undo removal. It does not delete project or user data. There is no automatic
garbage collector. `pkg prune name version` removes a named obsolete version,
protecting both the active and rollback versions. `pkg check name` validates
the active executable and its dependencies. Dependencies are exact direct
versions; activation/removal that would break another active package is refused
with the conflicting package and requirement. There is no global solver.

## Guest file formats

These application formats use guest file words and reject unknown versions;
neither format is a host ABI or a signed security format.

**Source maps:** version word `2`, followed by records of five words:
`start`, `exclusive_end`, `line`, `path_length`, `symbol_length`, followed by
path and symbol characters. The symbol is the containing nonlocal label, a
function name for compiled code. Adjacent instructions at the same location
and symbol share a record. `locate`
requires complete, bounded records and refuses overlapping matches. Maps contain
source locations, not variable information or stack-unwinding metadata.

`crashes` shows the newest of nine kernel-retained fault reports, including
registers and up to sixteen frame-chain return addresses. `crashes save <file>`
saves it; `crashes read <file>` reads it after reboot. The kernel ring itself is
volatile. Frame inspection is bounded and stops on invalid links; hand-written
assembly and damaged stacks may yield incomplete traces. Return addresses point
after a call; subtract one instruction (three trytes) for call-site lookup.

**Package archives:** six header words `3`, `file_count`, `name_length`,
`version_length`, `abi_major`, `abi_minor`; then name and version characters;
then a dependency count. The current ABI version is required; executable
headers are independently checked. Rebuild obsolete archives with current tools.
Each dependency has two length words followed by its name and version. Each file
has `name_length`, `content_word_count`, `mode`, then name and contents. No padding
or trailing data is permitted. Structural validation and executable-header
checks do not authenticate contents or detect every possible payload corruption.
The installed `.deps` file uses the same dependency-count/record encoding.

## Application authority and resource limits

`pkg run` removes administrative, raw-device and network rights before launch.
For other executables, use:

```
sandbox /hello /hello/app
sandbox --network --limits 486 9 6 /hello /hello/app
resources
```

The three ceilings are mapped pages shared by the launch and its descendants,
descriptors per process, and process slots shared by that group. Defaults are
486 pages, nine descriptors and six processes, clamped to inherited ceilings.
Rights and ceilings can only decrease. Directory checks follow canonical parent
relationships, so `..` cannot escape the selected scope. `/system`, `/apps`,
`/packages` and `/systems` remain readable for code and bundled resources.
Explicitly inherited descriptors delegate access even outside the scope.
Direct shell launches retain the shell's authority; use the restricted launch
paths for applications that should not administer the machine.

Restricted processes cannot kill unrelated processes, access raw disks, repair
the filesystem, inspect crash reports, access the global clipboard or control
another process's windows. Network access requires an explicit grant; modem
connections have a single process owner. Restricted groups leave reserved
physical pages, process/stream/window/socket slots and 2,214 disk sectors for
the trusted session. This is reserved recovery capacity, not a disk quota per
application. A restricted group can open two windows, allowing a document and
its file picker. Each group has a private clipboard shared with descendants;
it cannot read or replace the administrative desktop clipboard. Restricted read/write
syscalls transfer at most 243 words per call; callers must check the returned
count. The runtime's `write()`, `puts()` and `warn()` finish partial writes; an
error after a prefix still returns the count actually written.
`heap_trim()` returns complete trailing free heap pages; it does
not compact live allocations or reclaim interior holes.

`SYS_API` reports ABI major/minor and feature bits. Executable header words
6–8 declare required ABI major, minor and features. Executables must match the
current ISA and ABI versions. Rebuild programs and packages after contract changes.
New incompatible requirements fail before process allocation. `SYS_ERROR`
reports denial, quota, invalid argument, I/O or unsupported-contract details for
the preceding syscall; the next ordinary syscall clears that value.

## System updates and rescue

```
bootctl prepare next
# Copy the new guest-built kernel and base programs into /systems/next.
bootctl seal next
bootctl stage next
# Exit and restart the backed image; inspect and exercise the candidate.
bootctl status
bootctl health next
bootctl confirm
```

Preparation clones the running kernel and `/system` into
`/systems/<version>/kernel` and `/systems/<version>/system`. Replace the files
there before sealing an actual update. Sealing records every member's length,
mode and checksum; `seal next sha256` selects the slower cryptographic digest.
Staging verifies the manifest, checks the kernel and all
runnable base files, then durably publishes their selectors together. User
data, installed packages and `/apps` stay in place. Keep the original base
intact: it is the independent recovery system. There is no automatic deletion
of version directories.

Confirmation requires `health` during the current candidate boot. It verifies
the release, checks the filesystem, runs a shell script and tests durable file
replacement. An unvalidated candidate cannot be confirmed.

Desktop launches use [application manifests](../spec/applications.md).
`ps --stats` reports emulated user CPU milliseconds and completed descriptor
I/O word counts. The trusted shell and panel trigger a guest collector that
archives retained crashes in `/logs/crash-0` through `/logs/crash-8`; use
`crashes read <path>` after reboot. Collection is best effort while the session
is running and does not persist a fault if power is lost before collection.

In `debug`, `m app.map` selects the source map, `a .next.tasm` selects matching
compiler assembly, and `v name` inspects a local or parameter's recorded storage.
Stop after its initialization; see [variable-location limits](../spec/debugging.md).
`f helper.t27 4` sets a source-line breakpoint. `n` steps a source range and
`b`, `d`, `l` manage nine one-shot breakpoints.

The ROM records an attempt before entering the candidate. If it is not
confirmed, the following boot falls back to the known-good selection in rescue
mode. A hanging candidate requires a restart; there is no runtime watchdog.
`bootctl rollback` selects the preceding confirmed version for the next boot.
`bootctl rescue` requests the original system, without the desktop panel;
`bootctl resume` clears that request. In rescue, use `fsck`, `cp` and `bootctl`
to inspect, save data and choose a working version. CLI and GUI `--rescue`
bypass even a broken confirmed kernel without depending on that kernel to run
a recovery command.

Durable selection requires a backed drive, just like durable file saves.
Host image repacking refuses images with live boot selectors because repacking
relocates their sector references. Use guest tools for maintenance, or build a
separate image. Storage errors poison the current filesystem session: further
filesystem operations fail and shutdown refuses to export its uncommitted
working image. Every filesystem disk recovers the last committed transaction
before selecting a kernel. Both image builders initialize the required journal;
obsolete disk formats must be rebuilt with current tools.
See [the journal contract](../spec/journal.md) for ordering and the
sector-failure model. A small save writes only changed sectors after the initial
backing checkpoint. Ordinary `fsck` and `fsck repair` advance incrementally;
another writer invalidates their scan and requires a retry. Repair refuses
structural conflicts and can safely leave a reclaimed prefix if cancelled.

### Selected-document delegation

Files opens text documents through `docopen`. This guest broker retains the
selected path and launches Write in its private workspace. The editor receives
a read descriptor through credentialed IPC; saving sends a content descriptor
back for an atomic replacement of that same path. The application cannot choose
a different broker destination or open neighboring files. Save As remains
subject to its own filesystem scope. The SDK client is `sw/ilib/document.t27`.

### Session and image cooperation

The kernel starts the guest `session` service for a graphical boot. It applies
shared settings, starts the panel, and restores the explicitly saved workspace.
Desktop launches belong to the session, so restarting the panel preserves apps.
Use `sessionctl save`, `restart-panel`, `status`, or `shutdown`; shutdown saves
the workspace and requests normal window closure. Unsaved-document decisions
remain interactive; if a window is still open after thirty seconds, shutdown is
cancelled without killing the work. `sessionctl launch /system/program` and
`sessionctl open /system/write /path` use the same managed launch path as Files.
Workspace restoration reopens launch commands with their normal rectangle,
maximized/snapped state and minimized state. It does not reconstruct cursor
positions or replace the editor recovery files. Missing programs/documents fail
individually without preventing the rest of the desktop from starting.

Settings controls the shared background, light/dark appearance and interface
text size through credentialed IPC. It also offers Save workspace and Shut down.
The session owns `/settings/desktop` and `/settings/appearance`; saved launch
commands and geometry live in `/settings/workspace`.
`/services` is publicly readable and protected against restricted writes. The
endpoint record is discovery, not authority: privileged requests require
kernel-supplied administrative peer credentials. The panel acknowledges its first
draw before desktop launch requests proceed. Graphical boot has no initial
terminal; Ctrl+Alt+T opens one. Automatic panel restarts are limited to three
attempts per minute, with a one-second delay, then a recovery terminal opens.
A failed session opens a usable recovery shell. Headless and rescue boot still
start the shell directly.

The launcher lists runnable files with adjacent `.desktop` metadata in `/apps`
and `/system`. The first line is a friendly title (up to 80 characters), the
second a description (up to 161); the executable is the metadata basename.
Search matches either line without ASCII case sensitivity. `.app` manifests
still govern authority, quotas and workspace policy. Adding presentation metadata
does not grant permissions. Short notifications use `session::notify` (at most
27 characters) and appear as dismissible panel messages. The bell recalls the
latest message during the panel's lifetime; blue marks an unread message.

The panel separates Applications and launch shortcuts, running windows, and
system controls. App-specific guest-drawn symbols appear in the launcher and
running tasks. Task order stays fixed while switching windows. Clicking the
focused task minimizes it; clicking a minimized task restores it. More pages
through overflow. The monitor symbol toggles Show Desktop, restoring only the
windows it hid, and the sliders open Settings. Applications also provides
Settings and Shut down actions. Reopening Applications raises its existing menu.

The clock displays UTC time and a Gregorian date. Interactive native graphical
sessions use real elapsed time independently of emulated CPU speed. Numeric
`--time` values and default scripted `--frames` runs remain deterministic.
Timezone selection and a calendar agenda are not implemented. See
[DESKTOP_SHELL.md](DESKTOP_SHELL.md) for this refinement's acceptance evidence.

The shared toolkit supplies nested edge packing, minimum window dimensions,
modal focus, Tab/Shift+Tab navigation and editable proportional text fields.
Fields support selection, clipboard operations, Home/End and word navigation.
The guest renders Inter interface text and Noto Sans Mono document/terminal text
from native coverage data; the bitmap font remains the rescue display. No host
font service draws the desktop. See [GUI.md](GUI.md) for controls and evidence.

View decodes supported PNGs using a 32 KiB DEFLATE history and two scanlines,
with one allocation for the compressed file and one for the final pixels. Its
729-page application budget accommodates ordinary 1920 by 1088 RGB images;
actual capacity still depends on compressed size and available memory. Opening
errors appear in a window instead of disappearing into terminal output.

View also accepts selected-document delegation. Press E to send decoded native
pixels to Paint through a descriptor, preserving the viewer's authority limits.
Pictures beyond Paint's 748 by 384 canvas are refused, never silently cropped.


### Text boundaries and directory search

Native documents contain one Unicode scalar per word. External UTF-8 files
contain one eight-bit octet per word, as do other imported binary files. Use:

```
textconv import external.txt native.txt
textconv export native.txt external.txt
search /directory "needle"
```

Conversion stages a sibling file and replaces the destination only after success.
Malformed UTF-8 (including overlong encodings, surrogates, truncation and values
above U+10FFFF) fails without replacing the destination. The converter preserves
newlines and scalar values; it does not normalize text. `utf8::next` returns a
scalar, -1 at EOF or -2 for malformed input/read failure. `utf8::encode` emits
validated octets. Native indexing remains one word per character.

Write's File menu offers **import UTF-8** and **export UTF-8**. Import creates an
unsaved native document after successful conversion; export writes the external
representation without clearing the native document's unsaved state. Write
rejects embedded NULs. The bundled font covers ASCII and Latin-1; unsupported
characters remain intact in documents and render as `?`. This is not a shaping,
bidirectional-layout or input-method implementation.

Files' **Search contents** button searches the current directory recursively for the
literal, case-sensitive query in its search field. Results appear in a separate
terminal as `path:line`; Files remains usable. Close that terminal to cancel.
`search` skips runnable files, streams content in bounded chunks, yields during
traversal, and reports partial failures with a nonzero exit status. It supports
81 directory levels and paths shorter than 243 characters. Matching does not
apply Unicode normalization or case folding.

Host `do.py install` brings external files in as octets; convert imported text
inside the guest. The [File Transfer GUI](FILE_TRANSFER.md) also offers explicit
UTF-8/native-text conversion in either direction and lossless native-word transfer. Native guest sources and documents must not be mistaken
for UTF-8 octet files.

Desktop document workflows, Trash and recovery, Gemini saved pages, image viewing,
Calculator, Archive Manager and offline Help are documented in
[Working with desktop applications](GUI_APPLICATIONS.md).
