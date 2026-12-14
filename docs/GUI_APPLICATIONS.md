# Working with desktop applications

Open **Applications** to find Files, Write, Browse, View, Calculator, Archive
Manager, Help, Settings and Tasks. Press **F1** inside an application for its
searchable offline guide. The application policy launcher remains the normal
entry point; Calculator and Help also work with restricted application rights.
Paint remains a small drawing tool. Chat provides local messaging; File Transfer exchanges files and folders with the host.

![Searchable offline desktop guide](screenshots/help.png)

## Documents and folders

Files has Back/Forward (also Alt+Left/Right), clickable ancestor breadcrumbs,
bookmarks in Places, Recent documents, filename filtering and three sort orders:
name, largest file first, and reverse name. Folders stay above files. Ctrl+L
focuses the location; Ctrl+F focuses the filter. Search contents starts the guest
recursive search command in a terminal that can be closed to cancel it.

Files sorts and filters a complete folder listing in memory. Selected items
stay selected when their rows move. Filtering drops items that become hidden
from the selection. Press F5 to read changes made by another application.
Refreshing clears the selection and keeps the search text. Before renaming,
moving, trashing, restoring or permanently deleting a selected item, Files
compares its current directory metadata with the displayed entry. A cut
keeps that snapshot across navigation. If the source has changed or gone
missing, refresh and select again. Completed moves in a batch stay completed.

These checks can miss replacements with identical metadata or changes
between the check and the operation. For folders they cover the selected
entry only. Avoid editing a directory tree during recursive deletion.

Click selects; Ctrl-click toggles; Shift-click selects a range; Ctrl+A selects
all. Copy/Cut/Paste also have Ctrl+C/X/V shortcuts. A batch holds at most 27
paths. Paste targets the selected folder, or the current folder when no folder
is selected. Existing destination names are refused. File copies use checked
staging and show word progress; recursive directory copies run the existing
`cp -r` command. Escape cancels. Completed items stay completed; an interrupted
new directory copy can leave a partial new directory. Moves use checked rename
and sync. The operation owns its selected paths until completion or cancellation.

Delete moves selected items into `/trash`. Each generated item directory has an
`origin` file containing the original absolute pathname and `content` containing
the original file or directory. The origin is saved before renaming the content.
Open Trash, select an item directory and choose **Restore from Trash**. Restore
refuses an occupied original path or a missing parent folder. Failed operations
can leave empty records; content is never discarded to resolve a collision.
**Delete permanently** in the context menu, or Shift+Delete, asks first and
cannot be undone. Cancelling permanent deletion stops remaining work; it cannot
bring back items already removed.

The context menu also offers Properties, Open With, Rename (F2) and New folder
(F7). Open With applies to that opening. Persistent filename rules are still
`/system/openwith`, overridden by `/openwith`. `.t27ar` files open Archive Manager.
Selected text documents and pictures retain the existing document-broker
confinement; opening one document does not grant access to its neighboring files.

Open/Save dialogs use a dedicated output pipe, preserving the clipboard. Open
requires an existing file; Save asks before replacement. Save dialogs explain the
format: Write uses native `.txt` (or UTF-8 `.txt` for Export), Paint writes `.png`,
and Browse suggests `.gmi`, `.txt`, `.png`, `.jpg` or generic `.bin` according to
the response. A suffix is added when the basename has no dot; explicit extensions
are preserved. Changing a suffix does not convert the file format. Archive
creation similarly adds `.t27ar` when omitted. Folder selection returns
the current browsed folder. Recent files are available in the picker as well as
Files. Most input fields hold 80 characters. Archive Manager's path fields
accept the full filesystem limit of 242 characters. For shorter fields,
browse to the folder first.

Files grows its listing to fit the directory. If memory is tight, it can
still show 243 matching entries and scans the folder again as the filter
changes. A status message indicates omitted matches. The sidebar shows up to
81 rows across six directory levels. The location field and ancestor buttons
remain available beyond those limits. There are
27 history entries, 27 bookmarks and 27 recent documents. The last successful
writer wins if multiple Files windows update bookmarks concurrently.

## Write

Three visible document tabs expose the existing independent buffers and undo
histories. A star marks unsaved text. Ctrl+N creates a document, Ctrl+O opens,
Ctrl+Tab switches and Ctrl+W closes a saved buffer. Ctrl+S saves; File offers
Save As. A failed Save As keeps the old document identity and the unsaved text.

Line numbers are on initially. Their right-aligned gutter uses the number of
digits in the document line count plus one space, growing and shrinking as
lines are added or removed. View toggles numbers, wrapping and automatic
indentation; Tab inserts four spaces and Enter retains leading spaces. Ctrl+F
finds, F3 finds the next match, Ctrl+H replaces all, and Ctrl+G goes to a line.
These commands are also in Edit. The status explicitly identifies native text;
File offers UTF-8 import and export for external octet files.

**Recover...** opens the existing recovery folder and loads a selected checkpoint
as a new unsaved copy. Save As chooses its destination. The original checkpoint
is retained. Checkpoints preserve text, not undo history or the original path;
changes since the last successful checkpoint may be lost. Closing still asks
Save/Discard/Keep editing for each dirty document.

## Browse and View

Browse remains a Gemini reader. Back and Forward retain navigation history;
Bookmark and Bookmarks persist up to 27 locations in its own workspace. Delete
in Bookmarks removes a location. Save page writes the exact response octets with
checked replacement. Unsupported media responses can be saved without being
rendered as text. Responses over 200000 octets and failed reads are rejected,
never reported as complete truncated downloads. Fetching remains synchronous
with network timeouts; this is not a background download queue.

