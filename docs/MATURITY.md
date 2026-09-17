# OS maturity implementation plan

This follows the completed workstation milestone. All six workstreams below
are authorized; an unchecked item remains outstanding until implementation and
executable verification are recorded here. Commit tested increments.

## Sequence and acceptance criteria

1. [ ] Memory and process lifecycle: reusable, coalescing user allocation with
   a recoverable allocation interface; audit kernel exhaustion and teardown;
   repeated allocation and process cycles, including crashes and resource
   exhaustion, must reclaim resources without corrupting surviving processes.
2. [ ] Storage recovery: specify and implement coordinated multi-file commits
   for project executable/maps and package activation; guest integrity/recovery
   tooling; interrupt commit boundaries and verify complete old/new states.
3. [ ] Guest debugging: function-aware maps, retained register/crash reports,
   bounded stack inspection, then guest-controlled breakpoints and stepping.
   Diagnose a deliberately failing program entirely from guest tools.
4. [ ] Shell and terminal: quoting/escaping, environment variables, exit status,
   foreground groups and cancellation. Test spaced arguments, pipelines and
   interruption with descriptor/process cleanup and a responsive prompt.
5. [ ] Editing: multiple buffers, search/replace, stronger undo, unsaved-work
   recovery and larger documents. Test session restart, independent buffer
   histories and capacity/error paths without losing source text.
6. [ ] Application lifecycle: explicit SDK/API versions, dependency conflict
   reporting, obsolete-version cleanup and coordinated resources. Test upgrade,
   rollback/removal, recovery and preservation of user data.

## Implementation discipline

- Specify cross-zone contracts in spec/ and regenerate derived files.
- Implement system behavior in guest code; host code only builds and tests it.
- Keep failure contracts explicit. Resource limits and unsupported operations
  must produce errors rather than partial success.
- Use targeted guest regression tests per increment, then complete regression
  suites and byte-identical guest reproduction after integration.
- Record measured results and remaining limitations, rather than treating
  presence of a command or a happy-path demonstration as completion.

## Progress

Implemented reusable, splitting/coalescing user allocation and try_alloc(),
which returns zero on invalid size or exhaustion. free(0) is harmless; other
pointers must come from allocation. Pages remain mapped for reuse until exit.
Kernel failed heap growth now rolls back pages and empty tables; repeated kill
does not corrupt the live count, wait is restricted to direct children, and
orphan completion releases its process slot.

Targeted guest verification passes: 300 varied-size allocation/free cycles
without heap growth, 120 spawn/kill/reap cycles with files open, 60 orphan
cycles, fault cleanup, pipe reuse, and failed physical allocation with limited
RAM restoring the free-page count. The broader lifecycle workstream remains
open for process-slot/descriptor exhaustion, graphical/network cleanup and
integrated sustained-operation coverage. Later workstreams remain pending.

Coordinated replacement is implemented as REPLACE_FILES (ISA 2.3). It preflights
up to nine distinct regular-file sibling replacements without allocation, then
commits them and syncs. Project executable/maps and package current/previous
pointers now use it. Package removal stores an empty current pointer; rollback
swaps current and previous. Broader recovery tooling remains outstanding.

Validation: guest replacement tests cover missing inputs, held destinations,
overlapping names, existing and absent destinations. The workstation workflow
passes (cold build 153,830,408 instructions). Fourteen power-cut trials pass,
including cuts before/after the pair commit and timed cuts during it; both files
always agree, and guest fsck reports sound disks. Timed pair cuts observed the
old pair; the post-commit checkpoint observed the new pair.

Shell increment: shared quoted/escaped argument parsing, quote-aware operators,
redirection preserving subsequent arguments, decoded echo arguments, and quoted
editor/project paths. Both interactive and script commands validate syntax.
Background tracking now covers all process slots. Guest parser and complete
shell/file tests pass; editor/network/files/memory/lifecycle regressions pass.
Environment inheritance and foreground cancellation remain outstanding.

Debugging increment: the kernel retains the last nine crashes, including cause,
value, registers, process name and up to sixteen validated frame-chain return
addresses. Guest crashes can display, save and read reports after reboot.
Source maps now include the containing nonlocal symbol (function for compiled
code); locate reads version 2. Guest lifecycle/report/reboot and workstation
tests pass; all 92 Rust tests pass, with the existing soak ignored. Breakpoints
and stepping remain outstanding. A dedicated TRAP_TEMP system register removes
the trap stub's short-address limit as the kernel grows.

Editor increment: three independent buffers, Ctrl+N/Ctrl+Tab/Ctrl+W, 2,187-line
documents, literal replace-all with capacity preflight, whole-group undo
eviction, and idle/switch text recovery checkpoints. Guest tests verify buffer
isolation, recovery-file loading, capacity refusal, replacement/undo and
retention of recent complete undo groups. Existing document reliability passes.
Full graphical and integration validation is in progress. Recovery does not
retain original pathnames or undo history, and only checkpoints completed before
an interruption are durable.

Package lifecycle increment: archive format 2 declares the SDK/API major/minor
version; mismatches fail before extraction. Active reverse dependencies block
incompatible activation/removal. pkg check validates an active executable and
dependencies; pkg prune removes an explicitly named obsolete version while
protecting current/previous. The workstation scenario verifies these paths.

Shell environment increment: nine inherited variables per process, independent
child copies, set/unset, $NAME and $? expansion. Expansion remains literal and
cannot inject shell operators; single quotes suppress it. Guest inheritance,
parent isolation, unset and status tests pass.

Validation note: build/maturity-full.log contains an intermediate broad run.
Its later stages mixed cached generated contracts with subsequent syscall edits
and are not final evidence. Repeat the broad run with final contracts fixed.
