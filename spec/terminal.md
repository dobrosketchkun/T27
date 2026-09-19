# Terminal text presentation

Native character words remain the terminal stream. Form feed clears the page.
The graphical console also interprets ESC `[` CSI sequences: `row;column H`
(or `f`) positions the cursor using 1-based clamped coordinates; `K`, `1K`,
`2K` erase after/before/all of the current line; `7m` selects inverse rendition;
`0m` and `27m` reset it. State survives split writes. Unknown sequences are
consumed. This is a deliberately small terminal protocol, not a VT emulator.
The serial console passes these sequences to its terminal unchanged.

WINDOW_INFO selector -2 reports the graphical terminal attached to stdout,
including dimensions, even when the calling child does not own its window.
Serial callers receive -1 and use a documented 80x24 default. Interactive
pipeline applications read control keys from inherited stderr, leaving stdin
for data. They therefore require stderr to remain attached to the terminal.

Private mode CSI `?9001h` enables application PageUp/PageDown delivery;
`?9001l` returns those keys to console scrollback. Ending a foreground job also
resets this mode. Control-letter events become control character words in a
console; Ctrl+C retains its process-group cancellation meaning.

Cancelling a graphical foreground job discards its queued console keys and
paste remainder. If it left application mode active, ending the job clears
that presentation before the shell resumes. Queued document input must never
become a shell command after cancellation.
