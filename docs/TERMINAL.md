# Working in the terminal

Run `manual` for the installed command index, `manual search` to filter it,
or `manual | pager` to browse. Individual new tools accept `--help`.
Application ABI 1.6 adds inherited terminal dimensions and native console
presentation controls. Rebuild the system; old binaries are not retained.

## Read, search, transform and compare

```
cat build.log | search -n error | tee errors.txt
head -n 20 build.log
tail -n 30 build.log
sort names.txt | uniq > unique.txt
cut -f 2 -d : records.txt
search /workspace TODO
find /workspace -name main -type f
ls -1 /workspace
cmp original.txt saved.txt
diff original.txt saved.txt
```

`search directory text` recursively emits path:line matches. Stream search
accepts `search [-n|-c|-l] text [file ...|-]`; text is literal and case-sensitive.
`find -name` uses a literal substring, not a wildcard. `find -0` and `ls -0`
separate names with NUL for unambiguous machine consumption. `diff` emits a
readable native line-change report, not a patch format or a minimal edit script.
Search/comparison return 0 for matches/equality, 1 for no match/difference,
and 2 for errors. Other new tools return 0 on success and 2 on error.

Native text uses one character per word. `wc` reports newline and native-word
counts, not whitespace-separated words. `cat`, `cp`, `tee`, `cmp` and archives
preserve native words, including binary payloads. `textconv` handles UTF-8
import/export explicitly. The terminal reference distinguishes ordinary tools,
desktop services and developer probes; executable directories alone are not a
help system.

`pager [file|-]` supports arrows, space/b for pages, g/G for first/last line,
`/` search, n next match and q quit. Horizontal arrows reveal long lines.
It reads control keys from stderr so stdin can remain a pipeline. Both pager
and editor require stderr attached to the terminal. Graphical dimensions are
queried on input/redraw; serial terminals use an 80x24 default.

## Edit without the desktop editor

`edit file` opens the full-screen terminal editor. Arrow keys, Home/End and
PageUp/PageDown navigate. Ctrl+B starts a selection, movement extends it,
Ctrl+W copies, Ctrl+K cuts, and Ctrl+Y pastes within the editor. Ctrl+F searches,
Ctrl+G finds the next match, and Ctrl+R finds/replaces the next occurrence.
Ctrl+Z undoes, Ctrl+S saves through a checked sibling replacement, and Ctrl+Q
quits. Unsaved changes require a second consecutive Ctrl+Q to discard.
**Ctrl+C cancels the process; it is not Copy.** Tabs are preserved and displayed
as one marked cell. `ed` remains the small line-oriented recovery editor.

The editor holds at most 531441 native words and 81 undo edits. Pager accepts
531441 words; sort/tail/diff accept that many words and 19683 lines per input.
uniq/cut/stream-search lines are limited to 19682 words. Bounds fail explicitly.
Sort normalizes a final unterminated line to a newline when ordering lines.
There is no implicit binary-to-text conversion.

## Directory operations and backups

```
cp -r /workspace/project /workspace/project-copy
cp -n first.txt second.txt /workspace
mv first.txt second.txt /workspace
archive create /project.arc /workspace/project
archive list /project.arc
archive extract /project.arc /restored-project
rm -r /workspace/project-copy
```

`cp` replaces files atomically; `-n` keeps existing files. Multiple sources
require a directory destination. Copying a tree into itself is rejected after
lexical path normalization. `rm -r` is explicit and refuses the filesystem root.
Tree operations are bounded at 81 nested levels and the filesystem path limit.
They are not whole-tree transactions: failure can leave completed earlier items.

Archives preserve empty directories, native file payloads and file modes.
Extraction validates format, paths and checksum before creating a new restore
root, and refuses an existing root. A later extraction error, including duplicate entries or an I/O failure, can
leave a partial new root. Keep the input unchanged while restoring. Directory modes use normal
mkdir defaults. The checksum detects accidental corruption, not tampering.
See [the format](../spec/archive.md).

## Scripts and interactive use

```
# sh -e build-script project-directory
if test -d "$1"
    echo building "$1"
else
    echo missing directory
    exit 1
fi
for FILE in first.txt second.txt
    cp "$FILE" /workspace
 done
while test -e /work-pending
    rm /work-pending
done
search -c error build.log || echo no-errors
```

Control headers and terminators occupy separate lines; optional `then`/`do`
can occupy their own line. Nesting is limited to 16 blocks. `for` values are
expanded once and assigned through the existing environment (56-character
values, nine variable slots). `$0` is the script path, `$1` through `$9` are
positional arguments, and `$#` is their count. `&&` and `||` evaluate left to
right and expand executed commands when reached. Tested failures in conditions
and guarded commands do not stop `sh -e`; unhandled failures do. Pipelines fail
if any stage fails. Background commands remain prohibited in scripts.

Commands remain limited to 728 characters and nine pipeline stages. There is
no command substitution, wildcard expansion or general semicolon syntax.
Builtins do not support redirection, pipelines or backgrounding; these forms
are rejected explicitly. `test` supports -e/-f/-d, -n/-z and string =/!=.

Tab completes commands and paths (including quoted names); ambiguous matches
show candidates and extend the common prefix. Up/Down recall 24 full-length
commands, persisted in `/settings/shell-history`. A leading space opts out.
Concurrent terminals have separate in-memory histories; the last save wins.
`jobs` lists running/completed background children; `wait [pid]` collects exit
statuses, including already-finished children. Completed entries are bounded
by the process capacity and reused when new jobs need space. Ctrl+C cancels
the foreground process group. Suspend/resume and foreground transfer remain
unimplemented; the kernel currently has cancellation, not suspension.

## Verification

The terminal command, editor, shell and graphical reliability tests run actual
guest programs. They cover pipelines, errors, recursive operations, archive
restore/corruption/traversal, nested scripts, completion/history, retained job
statuses, selection/undo/saving, console rendering and piped paging.
See [the implementation plan](TERMINAL_MATURITY.md) for final build evidence.
