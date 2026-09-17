# Release bundles, version 1

A release is `/systems/<version>/kernel`, a flat `system/` directory and
`release.manifest`. `bootctl prepare` copies the current kernel and base;
after editing the candidate, `bootctl seal` writes its manifest atomically.
`verify` and `stage` reject missing, changed, added or removed members, duplicate
names, malformed records, modes, incompatible contracts and trailing data.

The manifest is word encoded, with nine header words: magic 2701, version 1,
ISA major/minor, required application ABI major/minor, required feature mask,
member count (2..243), digest algorithm (0 Adler-32, 1 SHA-256). Each 66-word
record contains file length in words, mode, 32 digest octets, and a 32-word
zero-terminated relative path. Adler-32 occupies four big-endian octets followed
by 28 zero octets. Exactly one
`kernel` and one `system/sh` are required. Other paths are single leaves under
`system/`; traversal, leading dots and non-printable characters are rejected.

The digest hashes the same bytes as the file's raw `.timg` encoding: for each
word, three balanced trytes in least-significant-first order, each represented
by a little-endian signed 16-bit integer. Hashing is incremental in the guest.
`seal` defaults to Adler-32 for practical local corruption checking;
`seal <version> sha256` opts into the much slower software SHA-256 digest.
Neither mode authenticates a publisher; the manifest is not signed.

After booting the candidate, `bootctl health <version>` verifies its manifest,
runs the resumable filesystem check, launches its shell, and saves, reads and
removes a health probe with a durability barrier. It then attests health to the
kernel for that running candidate. `confirm` is refused before this explicit
step. The attestation is administrative and lasts only for the current boot;
it does not promise future health or prevent an administrator modifying files.
