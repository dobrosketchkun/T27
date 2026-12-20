# Input responsiveness

Implemented for ISA 2.6 / application ABI 1.7.

The input path distinguishes deliberate presses, automatic repeats and release.
The keyboard device keeps at most one repeat waiting. The guest window queue and
graphical terminal queue independently enforce the same limit, so draining the
device cannot transfer an unbounded repeat backlog into an application. Releasing
a key or losing native host-window focus cancels pending repeats. Deliberate
keypresses, including consecutive identical characters, retain their order and
are not coalesced. An edit already being executed can finish after release.

Native and WebAssembly frontends report repeat/release separately. `KBD_ACTION`
describes the event last read from `KBD_EVENT`: 0 press, 1 repeat, -1 cancellation.
Cancellation applies to pending repeats, not ordinary input. A still-held key can
produce fresh repeats after another key is released. GUI key events expose the
repeat marker in field C. By default the kernel consumes releases.

### Native game input

Use `window_control(id, 9, mode)` to opt in. Mode 1 delivers standalone
`KEY_CONTROL` presses and releases. Mode 2 also delivers key-up events for
other keys and `KEY_MODIFIERS` when modifiers change. Field B holds the
modifier trits. Field C is 0 on press, 1 on repeat and -1 on release.
Use mode 0 for the default behavior. Clear held state on guest focus loss
and on a native focus reset (`KEY_MODIFIERS` with field C equal to -1).

`window_control(id, 10, mode)` selects mouse reporting. Mode 1 adds
client-area hover events. Mode 2 requests relative input for the focused
window. Read cumulative X and Y in mouse event fields A and B, starting at
zero. Subtract the previous sample to get the displacement even when
motion events merge. Field C holds left, middle and right button trits.
Mode 0 restores ordinary pointer handling. Focus changes and closing the
window end capture. The native GUI uses raw mouse motion and releases
the host cursor when its window loses focus.

`window_control(id, 8, busy)` sets an explicit input boundary for synchronous
operations. Both transitions discard queued key/mouse input for that window;
while busy, new key/mouse events are ignored. Close, focus and resize events are
retained. Other windows, title-bar movement and desktop shortcuts remain usable.
`ui_busy_input()` also resets toolkit mouse gestures so a release cannot complete
a stale click. This is not a general rule that discards old typed text by age.

Browse uses this boundary for synchronous local reads and final page layout.
During network requests it handles window events, including Stop, Escape,
Close and replacement navigation. Page clicks and wheel events are consumed
while the page is empty. History advances only when a page succeeds.

## Guest jobs

Applications can include `jlib` in their `uses` file for one active job.
`job_start` creates fresh pipes and starts a child under the caller's existing
authority. The child must read its bounded request from stdin through EOF
before writing to stdout. The initial send is synchronous. Keep requests
small and do long work after reading them.

`job_ready` waits for either window input (0) or output including EOF (1).
It returns a negative value on error. Consume one window event or one pipe
read at a time, then wait again. Reads can split any message. At EOF call
`job_finish(0)` to collect the exit status. For cancellation, errors, window
close or a replacement request, call `job_finish(1)` to stop and reap the
child before starting another job. The worker must exit after its last
write and must keep stdout open until exit.

Browse sends the URL through stdin. The child resolves the host, negotiates
TLS and returns status, TLS fault, metadata length and a certificate
fingerprint followed by metadata and raw octets. Browse checks the fingerprint
against its own pin store before accepting content. Only a successful exit
after a complete stream makes the page available for saving.

## Scheduling after a keypress

When a deliberate keypress wakes a graphical application waiting for input,
the scheduler gives it up to five slices to handle the event. A present,
yield or blocking call ends the preference. Repeats cannot renew it. The
scheduler resumes scanning after the interrupted process, so a series of
keypresses cannot keep skipping one background worker.

## Validation

Run `python tests/reliability/responsiveness.py --runs 8` in the development
environment for 208 scripted keys across eight fresh sessions. The fixture
starts two filesystem workers after the first key of each session. The
result in `build/latency-result.json` includes two independent clocks and
the number of words written by the disk filler in each session. Check that
background work continues when comparing scheduling changes.
Run again with `--varying` to put a sequence number in each filler sector.
The default writes zeros. Both runs verify the first word of every saved
sector, so the two workloads distinguish repeated writes from changing data.

- Guest redraw completion uses the editor's tick reading after handling a key.
  The existing 250 ms bound applies to this simulated time.
- Host presentation measures scripted device injection through the first
  successful native buffer presentation containing the final glyph. The
  frontend hashes a specified row of cells after each present. The test
  verifies the final alphabet against the guest font and checks each cell's
  first match. Keys presented together receive the same end timestamp.
- With `--input-trace`, each disk flush reports start and end times on the
  same host clock and the number of bytes persisted. The benchmark records
  the overlap with each key's delivery window in `host_present_ms.flush_overlap_ms`.
  For incremental updates, `write_overlap_ms` covers grouping, encoding,
  seeking and writing. `sync_overlap_ms` covers the host `sync_data` call.
  Opening, checking and closing the file and the initial image checkpoint
  count only toward the overall flush interval. A single flush can delay
  several keys. Use `incremental_flushes_per_run` for cumulative phase times
  and byte counts without double counting.

Host results include tracing overhead and vary with host load. They exclude
physical keyboard and monitor latency. The cell grid is specific to the
fixture's default desktop layout. If it moves, update the verified origin in
`tests/reliability/responsiveness.py` along with the expected layout.

- Device tests inject 1000 repeats, check the bound and verify that release
  retains two deliberate identical presses.
- A real guest window stalls for five guest seconds. Tests confirm one pending
  held repeat, none after release, preserved ordinary typing, discarded busy
  clicks/wheel/keys, retained Close, and accepted fresh input after resuming.
- The same stalled-consumer checks cover the graphical terminal input queue.
- Write receives an initial Enter, 300 repeat events and a release. Saving after
  release and again after a longer run produces identical text. Scheduling can
  affect how many repeats arrive before release. Neither save may include a
  continuing edit backlog.
- A local TLS Gemini fixture verifies the request has reached the server
  before releasing a response. Repeated clicks and scrolling leave the page
  at the top. Separate runs withhold the reply through Stop, navigation to a
  local document and Close. The test checks the resulting screen each time.
- Native fast checks and the WebAssembly release build pass. Existing desktop
  and document workflows pass, including save/cancel/discard and reboot.
- Current executable headers run and obsolete headers are rejected. The guest
  compiler/assembler build a multi-file application; source debugging, repair
  and reboot pass with the regenerated ISA 2.6 / ABI 1.7 SDK.

The regression fixtures are `tests/reliability/gui_input.py` and
`tests/reliability/input_browse.py`, included in the integration suite. The native
input test script accepts `ESC[code;modifiers;actionu`; the optional action uses
the device values above. This is a test injection extension, not terminal output.

Local logs: `build/input-fast.log`, `input-queues.log`, `input-write.log`,
`input-console.log`, `input-browse.log`, `input-workflows.log`, `input-abi.log`
and `input-development.log`. No compatibility path is retained for old images;
the full system and guest SDK are rebuilt against the current contracts.
