# Desktop maturity

Approved 2026-09-19. Make the graphical system attractive, consistent and usable
without terminal knowledge. Everyday applications remain deferred. Implement in
the guest; host tooling may prepare static assets and verify actual screenshots.
Replace contracts and consumers directly, without compatibility layers. Commit
tested increments.

## Visual direction

A quiet, modern light desktop: cool off-white surfaces, dark slate text, one
indigo accent, generous consistent spacing, crisp proportional interface type,
monospace documents/terminals, restrained rounded controls, subtle window depth,
and simple coherent icons. A dark appearance uses the same geometry and states.
The boot desktop should look composed with no diagnostic terminal covering it.
Representative desktop/Files/Write compositions precede implementation; actual
rendered guest screenshots, not the mockups, are the final visual evidence.

## Work and acceptance

1. [ ] Visual foundation: shared palette/spacing/state rules; proportional UI
   typography in multiple sizes; consistent icons and window decoration. Review
   actual guest screenshots for readability, alignment and clipping.
2. [ ] Graphical startup: session-owned desktop, Terminal on demand, graphical
   startup/failure presentation with diagnostics available; preserve headless
   and rescue access. A fresh boot is useful without a shell command.
3. [ ] Window management: minimize, maximize/restore, edge snapping, keyboard
   switching, predictable focus/placement and persisted geometry. Every running
   window remains accessible through panel overflow.
4. [ ] Toolkit: layout containers/minimum sizes, clipping and scrolling rules,
   reusable menus/dialog behavior, complete text-field editing, keyboard focus
   traversal and consistent hover/pressed/disabled/focus states. Migrate real
   applications, remove replaced layout/state code.
5. [ ] Desktop integration: graphical application metadata and searchable
   launcher, notifications/progress, useful persistent appearance settings.
6. [ ] Workflows: redesign Files, Open/Save and Write, then align the remaining
   applications. Clear navigation, useful empty/error/loading states, familiar
   shortcuts, unsaved-close handling and accessible actions.
7. [ ] Verification: boot/open/edit/save/switch without shell commands; actual
   guest graphical interaction, confined document access, window lifetime/focus,
   idle/redraw costs, compiler agreement and full system reproduction. Update
   visual fixtures to the new contracts without hiding performance regressions.

## Evidence and remaining limits

Implementation in progress. Record completed work and measured results here.
