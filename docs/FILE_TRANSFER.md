# File Transfer

## Use it

1. Boot the graphical OS normally. Interactive simulator sessions now set up the local transfer link automatically (guest UDP port 9001, host port 9002).
2. In the guest, open **Applications > File Transfer**. Its window explains access, shows activity, opens the local `/workspace` folder in Files, and stops sharing when closed.
3. On Windows, double-click **transfer.cmd** in this checkout, or **t27-transfer.exe** in the packaged system. Developers can also run `do.py transfer`. No Python is needed by the packaged Windows app.
4. Choose a Windows folder on the left. Browse the guest destination on the right. Double-click folders to enter them; use Up to return. Select files or folders with Ctrl/Shift, then **Send to T27** or **Receive from T27**. Entire trees, including empty folders, are copied.

Both panes have editable location fields. Enter opens the typed folder. The guest starts at `/workspace`, creating it when necessary. Use the host port controls only if the simulator was started with different `--net` / `--net-peer` values. For a terminal simulator, specify `--net 9001 --net-peer 9002` and run `share` first. Scripted `--frames` runs keep their explicit network configuration.

## File representations

Choose the representation before transferring. It applies to every file selected, including all files in selected folders:

| Mode | Use for | Conversion |
| --- | --- | --- |
| Raw files | PNG, JPEG, UTF-8 octet files and ordinary binary files | One host octet per guest word; octets return unchanged |
| Convert native text | Native T27 sources and Write documents | UTF-8 on Windows, one Unicode character per guest word |
| Native T27 words | Native archives and arbitrary guest word data | Lossless three signed 16-bit little-endian trytes per word; host files in this mode are T27 data, not ordinary byte formats |

Raw export refuses words outside 0–255. Native text refuses invalid Unicode, and native-word import rejects malformed encodings. Nothing silently substitutes characters. Keep mixed binary/text folder trees in Raw mode unless all files use the selected representation.

## Conflicts, cancellation and limits

Existing destination roots are refused. Rename or move the old item in Windows Explorer or guest Files before retrying. A folder copy does not merge or overwrite an existing tree.

Progress shows the current file and item count, with word counts during large uploads. Cancel stops the remaining queue and aborts the guest's active upload. Completed files and folders remain. Incoming guest files are staged and published only after the complete transfer is checked and synchronized. Closing File Transfer removes its pending file; abandoned uploads also expire after 30 seconds of guest time. Host downloads are staged alongside their destination and published without replacement using a hard link; the destination filesystem must support hard links (including NTFS). A forcibly terminated host may leave a `.t27-pending-*` temporary file, which can be deleted.

Guest filenames have a 23-character limit. Transfer paths have a 240-character limit, with a shorter parent limit for the guest's sibling staging filename. Long names, host symlinks/junctions, unsafe Windows names and case-insensitive receive collisions fail with an explanation. The current guest directory listing buffer holds 6,561 words; oversized listings fail rather than being truncated. Transfers are sequential and use one connection at a time. The host GUI currently supports Windows; the command-line client supports other native host platforms.

Sharing permits connected peers to read files and create new files and folders, across the guest filesystem. It is intended for a local simulator link, has no authentication, and is enabled only while the guest app runs. Closing its window stops access.

## Command-line equivalent

```
t27-copy --recursive Photos t27:/workspace/Photos
t27-copy --recursive t27:/workspace/Photos ReceivedPhotos
t27-copy --text notes.txt t27:/workspace/notes.txt
t27-copy --words t27:/workspace/backup.t27ar backup.t27ar
t27-copy --list t27:/workspace
```

Destinations are exact new paths, including the final filename or folder name.

## Implementation and validation

Completed: directory inspection/creation in `spec/transfer.toml`; checked recursive transfers; staged guest writes; explicit encodings; Windows two-pane GUI embedded in the native distribution; guest launcher entry and network policy; automatic local link for interactive sessions.

`tests/reliability/transfer.py` exercises real guest transfers, nested and empty directories, binary and text round trips, conflicts, limits and interruption. On Windows it also operates the host GUI's actual Send/Receive buttons through `transfer_gui.ps1`. The GUI uses the native client; guest code performs every guest filesystem operation.
