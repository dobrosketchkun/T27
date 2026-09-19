# File Transfer

Implementation plan

1. Extend the existing datagram transfer protocol for directory inspection and creation; stage incoming files and publish only complete transfers.
2. Add recursive, checked host transfers with explicit binary/text conversion, conflict refusal, progress and cancellation support.
3. Add a Windows desktop companion with host and guest folder panes, native selection, send/receive and cancel controls. Embed it in t27-copy so the packaged application needs no Python.
4. Make the guest File Transfer app discoverable, explain connection setup, show activity, and allow access to be stopped. Enable the local link for interactive simulator sessions.
5. Exercise real guest transfers (nested/empty folders, binary and text, conflicts and interrupted writes), compile and review both interfaces, then document the workflow.

Directory transfers preserve the tree, including empty folders. Existing destination roots are refused; choose another name or move the old item first. Completed files remain after cancellation; the current incoming file is staged and never exposed as complete. This is a local transfer service, not an authenticated Internet file server.
