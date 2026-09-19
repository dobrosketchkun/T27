# Sustained guest work

The subsequent platform milestone is recorded in [PLATFORM.md](PLATFORM.md);
current application behavior and limits are in [APPLICATIONS.md](APPLICATIONS.md).

This milestone completed all five requested follow-on areas on 2026-09-18.
All acceptance criteria below have passed. Contracts belong
in `spec/`, system behavior in the guest, and host code supplies devices and
verification only. The prior milestone is recorded in DEPENDABILITY.md.

## Sequence and acceptance

1. [x] Restricted desktop workflow. Define application manifests for authority,
   writable data and resource ceilings; route desktop application launches through
   the policy launcher. Adapt editor/browser persistent state and exercise their
   ordinary features while denying system modification and cross-application control.
2. [x] Responsive long operations. Introduce resumable filesystem checking and
   cancellable copies, with progress reporting and bounded transfer/checker work per syscall.
   Cancellation must preserve existing destination data. Measure editor input
   latency while checking and filling a disk, not just eventual completion.
3. [x] Incremental durable storage. Specify sector persistence and ordering,
   implement a mandatory guest journal and recovery with sector backing
   writes. Preserve acknowledged saves under systematic power cuts, including
   interrupted recovery. Measure physical bytes written for small saves and
   compare them with disk size. Document transaction capacity and exhaustion.
4. [x] Guest development and diagnosis. Add multiple breakpoints, source stepping,
   variable inspection with compiler metadata, per-process CPU/I/O measurements,
   persistent diagnostic logs and editor navigation to compiler errors. Prove a
   multi-file application can be diagnosed and repaired entirely inside the guest.
5. [x] Release discipline. Produce versioned guest release bundles with kernel,
   base applications, compatibility requirements and integrity verification.
   Require explicit health validation before confirming a candidate. Preserve
   user data across current-format release upgrades, damaged-bundle rejection
   and rollback; never repack a working installation to perform the upgrade.

## Integration acceptance

- [x] Deterministic end-to-end guest work session: edit and build a multi-file
  project, inspect a failure, navigate diagnostics, browse local documentation,
  install an update, interrupt the session and recover the work.
- [x] One-hour soak of the same components with measured responsiveness and
  resource baselines; distinguish host wall time from emulated time.
- [x] Generated contracts, host/guest toolchains, graphical/network/reliability
  suites, storage fault matrix, WASM and byte-identical guest system reproduction.

## Implementation notes

Storage changes are a replacement of the prior whole-image durability contract,
not an optimization that can silently retain its assumptions. The journal must
be durable before home-sector writes, and recovery must be idempotent. ROM boot
selectors also need ordering compatible with the new persistence model.

Development proceeds with focused tests first, then a full run against fixed
sources. Record actual results and material limits here before marking complete.

Implemented and verified:

- Nine independently managed one-shot breakpoints and bounded stepping through
  version-2 source-map ranges; focused guest debugger regression passed.
- Confined editor recovery and certificate-pin persistence, including short
  writes; guest buffer and network regressions passed.
- Desktop manifest policy, launcher routing and private application state
  namespaces, private domain clipboards and two-window dialog allowance;
  focused guest policy regression passed, including desktop clipboard isolation.
- Resumable file copies with progress and Escape cancellation in the file manager;
  focused guest regression verified cancellation preserves an existing destination.
- ABI 1.2 resumable filesystem checking and orphan repair, used by `fsck`;
  focused guest regression verified cancellation, mutation invalidation, policy
  enforcement and agreement with the synchronous checker. Repair refuses structural
  conflicts and reclaims at most one allocation-table page per advance.
  Real editor input under concurrent checking and disk writes completed within
  188 emulated ms in the focused test (250 ms acceptance limit). This is a
  workload measurement, not a universal deadline: final atomic replacements and
  other metadata operations remain synchronous on this single-core kernel.
- Compiler variable-location comments and debugger local/parameter inspection;
  debugger regression and host/guest compiler character equality passed.
