# Desktop maturity

Approved 2026-09-19. Make the graphical system attractive, consistent and usable
without terminal knowledge. Everyday applications remain deferred. Implement in
the guest; host tooling may prepare static assets and verify actual screenshots.
Replace contracts and consumers directly, without compatibility layers. Commit
tested increments.

The subsequent shell refinement is tracked in [DESKTOP_SHELL.md](DESKTOP_SHELL.md).

## Visual direction

A quiet, modern light desktop: cool off-white surfaces, dark slate text, one
indigo accent, generous consistent spacing, crisp proportional interface type,
monospace documents/terminals, restrained rounded controls, subtle window depth,
and simple coherent icons. A dark appearance uses the same geometry and states.
The boot desktop should look composed with no diagnostic terminal covering it.
Representative desktop/Files/Write compositions precede implementation; actual
rendered guest screenshots, not the mockups, are the final visual evidence.

## Work and acceptance

1. [x] Visual foundation: shared palette/spacing/state rules; proportional UI
   typography in multiple sizes; consistent icons and window decoration. Review
   actual guest screenshots for readability, alignment and clipping.
2. [x] Graphical startup: session-owned desktop, Terminal on demand, graphical
   startup/failure presentation with diagnostics available; preserve headless
   and rescue access. A fresh boot is useful without a shell command.
3. [x] Window management: minimize, maximize/restore, edge snapping, keyboard
   switching, predictable focus/placement and persisted geometry. Every running
   window remains accessible through panel overflow.
4. [x] Toolkit: layout containers/minimum sizes, clipping and scrolling rules,
   reusable menus/dialog behavior, complete text-field editing, keyboard focus
   traversal and consistent hover/pressed/disabled/focus states. Migrate real
   applications, remove replaced layout/state code.
5. [x] Desktop integration: graphical application metadata and searchable
   launcher, notifications/progress, useful persistent appearance settings.
6. [x] Workflows: redesign Files, Open/Save and Write, then align the remaining
   applications. Clear navigation, useful empty/error/loading states, familiar
   shortcuts, unsaved-close handling and accessible actions.
7. [x] Verification: boot/open/edit/save/switch without shell commands; actual
   guest graphical interaction, confined document access, window lifetime/focus,
   idle/redraw costs, compiler agreement and full system reproduction. Update
   visual fixtures to the new contracts without hiding performance regressions.

## Evidence and remaining limits

The implemented desktop boots directly into the guest session. The panel opens
Applications, Terminal and Files; the launcher searches friendly titles and
descriptions. Settings controls light/dark appearance, standard/larger interface
text and five backgrounds, and exposes Save workspace and Shut down. Failed
sessions open a recovery shell; repeated panel failures open Terminal.

The guest renders three proportional Inter sizes and a smooth Noto Sans Mono
12 by 20 document/terminal grid from native coverage data. The source fonts and
installed licenses use the SIL Open Font License. `test_ui_font.py` validates
every glyph. Actual guest screenshots are in [screenshots](screenshots), with
representative [Files](screenshots/files.png), [Write](screenshots/write.png),
[Settings](screenshots/settings.png), [dark appearance](screenshots/settings-dark.png)
and [Applications](screenshots/launcher.png)
views. `do.py shots` regenerates them. The browser picture uses an explicitly
identified local TLS capsule for reproducibility.

Panel overflow is paged. Alt+Space opens Applications, Ctrl+Alt+T opens Terminal,
Alt+Tab switches windows, Alt+F4 closes, Alt+F9 minimizes, Alt+F10 toggles maximize,
and Alt+Left/Right/Down snaps or restores. Title dragging also snaps at desktop
edges. Saved workspaces retain normal rectangles and maximized/snapped/minimized
state. Files provides Home/Up, location and search fields, content search, empty
states and common Open/Save dialogs; Ctrl+L and Ctrl+F focus its fields. Write
uses shared menus and Save/Discard/Keep editing decisions for each dirty buffer.
Tasks and Chat use the new container layout. Remaining apps inherit the shared
appearance, fields and keyboard behavior.

Verification on 2026-09-19:

- 115 Python tests; 99 Rust tests passed, one existing test ignored; 14 generated
  specification files current.
- All 42 screen cases passed, including console selection, window moves/resizes,
  menus, copy/paste, editor saves and image pixels.
- Guest GUI contracts cover font measurement/clipping, transparent document text,
  window operations, title repaint preservation and field editing/focus. A long
  browser-address regression checks the adjacent input buffer remains intact.
- Desktop-only workflows cover launch/edit/save, cancel/discard, keyboard
  preferences, dark reboot, graphical workspace saving and shutdown.
- Panel restart preserves an editor; reboot restores its exact normal rectangle,
  snap state and delegated document. Notifications, overflow/minimized restore
  and failed-session recovery pass actual graphical interaction tests.
- Confined document workflows, Files search/View-to-Paint cooperation, pipeline
  cancellation and recovery under CPU pressure pass. Headless reliability and
  session ownership/authorization tests pass. The Gemini graphical TLS fixture
  passes with the new font and geometry.
- Steady desktop cost is 2,584.2 guest instructions per frame (limit 3,000).
  Twenty-six editor keys under filesystem load complete redraw within 208.297 ms
  (limit 250 ms).
- A complete guest rebuild compiled 56 images from 160 source files and produced
  an identical 86,093,442-byte disk. Final application refinements are also rebuilt
  by the guest and compared as a complete disk against the current host build.

Limits: the framebuffer remains 1280 by 720; glyph coverage is ASCII/Latin-1,
without shaping, bidi or input methods. Text fields hold 80 characters; longer
programmatic values are bounded to that capacity. Paint and Browse retain fixed
content layouts with declared minimum sizes. Workspace restoration reopens
commands/windows, not exact cursor positions or arbitrary application state.
Notifications are short; the shell refinement retains the latest message behind
the bell, without a history center. There are no
virtual desktops, animated effects or general accessibility APIs in this milestone.
Everyday applications remain deferred for a separate discussion of specifics.
