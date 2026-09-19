# GUI application maturity

Implementation plan, started 2026-09-19. The target is a coherent small desktop
for writing, programming, organizing files, reading Gemini and maintaining work.
All application behavior runs in the guest. No compatibility layer is required.

## 1. Shared document workflow

- [ ] Consistent Open/Save behavior, explicit overwrite decisions, recent files.
- [ ] Files navigation history, breadcrumbs, bookmarks and sorting.
- [ ] Files multiple selection, properties and explicit Open With.
- [ ] Recoverable Trash with collision-safe restore; checked copy/move progress.
- [ ] Write visible document switching, line numbers, indentation and encoding
  information; expose existing find/replace, go-to-line and recovery facilities.
- [ ] Validate Files -> Write -> save -> find -> archive -> restore.

## 2. Reading and discovery

- [ ] Browse forward/back history, bookmarks, saved pages and downloads,
  local document links, clear origin and complete-response/error handling.
- [ ] Searchable offline Help for applications, shortcuts and troubleshooting,
  reachable from application context.
- [ ] View fit/actual size, zoom, pan, rotation, properties and folder navigation.

## 3. Utilities and maintenance

- [ ] Calculator: expressions, parentheses, reusable results/history, scientific
  operations and decimal/balanced-ternary programmer representation.
- [ ] Archive Manager: inspect/create/extract through the existing guest archive
  command, destination selection, progress/cancellation and useful errors.
- [ ] Settings and Tasks: organized preferences, storage/resource visibility and
  understandable process management.

## 4. Acceptance and documentation

- [ ] Shared keyboard focus, clipboard, dialogs and empty states are consistent.
- [ ] Guest reliability tests cover success, cancellation, invalid input and
  preservation of existing work on failure.
- [ ] Exercise actual rendered workflows and review screenshots.
- [ ] Run relevant regression checks and guest self-hosting validation.
- [ ] Document supported workflows and limits; commit each completed stage.

Existing capabilities will be reused rather than duplicated. Paint remains a
modest drawing tool; Chat/Share expansion, office applications, email, calendars
and a modern web browser are outside this plan. Bounded histories and application
limits must be visible and documented, never implemented as silent truncation.

## Evidence and implementation notes

Pending implementation.
