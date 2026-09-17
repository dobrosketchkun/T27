# Guest development workstation

This milestone establishes a guest development workflow: create a multi-file
program, diagnose a failed build, run it, restart, continue editing, and export
an installable package. Guest code performs the workflow. Host tools only build
the initial system and drive verification.

## Implementation order and acceptance criteria

1. [x] Guest build workflow: fail-fast script execution with reliable statuses;
   project creation and one-command build/run; captured diagnostics and opening
   a source location in the graphical editor. Failed builds preserve the last
   working executable. Exercise two source files and a deliberate compiler error.
2. [x] Persistent work: define successful save/sync guarantees; interruption tests
   around allocation, writes, rename and sync; backup/export and recovery checks.
   Reboot the same backed disk and continue the project.
3. [x] Useful failures: executable, fault and instruction address remain visible;
   retain guest-generated source maps for address lookup; expose process resource
   use and exhaustion. An application crash must leave the workspace usable.
4. [x] Application contract: document tested arguments, streams, errors, resource
   limits and executable version rules. Reuse library routines for project and
   package I/O; provide a small runnable example.
5. [x] Local packages: versioned manifest, files and dependencies; install/remove,
   preserve user data, and rollback of an upgrade. Reject malformed paths and
   incomplete packages before changing an installed version.
6. [x] End-to-end verification: create/edit/build/fail/diagnose/fix/run, restart,
   package/install/upgrade/rollback; run existing regression suites and full guest
   reproduction. Record instruction counts, limitations, and commits here.

Each checked item requires implementation and executable verification. This is
a bounded workstation milestone, not a claim of POSIX compatibility, production
security, a network package registry, or a full graphical IDE. Existing editor,
terminal, compiler and assembler remain the building blocks. Commit tested
increments throughout; do not silently mark deferred work complete.

## Decisions

- Start with line-oriented build scripts and a small guest project command.
  Avoid a dependency graph engine until real build times justify it.
- Preserve a successful executable until compilation and assembly both succeed.
- Keep diagnostic/source-map formats explicit so terminal and graphical tools
  can consume the same data.
- Keep project files separate from installed package files and package metadata.
- Backed disk sync commits an image; unsynced changes need not survive a crash.

## Validation record

The guest workflow now uses `project`, `sh -e`, `write --line`, `locate`,
`resources`, and `pkg`. Usage and the precise contracts/limitations are in
[APPLICATIONS.md](APPLICATIONS.md). The earlier reliability baseline remains in
[RELIABILITY.md](RELIABILITY.md).

The end-to-end guest scenario creates a two-source application, preserves its
working executable after a compiler error, survives a process crash, resolves
that crash to its source line after reboot, edits sources in `ed`, exports,
installs, upgrades, rolls back, removes, and restores an exported project.
Malformed-package cases cover truncation, unsafe paths, duplicate files, missing
dependencies, invalid app headers and trailing data. Separate loader cases
reject stale versions, bad load/entry addresses and oversized payloads without
faulting the kernel. Dependency activation and later dependency removal are
also exercised.

Graphical verification caught and fixed selection left behind by a source-line
jump. Checked file replacements cover copying to self, directories, and full
disks. Power-cut tests terminate the emulator without its shutdown writer,
then boot only the persisted image and require a sound filesystem and complete
old/new document. They cover allocation, write, close, rename, successful sync,
and timed interruption during repeated flushes.

Implementation limits are deliberate and visible: separate editor windows,
space-separated script arguments, bounded documents, unsigned local packages,
exact direct dependencies, retained package versions after removal, and no
source-map/executable transaction. Linux CI has been configured but not run
locally. These are not claims of a production OS or a full graphical IDE.

Final Windows validation (September 17, 2026):

- Generated contracts match; 92 Rust and 88 Python tests pass (the existing
  long-running Rust soak is ignored).
- All 13 conformance cases execute all 35 instructions. All 41 graphical cases
  pass across the full run and targeted reruns. Two scrolling expectations were
  updated for the newly installed commands; source jumping and the complete
  `project fix` diagnostic-to-editor path also pass.
- All five network scenarios, editor/network/file reliability fixtures, nine
  RSA vectors, 49 independent semantic results on each compiler, assembler and
  compiler comparisons, disk creation, WASM execution and compiler self-hosting
  pass.
- The expanded workstation scenario passes, including restoration of the
  original source while the working project retains its newer edits. Nine
  abrupt-termination trials leave complete documents and sound filesystems.
- A cold boot plus the two-source guest build executes 143,595,881 instructions;
  its regression ceiling is 500,000,000. This includes boot, shell, compilation,
  assembly, source-map output and sync, not just the compiler. Counts are recorded
  in `build/workstation-build.stats`; this is not a host-time guarantee.

Evidence is in ignored `build/workstation-full.log`,
`build/workstation-final.log`, `build/workstation-screen-final.log`,
`build/workstation-diagnostic-screen.log`,
`build/powercut-final.log`, `build/workstation*.out`, and
`build/workstation*.stats`. The original full-run log preserves the two outdated
screen expectations; the targeted screen log records their corrected results.
Full guest reproduction passed: 46 images from 115 source files, executing
16,347,274,885 instructions in 321 seconds. The 28,697,814-byte result matches the
fresh host reference exactly and boots successfully. The earlier full-run log
still ends with `FAILED: screen` because it retains the two expectations later
corrected and rerun; every verification stage has passed.
