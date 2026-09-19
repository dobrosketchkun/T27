# GUI application maturity

Implementation plan, completed 2026-09-19. The target is a coherent small desktop
for writing, programming, organizing files, reading Gemini and maintaining work.
All application behavior runs in the guest. No compatibility layer is required.

## 1. Shared document workflow

- [x] Consistent Open/Save behavior, explicit overwrite decisions, recent files.
- [x] Files navigation history, breadcrumbs, bookmarks and sorting.
- [x] Files multiple selection, properties and explicit Open With.
- [x] Recoverable Trash with collision-safe restore; checked copy/move progress.
- [x] Write visible document switching, line numbers, indentation and encoding
  information; expose existing find/replace, go-to-line and recovery facilities.
- [x] Validate Files -> Write -> save -> find -> archive -> restore.

## 2. Reading and discovery

- [x] Browse forward/back history, bookmarks, saved pages and downloads,
  local document links, clear origin and complete-response/error handling.
- [x] Searchable offline Help for applications, shortcuts and troubleshooting,
  reachable from application context.
- [x] View fit/actual size, zoom, pan, rotation, properties and folder navigation.

## 3. Utilities and maintenance

- [x] Calculator: expressions, parentheses, reusable results/history, scientific
  operations and decimal/balanced-ternary programmer representation.
- [x] Archive Manager: inspect/create/extract through the existing guest archive
  command, destination selection, progress/cancellation and useful errors.
- [x] Settings and Tasks: organized preferences, storage/resource visibility and
  understandable process management.

## 4. Acceptance and documentation

- [x] Shared keyboard focus, clipboard, dialogs and empty states are consistent.
- [x] Guest reliability tests cover success, cancellation, invalid input and
  preservation of existing work on failure.
- [x] Exercise actual rendered workflows and review screenshots.
- [x] Run relevant regression checks and guest self-hosting validation.
- [x] Document supported workflows and limits; commit each completed stage.

Existing capabilities will be reused rather than duplicated. Paint remains a
modest drawing tool; Chat/Share expansion, office applications, email, calendars
and a modern web browser are outside this plan. Bounded histories and application
limits must be visible and documented, never implemented as silent truncation.

## Evidence and implementation notes

The features and acceptance work are complete. Validation on 2026-09-19:

- Fast checks: generated specifications current; Rust 100 passed, one ignored;
  Python 115 passed.
- Guest reliability: Trash and restore collisions, recent-file deduplication,
  archive roundtrips and destination refusal, calculator arithmetic and errors,
  UTF-8/history, image transforms, editor buffers, field bounds and pixel handoff.
- Rendered workflows: clipboard-preserving Open/Save, confined Calculator and
  contextual Help, fit/rotation, archive create/extract, Files -> delegated
  Write -> atomic save, Files -> content search and View -> Paint pixel identity.
- Desktop workflows: save/cancel/discard, keyboard preferences, dark-mode reboot,
  workspace save and shutdown. Idle measured 2401 instructions per frame.
- All 42 screen cases passed across the suite and targeted reruns. Three stale
  layout/timing assertions were corrected and rerun: permanent-delete dialog,
  tree navigation and actual-size image wheel panning.
- All eight network cases passed, including RSA and ECDSA capsules in both
  terminal and graphical clients, plus an interrupted response. TLS completion
  now requires authenticated close_notify; a fatal alert is not successful EOF.
- Regenerated and visually reviewed application screenshots, including the three
  new utilities and light/dark Settings.
- Guest reproduction: the complete kernel plus 72 programs were built inside
  the guest. After final source fixes, its compiler and assembler rebuilt six
  affected programs (Browse, Dial, Files, Gem, Help and View), and its image
  builder packed the complete system again. The resulting 86,093,442-byte disk
  matches the final host reference byte for byte and passes a boot check.
  `build/kernel.timg` contains that verified result.

Local evidence is retained in `build/gui-fast.log`, `gui-regression.log`,
`gui-desktop-final.log`, `gui-app-workflows.log` plus
`gui-delegation-final.log`, `gui-cooperation-final.log`, `gui-screen-final.log`
plus `gui-screen-rerun.log` and `gui-wheel-check.log`, `gui-network-final.log`,
`gui-screenshots-final.log` and `gui-reproduction-final.log`. The initial
rebuild and final correction artifacts are in `build/gui-rebuild/` and
`build/gui-reproduction-final/`. Build artifacts remain gitignored. The normal
`do.py rebuild` command reproduces the complete current source in one run;
the two-stage validation above retained the already guest-built programs while
final fixes were being tested.

The scope and concrete limits are in [GUI_APPLICATIONS.md](GUI_APPLICATIONS.md).
The calculator uses bounded three-decimal fixed point; downloads are bounded and
synchronous; archive operations reuse the existing command. These are intentional
limits of this implementation, not claims of desktop Linux feature parity.

## Follow-up: reported desktop issues (2026-09-19)

- [x] Chat opens offline with an explanation; launcher grants network rights;
  sent/received message lists repaint and local echo fits its storage.
- [x] Write's right-aligned gutter follows the decimal digit count, including
  edits, document switches, wrapping and shrinking the document again.
- [x] Save dialogs explain the actual format and supply default extensions;
  explicitly typed extensions are preserved and overwrite checks apply to the
  final filename.
- [x] Guest windows can be partly off-screen, with clipped frame/content/damage
  rendering and a reachable title segment. Existing edge snapping remains.
- [x] Host window resizing scales the preview with matching pointer coordinates.
  Guest resolution and native screenshot dimensions remain unchanged.

Validation: frontend unit tests cover up/down scaling, aspect ratios and pointer
mapping; guest editor tests cover 9/10/100-line gutter boundaries and suffix
handling. `gui_feedback.py` exercises actual Chat launch/offline/send, PNG save
with an omitted extension, and left/right/bottom drags, checking guest geometry,
pixels and the intact panel. Existing application and desktop workflows pass.
All 42 screen cases pass across the full run and targeted reruns; the movement
assertion now expects its requested position and the launcher waits for drawing.
The final complete host build matches the disk used for these checks. The earlier
guest self-hosting reproduction above predates this follow-up; it was not rerun.

Evidence: `build/gui-feedback-editor.log`, `gui-feedback-checks.log`,
`gui-feedback-workflows.log`, `gui-feedback-screen.log` with
`gui-feedback-screen-rerun.log` and `gui-feedback-moving.log`, and
`gui-feedback-fast.log`. Windows host capture was unreliable for the automated
resize screenshot comparison; resize geometry/pixel tests are deterministic,
and captured preview inspection showed scaling at both smaller and larger sizes.
