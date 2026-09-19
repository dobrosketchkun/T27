# Extensible workstation platform

This milestone implements the five platform areas approved on 2026-09-18.
Everyday applications are explicitly excluded. At completion, remind the user
to discuss the purpose and specifics of that separate application milestone.

Native memory, strings and files remain ternary: trits, trytes and words.
Eight-bit octets exist only at external binary/UTF-8 boundaries. Contracts may
change freely; update both toolchains and every consumer, without migration
paths. Commit tested increments and record actual evidence here.

## Implementation sequence and acceptance

1. [x] Language and SDK: records with named fields, module namespaces, local
   arrays, and stronger declaration/return/access checks in both independent
   compilers. Exercise recursion and separate modules, reject invalid programs,
   use the features in real platform code, and retain self-hosting and exact
   host/guest output agreement. Document remaining language limits explicitly.
2. [x] Resource scalability: allocated stream/process resources with explicit
   capacity and domain quotas, replacing the global 27-stream bottleneck;
   multiple independently owned modem connections, with close/exit cleanup.
   Demonstrate concurrent applications and independent network clients without
   obtaining broader authority or leaking resources.
3. [x] Application cooperation: local request/reply IPC with descriptor
   delegation and peer identity; unified readiness waiting for descriptors,
   messages, timers and child completion. Handle full queues, cancellation,
   disconnects and process exit. Demonstrate a restricted application using a
   specifically delegated document without acquiring directory-wide access.
4. [x] System/session management: a small guest session/service manager with
   ordered startup, bounded restart policy, clean shutdown, shared settings
   ownership and workspace restoration. Restart the panel independently of
   applications. Use actual desktop services rather than an unused framework.
5. [x] Documents/interoperability: explicit octet and UTF-8 boundary helpers,
   broader text input/rendering, large-document editing and directory search,
   and standard text/data import/export. Preserve native word-based documents;
   test malformed external encodings, non-ASCII round trips, and documents beyond
   the current editor limits. Integrate useful operations with existing apps.

## Integration acceptance

- [x] Files opens a specifically selected document in a restricted editor.
- [x] Directory search runs in the background without blocking the desktop.
- [x] A viewer can delegate image data to another existing application.
- [x] Two internet clients progress independently; one closing does not break
  the other, and resource accounting returns to baseline.
- [x] Restarting the panel preserves applications; settings and a saved workspace
  survive reboot, with graceful handling of missing files or programs.
- [x] Generated specifications, host and guest compiler checks, relevant unit,
  guest, graphical and network tests pass; the full guest system reproduces the
  host-built image. Record failures and their corrected reruns transparently.

## Deferred deliberately

No new everyday application, public package repository, full web browser, SMP,
swapping or kernel-architecture rewrite. Existing applications are extended only
to exercise and expose the approved platform capabilities.

## Evidence

Completed and verified on 2026-09-19. Everyday applications remain deferred
for a separate discussion.

- Local arrays are implemented independently in both compilers, with frame-size
  checks and zero initialization at each declaration. Runtime character I/O and
  number formatting, shell diagnostics, and file-number formatting use them.
- 40 host compiler tests pass. The semantic oracle produces identical assembly
  and 52 expected results on each compiler, including recursive and repeatedly
  initialized arrays (`build/platform-semantics.log`).
- The guest rebuilt its compiler to the identical 384,912-byte executable
  (`build/platform-selfhost.log`).
- Records and file namespaces are implemented in both compilers. `locate`
  uses a namespaced source-map record instead of numeric field indexes.
  Duplicate declarations, invalid return statements and use of void results
  are rejected; documented limits include unchecked pointer casts and no
  exhaustive return-path analysis.
- The expanded semantic oracle passes 57 independent results on each compiler,
  exact assembly comparison and 16 guest rejection cases. All existing guest
  programs compile with the stricter checks. Self-hosting reproduces the
  396,576-byte compiler exactly (`build/platform-selfhost.log`).
- Resource storage now supports 81 process slots and 729 streams. Descriptor
  tables and environments are allocated per live process; stream buffers use
  reclaimable groups of 27 per physical page. Shell jobs and the task monitor
  query process capacity instead of assuming 27.
- The resource regression holds 36 children and 720 independent file streams
  concurrently, exercises pipe-allocation rollback at the descriptor quota,
  and returns to the exact free-page baseline after each of three exit/reap
  cycles (`build/platform-resources.log`). This runs in integration verification.
- The current modem contract selects 81 independent device channels, allocated
  on dial and released on close. Each process owns one private channel; children
  do not inherit a connection, and process exit closes it. ISA 2.5/API 1.3 reject
  stale artifacts. A native unit test covers channel/transfer separation; a real
  loopback server requires two guest clients to connect before replying and
  verifies that the second continues after the first closes, including cleanup
  on exit (`build/platform-modems.log`). Fast verification passes all Rust tests
  and 114 Python tests (`build/platform-fast.log`).
- Local IPC and unified readiness are implemented at the kernel/runtime layer
  (API 1.4). Guest tests cover full queues, cancellation, FIFO order, descriptor
  quota retry, restricted document access through a delegated descriptor,
  request/reply credentials, timers, pipe data/EOF, child completion, stale
  endpoints and attachments discarded on process exit. Free pages return to
  baseline (`build/platform-ipc.log`); application integration is recorded below.

