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

Planning: repository and prior workstation validation reviewed. Start with
user allocation, whose free() is currently empty, then kernel cleanup and
exhaustion. Later workstreams remain pending.
