# Guest development workstation

The next milestone is sustained development inside T27: create a multi-file
program, diagnose a failed build, run it, restart, continue editing, and export
an installable package. Guest code performs the workflow. Host tools only build
the initial system and drive verification.

## Implementation order and acceptance criteria

1. [ ] Guest build workflow: fail-fast script execution with reliable statuses;
   project creation and one-command build/run; captured diagnostics and opening
   a source location in the graphical editor. Failed builds preserve the last
   working executable. Exercise two source files and a deliberate compiler error.
2. [ ] Persistent work: define successful save/sync guarantees; interruption tests
   around allocation, writes, rename and sync; backup/export and recovery checks.
   Reboot the same backed disk and continue the project.
3. [ ] Useful failures: executable, fault and instruction address remain visible;
   retain guest-generated source maps for address lookup; expose process resource
   use and exhaustion. An application crash must leave the workspace usable.
4. [ ] Application contract: document tested arguments, streams, errors, resource
   limits and executable version rules. Reuse library routines for project and
   package I/O; provide a small runnable example.
5. [ ] Local packages: versioned manifest, files and dependencies; install/remove,
   preserve user data, and rollback of an upgrade. Reject malformed paths and
   incomplete packages before changing an installed version.
6. [ ] End-to-end verification: create/edit/build/fail/diagnose/fix/run, restart,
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

Implementation in progress. The completed reliability baseline is recorded in
[RELIABILITY.md](RELIABILITY.md).
