# Incremental persistence and redo recovery

The optional format-3 journal extension uses superblock word 8. Zero retains
legacy whole-image durability. A new kernel reserves the final 729 physical
sectors only if every sector there is free, reduces the logical volume length
and writes the extension using an atomic checkpoint. A full legacy disk keeps
atomic persistence until space is made available. Existing files never move.
Pre-journal kernels preserve the extension and logical size while using default atomic
device flushes. New kernels explicitly enable incremental device mode.

The journal contains one header sector, 4 descriptor sectors and up to 486
sector images. Each descriptor is [home sector, checksum]. The checksum starts
at the home sector number and folds all 243 words as `checksum = checksum * 31 + word`, with
ordinary 27-trit wraparound. It detects accidental corruption, not tampering.
Header words are magic 8104, version 2, committed record count and
`magic + version + 31 * count`. The fourth word detects count corruption,
including an incorrect transition to an empty log. Remaining
header words are zero. A zero count means there is no committed transaction.
The ROM can recover earlier version-1 logs; the kernel upgrades an empty
version-1 header using an atomic checkpoint before enabling sector persistence.

Writes go to log images; reads consult the pending mapping. Synchronization:

1. Flush every data image and descriptor while the committed count is zero.
2. Write and flush a header with the committed count.
3. Replay every image to its home sector and flush.
4. Clear the committed count and flush before reusing the log.

ROM recovery precedes boot-selector reads. It validates bounds and all record
checksums before replaying anything; it leaves the committed header intact
until home writes are durable. Repeated recovery is idempotent. The kernel also
validates journal state at mount. A malformed committed journal fails closed.

The kernel checkpoints between syscalls when 81 distinct home sectors are
pending. Transfers are bounded to one sector per filesystem read/write syscall;
guest runtime writes finish short transfers. Remaining capacity accommodates
metadata flushes. Exhaustion poisons the mount rather than publishing a partial
transaction. A reboot restores the last committed transaction.

Sector persistence is the emulator's failure unit. Tests interrupt writes at
every durability phase, including recovery; this model does not claim to emulate
all host-filesystem or physical-device failure modes.
