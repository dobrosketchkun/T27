# Desktop shell refinement

Make the existing graphical desktop feel deliberate and useful. All interface
rendering and behavior remain guest code. No compatibility layer or pretend
hardware indicators; everyday applications remain a separate discussion.

- [ ] Shared application symbols on buttons, launcher rows and running tasks.
  Preserve labels, keyboard operation, light/dark contrast and focus states.
- [ ] A recognizable Applications button, compact launch shortcuts, separated
  running tasks with minimize/restore, and a right-hand system area. Keep every
  window reachable when the panel overflows.
- [ ] Main menu with search, application details and direct Settings access.
  Retain notifications without losing them after the transient announcement.
- [ ] A real interactive wall clock, explicit UTC presentation and a date view.
  Scripted runs and explicitly supplied epoch times remain reproducible.
- [ ] Exercise real guest input, overflow, notifications, clock/calendar edges,
  both themes and idle cost. Refresh actual screenshots and user documentation.

Commit tested increments. Record evidence and remaining limitations here.
