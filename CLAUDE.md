# Project rules

Design documents, all in `docs/`: `PROJECT.md` (what we are building and
why), `LAYOUT.md` (repository structure and zone dependency rules),
`ROADMAP.md` (the epoch plan).

---

## Python must run inside a conda environment

**Never invoke bare `python`, and never use the conda `base` environment.**
Every Python process in this repository — the assembler, the linker, `do.py`,
`spec/generate.py`, one-off scripts, test runs — uses one of:

| Env             | Python  | When                                              |
|-----------------|---------|---------------------------------------------------|
| `general_env_2` | 3.14.6  | **default** — use this unless something forces 3.10 |
| `general_env_1` | 3.10.6  | only when a dependency requires the older interpreter |

Invoke by absolute interpreter path — it needs no shell activation and works
non-interactively:

```
C:\anaconda3\envs\general_env_2\python.exe
C:\anaconda3\envs\general_env_1\python.exe
```

`conda run -n general_env_2 python ...` is equivalent. `conda activate` is for
interactive shells only, and shell state does not persist between tool calls.

---

## Zone separation

The repository has four zones — `spec/`, `hw/`, `tools/`, `sw/` — with one
hard rule, explained in `docs/LAYOUT.md` §2:

**`hw/` and `tools/` must never depend on each other, in either direction.**
Both depend only on `spec/`. Two independent implementations of one written
spec are what catch each other's mistakes; a shared decoder would make a wrong
opcode table self-consistent and invisible.

Also:

- No opcode number, MMIO address, or trap number as a literal outside `spec/`.
- `sw/` contains only code that runs on the ternary machine. Anything the host
  executes belongs in `tools/`.
- All build artifacts go to `build/`, never beside their source.
- Generated files carry a `DO NOT EDIT` header naming their source in `spec/`.

---

## Build late, specify early

YAGNI applies to **code**. It does not apply to **contracts**.

- **Code — build nothing until an epoch needs it.** No JIT, no caching layer,
  no abstraction with a single implementation, no configuration nobody sets, no
  device without a driver waiting for it. If it is not required by the current
  epoch's exit criteria in `docs/ROADMAP.md`, it does not get written.
- **Contracts — leave room on purpose.** Encoding space, reserved fields,
  version numbers, generous sizes. This is what `spec/` is, and it is the one
  place where anticipating the future is correct rather than wasteful.

The asymmetry is the whole justification. Unused opcode space costs nothing —
729 available, perhaps 60 used. A field that turns out to be missing costs a
format version bump and a rewrite of everything downstream of it. So: cheap to
over-provide, expensive to under-provide → provide. And the reverse for code:
cheap to add later, expensive to carry unused → wait.

**Test for which side a thing is on:** if getting it wrong later would force a
change in more than one zone (`docs/LAYOUT.md` §2), it is a contract — specify it
generously now. If the consequences stay inside one zone, it is code — do not
build it yet.

This resolves the apparent tension with `docs/PROJECT.md` §0. "We do not economise"
is about *sizes and encoding space*, which are contracts. It has never been a
licence to build things early.

It applies to documentation too: no `docs/ABI.md` before E1 needs an ABI, no
filesystem spec before E4.

---

## Break things freely

This project is weeks old and every line of guest code lives in this repository,
rebuilt from source on every run. There are no users, no deployed binaries, and
no third party depending on anything.

So **do not preserve compatibility for its own sake.** If a contract is wrong,
change it and fix what it breaks. Migration paths, deprecation windows,
additive-only changes, "every old binary still runs" — these are answers to a
problem this project does not have, and buying them costs design quality now.

Version numbers stay, but for the one thing they are actually good at here:
catching a *stale artifact* — a binary built before a change, run after it. That
is a real failure mode. Compatibility across versions is not.

The instinct to preserve is strong and mostly misapplied. When it appears, check
whether anything would actually break, and who would notice.

---

## Never fake the machine's work on the host

The emulator can always do a thing faster and more easily than the guest can.
Render text into the window with a Rust font instead of the guest painting the
framebuffer. Print a directory listing from the host instead of reading the
filesystem. Show a process list the emulator keeps rather than the kernel's.

Every one of these looks right and proves nothing. Worse, they remove the
pressure that makes the real version get built, and they do it at exactly the
moment the real version is hardest — so the shortcut is most tempting when it
is most damaging.

**Anything the finished system must do itself, the guest does**, even while it
is slower, uglier and less complete than the host version would be. Host-side
implementations are allowed only as debugging tools that say so plainly, and
no demo or conformance case may depend on one.

The test: if this capability disappeared from the emulator, would the system
still have it? If not, the system does not have it yet.

**Slowness is not an exception to this.** When guest code turns out to cost a
million instructions, the fix is better guest code — a tighter loop, hand
assembly, a better algorithm — or a device the guest *drives*, specified in
`spec/devices.toml` like any other hardware. It is never a host routine the
guest asks for by name. A host memset behind an MMIO address is not a device;
it is the emulator doing the kernel's job and reporting the kernel's time as
zero. Making the guest faster is real work that stays; moving the work to the
host deletes the measurement along with the problem.

---

## Naming

Do not introduce evocative proper nouns for components. Prefer plain
descriptive names (`tas`, `tld`, `mkimage`). Borrowed names from other systems
have a way of getting adopted as the name of something here, which then sticks.