- Files launches Write through a path-bound document broker. The real editor
  regression loads and saves a delegated document while direct access to that
  path and its sibling remains denied (`build/platform-documents.log`).

- The guest session owns application launches, bounded panel restart (three
  attempts per minute), shared settings, explicit workspace save and restore,
  and a five-second shutdown grace period for ordinary windows before closing
  consoles and remaining processes. Restricted callers cannot use privileged
  requests. Headless ownership/settings/restore checks pass
  (`build/platform-session2.log`). A graphical test restarts the real panel
  around a live editor, saves its workspace, reboots the disk and edits the
  restored document (`build/platform-session-gui.log`). The first startup test
  exposed failed endpoint publication in the build-owned system tree; runtime
  discovery now uses the protected, publicly readable `/services` directory.
- View opens delegated files and sends decoded native pixels to Paint with E.
  Paint validates dimensions and complete content. Handoff tests cover exact
  pixels, oversized dimensions and truncation (`build/platform-pixels.log`).
  Paint retains its explicit 748 by 384 canvas limit; larger handoffs are refused
  without cropping. The graphical delegated editor test also passes
  (`build/platform-desktop.log`).

- UTF-8 helpers and `textconv` validate octets/scalars and reject malformed,
  overlong, truncated and surrogate encodings. Tests cover Latin-1, Hebrew,
  supplementary characters, buffer boundaries and preservation of a destination
  after failed conversion. Write imports/exports through the same helpers.
- Write allocates rows on demand (6,561 lines, 19,682 characters per line,
  subject to memory quota). The actual editor regression opens 3,001 lines and
  a 4,000-character row, splits/undoes, saves/reopens, switches buffers and
  round-trips Unicode. Bulk edits and undo preserve the document and journal
  on allocation failure; the regression exhausts the capped heap and retries
  undo after freeing memory (`build/platform-acceptance-final.log`).
- The font covers ASCII and Latin-1, with guest-rendered glyphs cached on first
  use. Missing glyphs render as question marks without changing stored text.
  The graphical delegated editor test types, renders and saves U+00E9.
  This does not implement complex shaping, bidi layout or input methods.
- Native recursive content search streams files, handles chunk-spanning matches,
  yields and cleans up on cancellation. The actual Files button opens matching
  `path:line` results in a separate terminal. A second graphical test opens a
  real PNG in View and verifies the exact decoded pixels on Paint's canvas
  (`build/platform-cooperation-gui.log`).
- Final focused acceptance passes resources, IPC, delegated documents, session
  ownership, panel restart/reboot restoration, graphical Unicode editing,
  large-document/failed-undo recovery, text conversion and directory search
  (`build/platform-acceptance-final.log`).
- The first broad full run passed generated contracts, 98 Rust tests (one
  opt-in test ignored), 114 Python tests, conformance, network, the new platform
  tests, storage/recovery/update tests, sustained work, compiler self-hosting,
  assemblers and WASM. It exposed three integration issues: GUI startup raced
  the panel, the lifecycle fixture assumed 27 process slots, and the whole-system
  image command exceeded the shell's line length (`build/platform-full.log`).
- Ordered panel readiness, lazy command/clipboard storage and scheduling only
  the occupied process range fix startup and idle costs without widening idle
  instruction ceilings. The lifecycle fixture now queries capacity and passes
  with constrained RAM; private clipboard pages return to baseline on domain
  exit (`build/platform-reliability-final.log`).
- Guest `mkimg --manifest` removes the rebuild's dependence on shell line
  length. The corrected run compiled 56 images from 154 source files and produced
  the exact 86,093,442-byte host image, then booted it
  (`build/platform-rebuild-final.log`). The final source revision also reproduced
  the exact image and booted successfully in 559 host seconds
  (`build/platform-reproduction.log`). Compiler self-hosting retained the exact
  399,492-byte executable.

- The final graphical suite passed 40 of 41 cases; the remaining fixture clicked
  the newly added services directory because its tree coordinate had incorrectly
  been shifted as though the tree were alphabetically sorted. Restoring the
  system row's actual coordinate passes the remaining case on the same image
  (`build/platform-screen-complete.log`, `build/platform-tree-final.log`).
  Both original idle instruction ceilings pass. Startup completes at frame 9;
  the prompt fixture uses the suite's twice-measured-time rule (18 frames).
- Final editor and multi-buffer regressions pass, including deterministic
  exhausted-heap opening failure (`build/platform-editor-final.log`). Under
  concurrent filesystem checking and disk writes, all 26 real editor keys
  completed redraw within 201.067 emulated ms (250 ms limit;
  `build/platform-latency-final.log`). This is a workload measurement, not a
  universal scheduling deadline.
- Manifest parser tests pass paths with spaces, blank lines, an unterminated
  final line, invalid/overlong/NUL paths, missing/non-file inputs and the file
  count ceiling (`build/platform-manifest.log`). All 14 generated files remain
  current; all 114 host Python tests pass again after integration.

- Restricted editing also checkpoints and saves a 1,008-character row through
  bounded writes, then commits it through the selected-document broker while
  direct path access remains denied (`build/platform-documents-wide.log`).
