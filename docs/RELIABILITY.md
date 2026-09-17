# Reliability implementation plan

This is the active work plan following the September 2026 code review.
`PROJECT.md` remains the charter; `ROADMAP.md` preserves the development history.
Changes are committed in tested, reviewable groups. A checked item means its
implementation and relevant regression checks are complete.

## 1. Preserve guest files

- [x] Make rename-to-self a no-op by resolved identity; reject directory cycles.
- [x] Make replacement allocation failure preserve both source and destination.
- [x] Save editor documents through a temporary sibling; check complete writes.
- [x] Reject document capacity overflow without silently losing text; preserve undo.
- [x] Cover same-file aliases, replacement, full-disk saves, and editor boundaries.

## 2. Persist the machine safely

- [x] Replace host images atomically through a flushed temporary file.
- [x] Specify and implement guest-requested durable disk flush, including failure reporting.
- [x] Validate snapshot sizes, arithmetic, ternary values, and device state before restore.
- [x] Exercise malformed snapshots and persistence failures.

## 3. Authenticate network peers

- [ ] Bound and validate known-host parsing; report failed trust storage.
- [ ] Verify TLS CertificateVerify in guest code, advertise only supported signatures,
      and validate handshake ordering and message bounds.
- [ ] Test invalid signatures, malformed handshakes, and trust-store failures.
- [ ] Correct trust documentation to describe actual guarantees.

## 4. Make verification enforce the claims

- [ ] Make full-system reproduction compare a freshly built reference and fail on mismatch.
- [ ] Add explicit fast, integration, and full verification groups with visible skips.
- [ ] Include WASM execution and full rebuilding in full verification; add CI.
- [ ] Reuse fresh immutable images within a conformance invocation.
- [ ] Add bounded compiler semantic tests with an independent result oracle.
- [ ] Record representative instruction budgets; evaluate loop-aware register scoring
      and retain it only if measurements justify it in both compilers.

## 5. Reconcile documentation and validate

- [ ] Update current project status, roadmap next steps, build prerequisites, and README guarantees.
- [ ] Run the complete available verification suite, record results and limitations here.
- [ ] Review the final diff and commit remaining completed work.

## Validation record

Baseline: generated files current; 88 Python tests and 88 Rust tests passed
(one ignored soak); all 12 conformance cases passed. A separate guest run
reproduced data loss from renaming a file to itself. No implementation work
was done during the review.

Persistence validation: 64 emulator tests pass (one ignored soak). Native backed
drives flush on guest sync and exit; drives without --disk-out are intentionally
volatile. POSIX also flushes the directory entry; Windows flushes the new file
before replacement, without a portable directory-flush guarantee. Snapshots must
fit the RAM capacity configured for the receiving machine.
