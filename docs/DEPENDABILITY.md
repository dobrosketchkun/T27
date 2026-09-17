# Dependable application platform

This milestone implements the five follow-on maturity areas. User authorization
covers the complete plan; commit tested increments. Unchecked items are not done.

## Work and acceptance

1. [ ] Application authority: inherited rights that can only be reduced,
   filesystem confinement resolved through directories, protected process
   control and raw/network operations, and a restricted guest launcher.
   Hostile guest tests must fail to escape, kill unrelated processes, or regain
   authority. Explicitly inherited descriptors are delegated objects.
2. [ ] Resource isolation: per-process limits/accounting, inherited ceilings,
   heap page return, reserved kernel headroom, useful guest diagnostics, and
   bounded work in syscall paths. Exhaustion must leave a responsive survivor
   able to save; repeated runs must restore resources.
3. [ ] Storage guarantees: retain atomic whole-image persistence as the virtual
   device contract, propagate I/O failures, refuse unsafe continued mutation,
   and inject deterministic read/write/flush failures. Recovery tests must
   distinguish acknowledged durable saves from uncommitted working state.
   Independent persistent sector writes and their required guest journal are
   outside this device model, not claimed as implemented durability.
4. [ ] System update/recovery: stage kernel and base applications separately
   from user data, preserve a known-good boot, record attempts before entering
   a candidate, and provide guest confirmation/rollback and rescue access.
   Interrupted staging and a non-booting candidate must preserve user files
   and permit recovery on reboot without host filesystem repair.
5. [ ] Evolving application contracts: separate executable ISA compatibility
   from syscall ABI requirements, expose feature discovery and error details,
   validate package requirements, and test a prior supported ABI plus rejection
   of future/incompatible requirements. This explicitly supersedes the older
   repository preference for exact-version rejection where this milestone
   establishes a compatibility promise.

## Integration

Run deterministic mixed workloads combining background CPU pressure, allocation,
file saves, process faults, package operations and reboot. Record resource
baselines and response bounds. Keep both toolchains and generated contracts in
agreement; finish with the full suite and byte-identical guest reproduction.

## Results

- Authority/quota regression passed: directory escape and privilege escalation
  refused, parent termination denied, read-only descriptors cannot truncate,
  raw disk/network/repair calls denied, descriptor/page/process limits enforced,
  inherited domain limits retained, and trailing free heap pages returned.
- Deterministic read/write/flush failures passed: error reaches the guest,
  further filesystem operations stop, shutdown cannot overwrite the committed
  image, and reboot retains the acknowledged old data with a sound filesystem.
- Previous implicit/explicit ABI probes run. Future ISA/ABI majors/minors and
  unknown required features are rejected with a specific launch diagnostic.
  Package/workstation install, upgrade, rollback and removal workflow passed.
- Guest boot update tests passed: prepare/stage, switch kernel and base together,
  confirm, explicit rollback, non-booting-candidate fallback, rescue copy/check,
  independent rescue past a broken confirmed kernel, and rejection of interrupted
  preparation. User documents survive each case.
- Disk exhaustion regression passed: a confined writer stops at reserved capacity;
  the trusted survivor saves a maximum-size editor document, and deletion restores
  the original free-sector count.
- All 27 mixed cycles passed under a non-yielding CPU load, with quota failures,
  deliberate faults, datagrams, durable document saves and package upgrade/rollback.
  Free memory returned to baseline; reboot preserved the document and valid package.
  Worst cycle: 1,243 milliseconds of emulated time (10-second acceptance bound).
- Fast suite passed (89 Python tests); full integration and reproduction pending.

## Implemented update layout

`/systems/<version>/kernel` and `/systems/<version>/system` contain one version.
Header-sector selectors publish the kernel chain and base-directory reference
together. The ROM loads the selected chain; the kernel resolves `/system` to
the selected base. User directories, `/apps` and `/packages` remain in place.
The original contiguous kernel and original `/system` form the rescue baseline.
The default disk now has 59,049 sectors, with the already-reserved table space
expanded to 243 sectors; the filesystem format and data start do not change.

An attempted candidate is recorded durably before entry. An unconfirmed attempt
falls back on the next boot; it is not a runtime watchdog. Administrators must
verify the candidate and explicitly confirm it. Versions are not automatically
deleted. The trusted administrator can still damage system data; confinement
protects against restricted applications, not against privileged maintenance.
