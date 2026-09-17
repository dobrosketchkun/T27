# Sustained guest work

This plan covers all five requested follow-on areas. Implement and commit tested
increments; unchecked acceptance criteria remain outstanding. Contracts belong
in `spec/`, system behavior in the guest, and host code supplies devices and
verification only. The prior milestone is recorded in DEPENDABILITY.md.

## Sequence and acceptance

1. [ ] Restricted desktop workflow. Define application manifests for authority,
   writable data and resource ceilings; route desktop application launches through
   the policy launcher. Adapt editor/browser persistent state and exercise their
   ordinary features while denying system modification and cross-application control.
2. [ ] Responsive long operations. Introduce resumable filesystem checking and
   cancellable copies, with progress reporting and bounded work per syscall.
   Cancellation must preserve existing destination data. Measure editor input
   latency while checking and filling a disk, not just eventual completion.
3. [ ] Incremental durable storage. Specify sector persistence and ordering,
   implement a guest journal and recovery before enabling incremental backing
   writes. Preserve acknowledged saves under systematic power cuts, including
   interrupted recovery. Measure physical bytes written for small saves and
   compare them with disk size. Document transaction capacity and exhaustion.
4. [ ] Guest development and diagnosis. Add multiple breakpoints, source stepping,
   variable inspection with compiler metadata, per-process CPU/I/O measurements,
   persistent diagnostic logs and editor navigation to compiler errors. Prove a
   multi-file application can be diagnosed and repaired entirely inside the guest.
5. [ ] Release discipline. Produce versioned guest release bundles with kernel,
   base applications, compatibility requirements and integrity verification.
   Require explicit health validation before confirming a candidate. Preserve
   older release fixtures and user data across upgrade, damaged-bundle rejection
   and rollback; never repack a working installation to perform the upgrade.

## Integration acceptance

- [ ] Deterministic end-to-end guest work session: edit and build a multi-file
  project, inspect a failure, navigate diagnostics, browse local documentation,
  install an update, interrupt the session and recover the work.
- [ ] One-hour soak of the same components with measured responsiveness and
  resource baselines; distinguish host wall time from emulated time.
- [ ] Generated contracts, host/guest toolchains, graphical/network/reliability
  suites, storage fault matrix, WASM and byte-identical guest system reproduction.

## Implementation notes

Storage changes are a replacement of the prior whole-image durability contract,
not an optimization that can silently retain its assumptions. The journal must
be durable before home-sector writes, and recovery must be idempotent. ROM boot
selectors also need ordering compatible with the new persistence model.

Development proceeds with focused tests first, then a full run against fixed
sources. Record actual results and material limits here before marking complete.

Completed increments (the larger acceptance criteria above remain open):

- Nine independently managed one-shot breakpoints and bounded stepping through
  version-2 source-map ranges; focused guest debugger regression passed.
- Confined editor recovery and certificate-pin persistence, including short
  writes; guest buffer and network regressions passed.
- Desktop manifest policy, launcher routing and private application state
  namespaces, private domain clipboards and two-window dialog allowance;
  focused guest policy regression passed, including desktop clipboard isolation.
- Resumable file copies with progress and Escape cancellation in the file manager;
  focused guest regression verified cancellation preserves an existing destination.
- ABI 1.2 resumable read-only filesystem check, used by ordinary `fsck`;
  focused guest regression verified cancellation, mutation invalidation, policy
  enforcement and agreement with the legacy checker. Repair and the final copy
  commit still use synchronous metadata operations; bounded repair and measured
  worst-case input latency remain outstanding.
