# Native archive format, version 1

An archive is an ordinary file of native words, not an octet serialization.
The first six words spell `T27AR1`. Each entry contains four words: filesystem
kind (file or directory), relative path length, payload length in words, and
file mode. The non-NUL-terminated path follows, then payload words. Directories
have zero payload and precede their children. A zero kind ends the entries.
One checksum word follows; EOF must immediately follow it.

The checksum starts at zero and folds every preceding word (including the
zero end marker) as `h = (257*h + word) mod 1000000007`, with nonnegative
remainder. It detects accidental corruption; it is not an authenticity proof.

Paths are relative, nonempty, shorter than PATH_MAX_WORDS, and have no empty,
`.` or `..` components, backslash or control characters. NUL is forbidden.
Extraction requires a new root, rejects duplicate paths, and validates the
complete archive before creating that root. Individual restored files use
staged replacement. A later extraction error (including duplicate entries or storage failure) can
leave a partial new root;
it never overwrites an existing restore root. Input must remain unchanged
between validation and extraction. Directories receive normal mkdir modes;
file modes are preserved. Creation rejects output within the source tree.
