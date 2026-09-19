# Terminal maturity implementation

The objective is an independently useful guest terminal: inspect large output,
edit source, compare changes, copy and back up projects, and automate the work.
All application behavior runs in the guest. No compatibility layer is required.

## Ordered milestones (implemented)

1. Trustworthy basics
   - Shared checked stream operations, consistent usage and exit conventions.
   - Repair cat/wc/rm and shell help; audit path bounds and error propagation.
   - Installed, searchable command reference separating tools from services/probes.
   - Pager supporting files and piped input, scrolling and search.
2. Productive terminal
   - Full-screen editor with navigation, selection, search/replace, undo and safe save.
   - head, tail, sort, uniq, cut, tee and composable text search.
   - File discovery, recursive copy/removal, directory destinations and overwrite policy.
   - diff and exact comparison.
3. Independent daily use
   - Documented native archive format; create/list/extract with safe paths and restore tests.
   - Script arguments, conditionals, loops and conditional command execution.
   - Completion, persistent history, job inspection/waiting; assess foreground control
     against the kernel process/terminal contract before promising suspend/resume.

## Contracts and acceptance

Text tools process native character words; binary tools preserve native words.
Diagnostics go to stderr. Success is 0, ordinary failure is nonzero; search and
comparison use 1 for no match/difference and 2 for operational errors.
Bounds are explicit errors, never silent truncation. Mutating tools preserve the
old destination until a complete replacement is ready where the filesystem API
supports it. Recursive operations reject copying a directory into itself.

Each milestone receives guest execution tests, documentation and a commit.
Final checks include a complete build, relevant reliability suites and guest
self-hosting validation. Status below records evidence, not intended capability.

## Progress

- Plan recorded in commit 2ae3d2e.
- Checked command I/O and argument parsing; cat/wc repaired; rm path bounds fixed.
- Installed searchable `manual` reference and scrolling/searchable `pager` implemented.
- head/tail/sort/uniq/cut/tee, composable search, cmp/diff implemented.
- Recursive cp/rm, directory destinations and multi-source cp/mv, find implemented.
- `tests/reliability/terminal.py` passes guest pipelines, error statuses, write
  failure, recursive copy/removal and self-copy/root-removal rejection.
- Full-screen edit, archive/restore and shell automation/ergonomics implemented.
- Editor model, selection/undo/save tests and real graphical editor/piped-pager
  tests pass. Graphical checks caught and fixed Ctrl-letter and paging-key delivery.
- Script tests cover nested if/for/while, positional arguments and guarded failures.
- ABI 1.6 identifies the extended terminal contract; obsolete binaries are rebuilt.
- Expanded edge cases pass: 30-level directory trees, archive traversal rejection,
  final partial lines, embedded NUL rejection, read/write failures, dollar-bearing
  completion names, retained completed-job statuses and editor memory exhaustion.
- Conformance and desktop screen checks pass; desktop idle remains about 2401
  instructions/frame. ABI rejection and guest reliability checks pass.
- Ctrl+C clears queued application input and restores a usable terminal after an
  interrupted full-screen application. Graphical tests cover this and pager keys.
- Full reproduction uncovered a settings-directory/output-name collision. The
  guest build now runs fail-fast in /build. The corrected reproduction passed.
- All three milestones and their acceptance checks are complete. See TERMINAL.md
  for explicit bounds and unsupported suspend/resume.
- Foreground transfer and suspend/resume were assessed: the current kernel only
  supports cancellation. This implementation provides jobs/wait with retained
  statuses; it does not claim suspend/resume.

## Final verification — 2026-09-19

- 14 generated files current; 100 Rust tests passed (one ignored), 115 Python
  tests passed. The Python run reported only an existing cache-write warning.
- Conformance passed with all 35 instructions covered; all desktop screen cases
  passed. Existing desktop workflows measured 2400.7 instructions/frame at idle.
- Guest reliability, shell quoting, recursive search, ABI rejection, graphical
  cancellation/recovery and the four new terminal suites passed. The editor was
  tested with exhausted allocation space; failed edits/cuts preserve its buffer.
- The guest rebuilt 70 images from 181 source files in 753 seconds. Its complete
  86,093,442-byte disk matched the host reference and booted successfully.
- The final job-argument validation correction was then compiled and assembled
  by that guest-built toolchain. The resulting complete disk again matched the
  current host reference byte for byte, booted, rejected `wait invalid`, and
  continued executing commands.

Evidence is retained under build/: terminal-fast.log, terminal-final-checks.log,
terminal-final-graphics.log, terminal-remaining.log, terminal-reserve-final.log,
terminal-editor-final.log, terminal-shell-final.log, terminal-abi.log,
terminal-rebuild-final.log and terminal-complete.log. The final guest-built
image is build/terminal-complete/rebuilt.timg. The ordinary build/kernel.timg
contains the identical current reference image.
