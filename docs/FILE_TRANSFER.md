# File Transfer

## Use it

1. Boot the graphical OS normally. Interactive simulator sessions now set up the local transfer link automatically (guest UDP port 9001, host port 9002).
2. In the guest, open **Applications > File Transfer**. Its window explains access, shows activity, opens the local `/workspace` folder in Files, and stops sharing when closed.
3. On Windows, double-click **transfer.cmd** in this checkout, or **t27-transfer.exe** in the packaged system. Developers can also run `do.py transfer`. No Python is needed by the packaged Windows app.
4. Click **Add files...** or **Add folders...**. The native Windows Explorer picker supports multiple selections. Repeat to combine items from different locations, or drag them from Explorer into the package.
5. Review the package, remove unwanted items, and set **Destination folder in T27** (default `/workspace`). Press **F2** on an item to change its destination name without renaming the Windows original. Click **Send package**. Entire folder trees, including empty folders, are copied.

The package shows each item's source and state: Ready, Sending, Sent, Failed or Cancelled. Sent items stay visible and are excluded from subsequent sends; failed and cancelled items can be retried. Exact duplicate source paths are ignored. Conflicting destination names are caught before sending. **Clear package** removes the queue, not the files.

To receive, open the **Receive from T27** tab, browse the guest and select items. **Receive selected...** opens a native Windows folder picker for the destination. There is no custom Windows filesystem browser and no recursive scan when adding a folder; traversal runs in the transfer worker.

The guest starts at `/workspace`, creating it when necessary. On the Receive tab, Enter opens the typed guest folder; double-click enters a folder and Up returns to its parent. Connection settings are on their own tab; use the port controls only if the simulator was started with different `--net` / `--net-peer` values. For a terminal simulator, specify `--net 9001 --net-peer 9002` and run `share` first. Scripted `--frames` runs keep their explicit network configuration.

## File representations

Choose the representation before transferring. It applies to the whole send package or receive selection, including every file inside folders:

| Mode | Use for | Conversion |
| --- | --- | --- |
| Raw files | PNG, JPEG, UTF-8 octet files and ordinary binary files | One host octet per guest word; octets return unchanged |
| Packed binary (DOOM WAD) | Binary files for apps that understand the packed format | Byte count followed by five little-endian octets per word, padded with zeros |
| Convert native text | Native T27 sources and Write documents | UTF-8 on Windows, one Unicode character per guest word |
| Native T27 words | Native archives and arbitrary guest word data | Lossless three signed 16-bit little-endian trytes per word; host files in this mode are T27 data, not ordinary byte formats |

Raw export refuses words outside 0–255. Native text refuses invalid Unicode, and native-word import rejects malformed encodings. Nothing silently substitutes characters. Keep mixed binary/text folder trees in Raw mode unless all files use the selected representation.

## Conflicts, cancellation and limits

On a guest file conflict, enter a new name and choose **Rename** to resume
the queue, or choose **Replace** to overwrite just that file. For replacement,
first click **Allow replacements** in the guest. This enables replacement
for connected peers until you click **Block replacements** or stop sharing.
Use it only on a trusted local link. The default is off. Only writable data
files can be replaced. An open destination must be closed before publication.
The old file stays in place during upload, so both files must fit on disk.
**Rename** changes the incoming file's destination only. **Cancel** stops the remaining queue.

F2 also edits a queued destination before sending. Folder uploads and
downloads still refuse existing roots. Folder trees are never merged.

Progress shows the current file and item count, with word counts during large uploads. Cancel stops the remaining queue and aborts the guest's active upload. Completed files and folders remain. Incoming guest files are staged and published only after the complete transfer is checked and synchronized. Closing File Transfer removes its pending file; abandoned uploads also expire after 30 seconds of guest time. Host downloads are staged alongside their destination and published without replacement using a hard link; the destination filesystem must support hard links (including NTFS). A forcibly terminated host may leave a `.t27-pending-*` temporary file, which can be deleted.

Guest filenames support up to 215 Unicode characters (not bytes). Transfer paths have a 240-character limit, with a shorter parent limit for the guest's sibling staging filename. Long names, host symlinks/junctions, unsafe Windows names and case-insensitive receive collisions fail with an explanation. The current guest directory listing buffer holds 6,561 words; oversized listings fail rather than being truncated. Transfers are sequential and use one connection at a time. The host GUI currently supports Windows; the command-line client supports other native host platforms.

Sharing permits connected peers to read files and create new files and folders, across the guest filesystem. It is intended for a local simulator link, has no authentication, and is enabled only while the guest app runs. Closing its window stops access.

## Command-line equivalent

For replacement, enable it in the guest window or start the guest server
with `share replace`. The client requires `--replace` for each existing
destination. Omit that flag when creating a file. See the [DOOM guide](DOOM.md)
for the IWAD workflow.

```
t27-copy --recursive Photos t27:/workspace/Photos
t27-copy --recursive t27:/workspace/Photos ReceivedPhotos
t27-copy --packed --replace DOOM.WAD t27:/apps/doom.wad
t27-copy --text notes.txt t27:/workspace/notes.txt
t27-copy --words t27:/workspace/backup.t27ar backup.t27ar
t27-copy --list t27:/workspace
```

Destinations are exact new paths, including the final filename or folder name.

## Implementation and validation

Completed: directory inspection/creation in `spec/transfer.toml`; checked recursive transfers; staged guest writes; explicit encodings; Windows package queue with native Explorer pickers embedded in the native distribution; guest launcher entry and network policy; automatic local link for interactive sessions.

`tests/reliability/transfer.py` exercises real guest transfers, nested and empty directories, binary and text round trips, conflicts, limits and interruption. On Windows it also operates the host GUI's actual Add/Remove/Clear/Send/Receive/Cancel handlers through `transfer_gui.ps1`. `native_picker.py` exercises the real Windows dialogs and verifies returned file/folder selections and cancellation. The GUI uses the native client; guest code performs every guest filesystem operation.

Host UI revision: replace local directory browsing with native file/folder selection; keep a reviewable mixed-location package; move receive browsing and connection settings to separate tabs; verify selection, queue changes, transfers and cancellation.


Filename support uses filesystem version 5 and application ABI 2.0. Directory
records occupy one sector and store up to 215 characters plus a terminator.
Files, folders, rename dialogs and the shared save picker use this capacity.
Names and full paths exceeding their limits are rejected, never truncated.
There is no reader for the previous disk format. Rebuild an old disposable disk
with `do.py boot --fresh`; this discards its contents, so first export anything
you want to keep using the previous build. The update does not erase disks.

Both transfer windows show per-file percentage progress alongside word/block
counts. The sender announces the file size before uploading; retries do not
inflate progress. 100% means the transfer closed successfully, including an
empty file. Folder/package transfers report each file in turn.
