# OS maturity implementation plan

This is the historical record of the preceding milestone. Current authority,
heap reclamation, package ABI and recovery contracts are documented in
[DEPENDABILITY.md](DEPENDABILITY.md) and [APPLICATIONS.md](APPLICATIONS.md).

This follows the completed workstation milestone. All six workstreams below
are authorized; an unchecked item remains outstanding until implementation and
executable verification are recorded here. Commit tested increments.

## Sequence and acceptance criteria

1. [x] Memory and process lifecycle: reusable, coalescing user allocation with
   a recoverable allocation interface; audit kernel exhaustion and teardown;
   repeated allocation and process cycles, including crashes and resource
   exhaustion, must reclaim resources without corrupting surviving processes.
2. [x] Storage recovery: specify and implement coordinated multi-file commits
   for project executable/maps and package activation; guest integrity/recovery
   tooling; interrupt commit boundaries and verify complete old/new states.
3. [x] Guest debugging: function-aware maps, retained register/crash reports,
   bounded stack inspection, then guest-controlled breakpoints and stepping.
   Diagnose a deliberately failing program entirely from guest tools.
4. [x] Shell and terminal: quoting/escaping, environment variables, exit status,
   foreground groups and cancellation. Test spaced arguments, pipelines and
   interruption with descriptor/process cleanup and a responsive prompt.
5. [x] Editing: multiple buffers, search/replace, stronger undo, unsaved-work
   recovery and larger documents. Test session restart, independent buffer
   histories and capacity/error paths without losing source text.
6. [x] Application lifecycle: explicit SDK/API versions, dependency conflict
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

## Implementation and targeted verification

- **Memory/processes:** coalescing user allocation, recoverable try_alloc(),
  transactional kernel heap growth, direct-child waiting, orphan reaping and
  idempotent termination. Tests cover 300 allocation cycles, 120 kill/reap
  cycles, 60 orphan cycles, faults, descriptor/process exhaustion and restoring
  the free-page count after failed physical allocation under constrained RAM.
- **Storage:** REPLACE_FILES preflights up to nine sibling file replacements
  before a single commit/sync. Project executable/maps and package activation
  pointers use it. Fourteen power-cut trials verify complete old/new documents
  and paired files. Guest fsck uses bounded traversal and refuses unsafe
  reclamation when directory cycles, shared chains or malformed chains exist.
- **Debugging:** version-2 maps include containing symbols; nine retained crash
  reports include registers and bounded frame chains. Guest crashes saves/reads
  reports across reboot. Guest debug launches a stopped child, reads registers
  and memory, installs one-shot breakpoints, and steps instructions and calls.
  Kernel tests cover stepping a syscall; the CPU test proves kernel instructions
  do not consume a user step. Exiting a debugger terminates traced children.
- **Shell:** shared quoted/escaped argument parsing, literal variable expansion,
  independent inherited environments, exit status and foreground job groups.
  The graphical test cancels a live pipeline with Ctrl+C, verifies its children
  disappeared, then executes another command. Queued keyboard events now retain
  their own modifiers, fixing text loss before control shortcuts.
- **Editing:** three buffers with independent caret/selection/undo, 2,187 lines,
  literal replace-all with capacity preflight and complete-group undo eviction.
  Idle/switch recovery checkpoints preserve unsaved text. Guest tests cover
  buffer isolation, overflow and undo; a graphical test switches back to the
  first buffer, checks both recovery files, then reads one after reboot.
  Opening under exhausted address space preserves dirty text and undo history;
  freeing memory permits a successful retry. Startup allocation also uses its
  graceful error/fallback paths.
- **Packages:** format 2 records the SDK/API epoch. Reverse dependency checks
  refuse incompatible activation/removal. pkg check validates an active package;
  pkg prune removes an explicitly named obsolete version, protecting active and
  rollback versions. The workstation workflow covers these operations together
  with export, restoration and preservation of working source files.

## Final validation

The integrated run in build/maturity-final.log reports `ok (full)`:

- 14 generated files current; 94 Rust tests passed (one existing soak ignored)
  and 88 Python tests passed.
- 13 conformance cases covering all 35 instructions, 41 graphical cases and
  five network scenarios passed.
- Guest reliability, nine RSA vectors, 49 semantic results on both compilers,
  workstation/package operations, shell, crash reports, graphical cancellation
  and editor recovery, filesystem repair/refusal, and 14 power-cut trials passed.
- Guest assembler/compiler comparisons, image construction, WASM execution and
  byte-identical compiler self-hosting passed.
- Full guest reproduction built 48 images from 126 source files, executed
  18,265,626,815 instructions, produced an identical 28,697,814-byte disk, and
  successfully booted it.

The final editor allocation fix passed the targeted guest regression in
build/editor-allocation.log and graphical cancellation/buffer recovery rerun in
build/maturity-final-gui.log. Reproduction of the final sources also passed:
48 images from 126 source files, 18,265,662,579 instructions in 429 seconds,
an identical 28,697,814-byte disk, and successful boot. Its record is
build/maturity-final-rebuild.log. These checks ran locally on Windows; remote
CI and other host platforms were not run in this milestone.

build/maturity-full.log is an intermediate run whose later stages mixed cached
contracts with subsequent syscall edits. It is retained for diagnosis and is
not final evidence.

## Deliberate limits

This milestone does not imply production security or POSIX compatibility.
Freed user blocks are reused, but pages return to the kernel only at process
exit. The shell has nine variables (23-character names, 56-character values),
nine pipeline stages and no suspend/resume, conditionals or command substitution.
The debugger has one one-shot breakpoint, manual source lookup, and no variable
expressions or reverse execution. Frame inspection may stop early on assembly
or damaged stacks; crash reports require explicit saving to survive reboot.

The editor keeps three buffers, 2,187 lines and 242 characters per line.
Recovery preserves checkpointed text, not undo history or original pathnames;
changes after the last successful checkpoint can be lost. One action larger
than the undo journal cannot be undone. Package archives remain unsigned,
dependencies are exact direct versions, and pruning is explicit rather than
an automatic garbage collector. Existing version directories are immutable by
convention. Multi-file replacement is for closed regular sibling files, not a
general transaction over arbitrary directory operations.