Open local reads a saved UTF-8 Gemini page. Its address is `local:/absolute/path`;
relative links resolve beside that file and absolute Gemini links use the
network. The status distinguishes local pages and remote responses. Rendering
decodes UTF-8 while preserving original octets for saving. Invalid UTF-8 or
layout overflow produces an explicit message and the original response remains
saveable. History holds 64 entries; layout holds 6000 lines and 800 links. TLS
certificate pinning retains its existing first-use trust model.

View has Fit, 1:1, +/- zoom, clockwise Rotate, Properties and Previous/Next.
Arrows and wheel pan. Rotation changes the view, not the file. Folder navigation
visits lowercase `.png`, `.jpg` and `.jpeg` names in lexical order, wrapping at
an end. Delegated documents deliberately cannot browse their neighbors; open
View directly on an image when folder navigation is wanted. E sends pixels to
Paint, whose 748 by 384 canvas limit still applies.

Scaling uses nearest-neighbor sampling at 1–800%; Fit never enlarges a small
picture. Each dimension is limited to 4096 pixels, also subject to memory.
Decoders release transient buffers between images; a failed neighboring-image
load retains the current picture. Baseline JPEG and non-interlaced eight-bit PNG
retain their existing format restrictions.

## Calculator and Archive Manager

Calculator accepts parentheses, unary signs, `+ - * / % ^`, `ans`, `pi`, `sqrt`,
`abs`, `sin`, `cos`, `ln` and `exp`. Angles are radians. Arithmetic uses checked
fixed point with three decimal places and a magnitude limit of 999999.999;
scientific functions are approximations at that precision, not arbitrary
precision mathematics. Integer powers range from -27 through 27. Errors leave
the last successful answer intact. The last 27 calculations can be reused;
Copy result copies the decimal value.

`0t1T0` is balanced ternary: digits `1`, `0`, `T` represent +1, 0, -1. The
secondary display shows the result's integer part, truncated toward zero, in
that notation. Decimal/native character representation is separate from the
machine's trit arithmetic.

Archive Manager inspects, creates and extracts the existing native archive
format using `/system/archive`. Choose an existing archive to inspect/extract;
enter a new archive pathname to create. Choose an existing source folder, or
type a **new** destination folder for extraction. Creation asks before replacing
an archive. Extraction never overwrites an existing destination directory.
While the command runs, the path fields and both pickers are disabled.
Progress shows the operation and elapsed time. Inspection also shows the
number of entries received after checksum validation. Results and errors
stream directly from the command. The list grows with available memory.
If it cannot grow, the window marks the listing incomplete. Use
`archive list` in Terminal to see the rest.

Press **Escape** or choose **Cancel** to stop the worker. Completed extracted
files or staging files can remain. Focus returns to the previous control.
If the command has already finished, its actual result is shown.

The native archive checksum detects accidental corruption; it is not a
signature. There is no compression. Keep the archive outside the source folder,
and export a backup off the guest disk: a second file on the same disk is not
an independent backup.

## Settings, Tasks and shared behavior

Settings groups appearance and session actions and exposes free disk sectors
and physical pages, with Refresh storage and Open Tasks. Tasks shows selected
process pages, descriptors, CPU time and native-word I/O counts. Force stop
requires a decision and may lose unsaved work; normal window closure is preferable.

In a dialog, **Tab** and **Shift+Tab** cycle through visible, enabled
controls. **Enter** activates the focused button or submits the field.
**Space** activates a focused button. **Escape** or the window's Close
action dismisses the active prompt first. Closing a nested confirmation
returns focus to the previous dialog. In Paint's canvas size prompt, the
order is width, height, OK, Cancel.

The toolkit supplies keyboard focus, shared fields/clipboard, modal decisions,
consistent icons and empty states. Help, Calculator and Archive Manager have
native guest-drawn icons in the launcher and panel. Help is shipped as native
text in `/system/desktop-help`; no host browser or online documentation is needed.

## Chat and simulator windows

Chat exchanges short messages with other T27 simulators on the same configured
local network. It is not an Internet messenger. Its launcher policy grants
network access; without a link, the window explains the offline state instead
of silently exiting. Send is disabled until a link is configured and Chat is
reopened. A second Chat on the same machine explains that its port is busy.
To connect a pair, give one simulator `--net 9001 --net-peer 9002` and the other
`--net 9002 --net-peer 9001`, using separate disk images. The guest `net` command
shows the link configuration.

Guest windows can extend beyond the left, right and bottom edges. A section of
the title bar remains reachable for dragging them back. Releasing the pointer
at the very edge still snaps left/right or maximizes at the top; release slightly
inside the edge to leave a window partially outside the display.

Resizing the simulator scales the guest framebuffer to fit the host window,
preserving its aspect ratio, with centered margins where necessary. Mouse
coordinates use the same transform. The guest resolution remains 1280 by 720;
this scales its presentation rather than changing the emulated display mode.
Saved emulator screenshots retain the native guest resolution.

## Input while an application is busy

Held keys have bounded repeat queues. Releasing Enter, Backspace or another key
cancels pending repeats; an edit already in progress may finish. Ordinary typing
is preserved, including repeated characters entered as separate presses.

Browse ignores page clicks, scrolling and typing during a load instead of
replaying them onto the completed page. Fresh input works once loading finishes.
Loading remains synchronous. See [INPUT_RESPONSIVENESS.md](INPUT_RESPONSIVENESS.md)
for the device, kernel and application contracts and regression checks.

## File Transfer

Open File Transfer from Applications, then open `t27-transfer.exe` on Windows (or `transfer.cmd` in the checkout). The host app uses native Windows pickers to add files and folders to a send package. Its separate Receive tab downloads guest selections to a natively chosen Windows folder. The guest window shows activity and has **Open local folder** and **Stop sharing** controls. See [File Transfer](FILE_TRANSFER.md) for representation choices, conflict behavior and limits.
