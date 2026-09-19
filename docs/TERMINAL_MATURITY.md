# Terminal maturity implementation

The objective is an independently useful guest terminal: inspect large output,
edit source, compare changes, copy and back up projects, and automate the work.
All application behavior runs in the guest. No compatibility layer is required.

## Ordered milestones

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
- Installed `manual` reference and initial `pager` implemented.
- head/tail/sort/uniq/cut/tee, composable search, cmp/diff implemented.
- Recursive cp/rm, directory destinations and multi-source cp/mv, find implemented.
- `tests/reliability/terminal.py` passes guest pipelines, error statuses, write
  failure, recursive copy/removal and self-copy/root-removal rejection.
- Remaining: editor, archive/restore, shell automation/ergonomics, expanded UI
  tests, integration documentation and full/self-hosted build validation.