- Per-process CPU/syscall/I/O counters and `ps --stats`; focused guest test passed.
- Automatic guest-session crash collection with bounded disk archives; actual
  fault, reaping, collection and reboot regression passed.
- Release manifests (fast Adler-32 or optional SHA-256), damaged-member rejection
  and mandatory candidate health attestation. Independent digest vectors,
  network regression and upgrade/confirmation/rollback/rescue/interruption
  tests passed. Obsolete-format migration and pinned historical installation
  fixtures have been removed: only current-format releases are supported.
- Journal version 2 checks record data, home addresses and the committed count.
  The current-format run passed 28 save cuts, eight repeated-recovery cuts,
  six corruptions and three obsolete/missing-format rejection cases.
  Small paired save: 24,786 additional physical bytes
  on an 86,093,442-byte disk. Sector persistence is the tested failure unit.
- Fast suite passed: 14 generated contracts, 97 Rust tests (one opt-in fuzz test
  ignored) and 93 Python tests.
- Full-kernel compilation exposed retained compiler-pool buffers and the image
  builder's 64-file ceiling. The compiler now reclaims superseded arrays and
  parsed tokens, grows output more gradually, and matches host output for all
  8,614 kernel source lines within the existing memory ceiling. The image
  builder accepts up to 243 files. Full-system reproduction passed: 51 images
  from 140 source files produced an identical 86,093,442-byte disk that boots.

## Current-format-only policy

- [x] Build format-4 images with the journal already reserved and initialized.
- [x] Remove atomic-image fallback, device mode switching and journal migration.
- [x] Remove historical installation fixtures and obsolete package/ABI acceptance.
- [x] Recheck storage failures, current-format upgrades, full suite and reproduction.

## Verification record (2026-09-18)

The broad run in `build/current-full.log` completed every stage. Its sole failure
was the filesystem conformance fixture racing asynchronous crash collection.
The fixture now checks the filesystem before deliberately crashing a process;
the complete rerun in `build/current-conformance.log` passed, including coverage
of all 35 instructions. Every other broad-run stage passed, including graphical
and network tests, guest development, release updates, the complete interrupted
guest session, power cuts, WASM, compiler self-hosting and system reproduction.

After removing the host's obsolete layout heuristic, all 15 image-tool tests
passed. A direct boot-path check also confirmed that rejecting an obsolete disk
leaves it byte-for-byte unchanged and requires explicit `--fresh` to reset it.

The sustained run in `build/current-soak/soak-result.json` passed
3602.5 host-wall seconds in 30 batches: 810 mixed-workload cycles,
30 guest development sessions, and reboot checks after every batch. Each batch
restored its memory baseline. Worst editor redraw completion was
187.733 emulated ms (250 ms limit); the worst mixed-workload cycle was
1860 emulated ms. Host-wall duration and emulated timings are distinct.

Guest/hardware/spec source SHA-256 throughout the soak:
`e6d82ed699d9e56f1dc6a0303c4be33df8b31415373a0efda53469225d81365b`.

The current graphical desktop is documented in [GUI.md](GUI.md). It boots into
the session without an initial terminal, and Settings offers appearance changes,
Save workspace and Shut down. The session restores saved normal geometry and
snap/minimize state. Recovery remains available if the graphical session fails.

Terminal workflows, command reference, full-screen editing, backups and shell
automation are documented in [Working in the terminal](TERMINAL.md).

Desktop document workflows, Trash and recovery, Gemini saved pages, image viewing,
Calculator, Archive Manager and offline Help are documented in
[Working with desktop applications](GUI_APPLICATIONS.md).

### Moving files between Windows and T27

Open **File Transfer** in the guest launcher, then double-click **transfer.cmd** in the checkout (or **t27-transfer.exe** in the packaged system). Use native Windows pickers to add files and folders from different locations to a package, then click **Send package**. Receiving has its own tab. `do.py transfer` opens the same app. See [the transfer guide](FILE_TRANSFER.md) for text conversion, cancellation and limits.
