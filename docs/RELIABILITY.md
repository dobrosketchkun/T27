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

- [x] Bound and validate known-host parsing; report failed trust storage.
- [x] Verify TLS CertificateVerify in guest code, advertise only supported signatures,
      and validate handshake ordering and message bounds.
- [x] Test invalid signatures, malformed handshakes, and trust-store failures.
- [x] Correct trust documentation to describe actual guarantees.

## 4. Make verification enforce the claims

- [x] Make full-system reproduction compare a freshly built reference and fail on mismatch.
- [x] Add explicit fast, integration, and full verification groups with visible skips.
- [x] Include WASM execution and full rebuilding in full verification; add CI.
- [x] Reuse fresh immutable images within a conformance invocation.
- [x] Add bounded compiler semantic tests with an independent result oracle.
- [x] Record representative instruction budgets; evaluate loop-aware register scoring
      and retain it only if measurements justify it in both compilers.

## 5. Reconcile documentation and validate

- [x] Update current project status, roadmap next steps, build prerequisites, and README guarantees.
- [x] Run the complete available verification suite, record results and limitations here.
- [x] Review the final diff and commit remaining completed work.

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

Authentication validation: all five local network scenarios pass, including
terminal and graphical TLS clients. Guest checks reject altered signatures,
wrong transcript hashes, truncated certificates, malformed handshake ordering,
and malformed/unwritable trust stores. Nine independent RSA-PSS vectors cover
2048-, 3072-, and 4096-bit keys with valid, wrong-salt, and corrupted signatures.
Native entropy now uses the OS; explicit test seeds are deterministic. The raw
WASM interface does not provide system entropy. TOFU still trusts first contact;
there is no CA-chain, hostname, or certificate-date validation.

The larger authenticated browser exposed an existing ABI collision: arguments
at 98415 overwrote executable code. ISA 2.1 moves arguments to 9843, below the
program entry within its already mapped first page. Generated host and guest
contracts agree. Snapshot format 2 preserves the entropy mode.

Performance measurements (release emulator, deterministic instruction counts):

| Program | Current allocation | Loop-weighted allocation |
|---|---:|---:|
| gcd | 3,320 | 3,328 |
| crypto | 139,794,195 | 139,893,522 |

`tests/reliability/registers.py` reproduces the experiment and writes
`build/register-experiment.json`. Weighting uses eight per loop level, capped at
64. It increased both counts, so neither compiler adopts it. Conformance cases
retain explicit maximum-step budgets; the RSA-vector run has a four-billion
instruction ceiling. These are bounded execution checks, not wall-time promises.
An independent seeded oracle checks 49 arithmetic, call, branch, and address-taken
loop results on both compilers. Conformance builds each shared image once per run.

CI is configured for Windows/Linux fast checks, Linux integration on changes,
and Linux full verification weekly or manually. Remote CI has not been run from
this checkout; local results do not establish Linux success.

Final local validation (Windows, September 17, 2026):

- Generated contracts match; 92 Rust tests and 88 Python tests pass. One existing
  long-running Rust soak test remains ignored. Pytest reports an unwritable cache
  warning in this sandbox; it does not affect the tests.
- All 13 conformance cases pass and collectively execute all 35 instructions.
- All 39 screen cases pass across the final screen run and the targeted save
  rerun. The full run initially found that a new named document lost its path;
  this was fixed. The save screen expectation also now reflects exact text
  preservation, with no automatic trailing newline.
- All five network scenarios, guest editor/network regressions, nine RSA vectors,
  49 oracle results on both compilers, assembler/compiler comparisons, image
  creation, WASM execution, and compiler self-hosting pass.
- Full guest reproduction compiled 42 images from 109 source files in 312 seconds
  of guest execution (15,426,983,512 instructions). The resulting 28,697,814-byte
  disk matches the fresh host reference exactly and boots successfully.
- Both native frontends return failure when the configured output cannot be
  replaced; a directory destination exercised this without altering user data.

Evidence is in ignored `build/reliability-full.log`,
`build/reliability-screen-final.log`, `build/reliability-save-screen.log`, and
`build/reliability-fast-final.log`. The first two retain their original failed
save-case results; the targeted rerun records its correction. All verification
stages have passed, but the historical full-run log therefore still ends with
`FAILED: screen`. CI execution and cross-platform durability remain subject to
the limitations stated above.
