# Desktop shell refinement

Make the existing graphical desktop feel deliberate and useful. All interface
rendering and behavior remain guest code. No compatibility layer or pretend
hardware indicators; everyday applications remain a separate discussion.

- [x] Shared application symbols on buttons, launcher rows and running tasks.
  Preserve labels, keyboard operation, light/dark contrast and focus states.
- [x] A recognizable Applications button, compact launch shortcuts, separated
  running tasks with minimize/restore, and a right-hand system area. Keep every
  window reachable when the panel overflows.
- [x] Main menu with search, application details and direct Settings access.
  Retain notifications without losing them after the transient announcement.
- [x] A real interactive wall clock, explicit UTC presentation and a date view.
  Scripted runs and explicitly supplied epoch times remain reproducible.
- [x] Exercise real guest input, overflow, notifications, clock/calendar edges,
  both themes and idle cost. Refresh actual screenshots and user documentation.

Commit tested increments. Record evidence and remaining limitations here.

## Behavior and boundaries

The right-hand symbols are notification recall, Show Desktop and Settings.
The clock always shows its UTC label and Gregorian date. The launcher has
per-application symbols, search, descriptions, Settings and Shut down. Reopening
the menu raises the existing window. Switching tasks does not reorder buttons.
Show Desktop restores only the windows it hid; previously minimized windows stay
minimized. Executable basenames replace truncated paths in process displays, so
running-window icons remain recognizable when documents are renamed.

Icons are guest-drawn geometry, shared across list rows and buttons, with a
generic symbol for other programs. Notifications retain only the latest message
until the panel restarts. There is no persistent notification center, timezone
selector, calendar agenda, or simulated battery/audio/network status. The clock
change applies to the native graphical frontend; explicit numeric epochs,
scripted runs and restored snapshots keep their deterministic timeline.

Everyday applications remain deferred for a separate discussion of specifics.

## Verification

- 42 screen cases, 115 Python tests and 100 Rust tests pass (one existing Rust
  test ignored). All 14 generated specification files are current.
- Actual guest input verifies notification recall, overflow, focused-task
  minimize/restore, Show Desktop preservation of pre-minimized windows, singleton
  Applications, menu shutdown/reboot and app-specific running-window icons.
- Gregorian date checks cover the epoch, the preceding day, the 2000 leap day,
  and the non-leap century 2100. A fixed 2026 epoch renders the expected UTC time
  and date. The RTC test advances emulated time independently of wall time and
  checks deterministic snapshot restoration.
- Graphical launch/edit/save, unsaved changes, keyboard settings, dark reboot,
  session authority, panel restart and saved window geometry all pass.
- Idle cost: 2,398.6 guest instructions/frame (limit 3,000). Worst measured editor
  redraw under filesystem load: 208.676 emulated ms (limit 250 ms), across 26 keys.
- All ten README screenshots were refreshed from actual guest rendering. Their
  recipe supplies a fixed epoch for reproducible, representative clock display.

- Full guest rebuild: 56 images from 160 source files, 650 seconds, byte-identical
  86,093,442-byte disk. The final session correction was then compiled and
  assembled inside that guest-built system; its complete disk also matches the
  final host build byte for byte. Both terminal boot and graphical launch of
  Settings with the expected clock/date pass on the final guest-built image.

Completed and verified on 2026-09-19.
