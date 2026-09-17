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

Implementation and verification pending.
