# Incremental persistence and redo recovery

Format 4 requires a journal. Both image builders reserve the final 729 physical
sectors at creation and put its start in superblock word 8. The logical volume
ends there. Missing journals and obsolete formats are rejected; rebuild images
with the current tools. There is no migration or alternate persistence mode.

Device flushes persist dirty sectors. The first flush initializes the backing
file, and restoring a snapshot requires a whole-image checkpoint before further
sector writes. These checkpoints establish the backing image for the current
machine state; they are not an alternative filesystem durability contract.

The journal contains one header sector, 4 descriptor sectors and up to 486
sector images. Each descriptor is [home sector, checksum]. The checksum starts
at the home sector number and folds all 243 words as `checksum = checksum * 31 + word`, with
ordinary 27-trit wraparound. It detects accidental corruption, not tampering.
Header words are magic 8104, version 2, committed record count and
`magic + version + 31 * count`. The fourth word detects count corruption,
including an incorrect transition to an empty log. Remaining
header words are zero. A zero count means there is no committed transaction.
Only the current header version is accepted.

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

During an automatic write checkpoint, the kernel may let a window blocked
on keyboard input repaint once, either before the first barrier or after a
batch of up to 16 home-sector writes. During replay the committed header
stays intact and the kernel saves the next journal slot. It validates and
applies all remaining entries before the home-sector barrier, with no
further repaint detours. The writer cannot return during this interval.
Only the waiting window runs, with a bounded timer budget. Presenting,
blocking, requesting storage or exhausting that budget finishes the
checkpoint before normal scheduling resumes. The writer receives any I/O
error. Explicit synchronization still runs all phases without a detour.

Sector persistence is the emulator's failure unit. Tests interrupt writes at
every durability phase, including recovery; this model does not claim to emulate
all host-filesystem or physical-device failure modes.
