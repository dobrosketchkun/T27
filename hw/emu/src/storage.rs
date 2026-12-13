//! Host persistence for a block image: write and flush a sibling, then replace.
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

static NEXT: AtomicU64 = AtomicU64::new(0);

/// The mount barrier can sync the image already on disk when every tryte
/// matches. Never suppress a failed sync or trust only the file's size.
pub(crate) fn sync_matching_image(path: &Path, image: &[i16]) -> io::Result<bool> {
    if !fs::symlink_metadata(path).is_ok_and(|m| m.is_file()) {
        return Ok(false);
    }
    let mut file = OpenOptions::new().read(true).write(true).open(path)?;
    if file.metadata()?.len() != image.len() as u64 * 2 {
        return Ok(false);
    }
    let mut buf = vec![0; 64 * 1024];
    for part in image.chunks(buf.len() / 2) {
        let bytes = &mut buf[..part.len() * 2];
        file.read_exact(bytes)?;
        if bytes.chunks_exact(2).zip(part).any(|(pair, value)| {
            i16::from_le_bytes([pair[0], pair[1]]) != *value
        }) {
            return Ok(false);
        }
    }
    file.sync_data()?;
    Ok(true)
}

pub fn atomic_write(path: impl AsRef<Path>, bytes: &[u8]) -> io::Result<()> {
    let path = path.as_ref();
    let parent = path.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let name = path.file_name().ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing file name"))?;
    let (temporary, mut file) = loop {
        let mut leaf = name.to_os_string();
        leaf.push(format!(".tmp-{}-{}", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed)));
        let temporary = parent.join(leaf);
        match OpenOptions::new().write(true).create_new(true).open(&temporary) {
            Ok(file) => break (temporary, file),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    };
    let result = (|| {
        file.write_all(bytes)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&temporary, path)?;
        // POSIX requires the directory entry itself to be flushed too.
        #[cfg(unix)]
        fs::File::open(parent)?.sync_all()?;
        Ok(())
    })();
    if result.is_err() { let _ = fs::remove_file(&temporary); }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn duplicate_sectors_preserve_pending_writes_and_clean_barriers() {
        use crate::devices::{Block, Device};
        let path = std::env::temp_dir().join(format!("t27-duplicate-{}.timg", std::process::id()));
        let mut block = Block::new(vec![0; 9], 3);
        block.set_backing(0, &path);
        block.deliver(0, &[0; 3]);
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes(), 18);
        block.deliver(0, &[0; 3]);
        block.deliver(1, &[-2; 3]);
        block.deliver(1, &[-2; 3]);
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes(), 24);
        assert_eq!(&fs::read(&path).unwrap()[6..12], (-2i16).to_le_bytes().repeat(3));
        block.deliver(1, &[-2; 3]);
        block.write(4, 2).unwrap();
        assert!(!block.io_failed());
        assert_eq!(block.persisted_bytes(), 24);
        // Even a completely clean barrier must check the backing file.
        fs::write(&path, [0; 6]).unwrap();
        block.write(4, 2).unwrap();
        assert!(block.io_failed());
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn grouped_writes_preserve_gaps_and_sector_fault_boundaries() {
        use crate::devices::{Block, Device};
        use std::cell::Cell;
        use std::rc::Rc;

        let path = std::env::temp_dir().join(format!("t27-grouped-{}.timg", std::process::id()));
        let sectors: Vec<i64> = (1..=130).chain(133..=135).collect();
        for cut in [1, 3, 128, 129, 131, 133, 134] {
            let mut block = Block::new(vec![0; 136 * 3], 3);
            block.set_backing(0, &path);
            block.inject_fault(3, cut);
            block.write(4, 2).unwrap();
            let observed = Rc::new(Cell::new(None));
            let result = observed.clone();
            block.observe_flushes(move |timing, end, bytes| {
                assert!(end >= timing.start);
                if let Some(sync) = timing.sync_start {
                    assert!(timing.start <= timing.write_start.unwrap());
                    assert!(timing.write_start.unwrap() <= sync);
                    assert!(sync <= timing.sync_end.unwrap() && timing.sync_end.unwrap() <= end);
                }
                result.set(Some(bytes));
            });
            for &sector in sectors.iter().rev() {
                block.deliver(sector, &[sector as i16; 3]);
            }
            block.write(4, 2).unwrap();
            assert_eq!(block.io_failed(), cut <= sectors.len() as i64);
            assert_eq!(observed.get(), Some((cut as u64 - 1) * 6));
            let mut expected = vec![0u8; 136 * 6];
            for &sector in &sectors[..cut as usize - 1] {
                let at = sector as usize * 6;
                expected[at..at + 6].copy_from_slice(&(sector as i16).to_le_bytes().repeat(3));
            }
            assert_eq!(fs::read(&path).unwrap(), expected, "cut {cut}");
        }
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn mount_sync_reuses_only_a_matching_in_place_image() {
        use crate::devices::{Block, Device};
        use t27_core::isa::format::SECTOR_TRYTES;
        let path = std::env::temp_dir().join(format!("t27-mount-{}.timg", std::process::id()));
        let name = path.to_str().unwrap();
        let size = SECTOR_TRYTES as usize;
        let image = vec![-17i16; size * 100];
        let bytes = (-17i16).to_le_bytes().repeat(image.len());
        fs::write(&path, &bytes).unwrap();
        let mut block = Block::new(image, SECTOR_TRYTES);
        block.set_primary_output(Some(name), name);
        assert!(!block.backing_initialized(0));
        block.write(4, 2).unwrap();
        assert_eq!(block.read(5), Some(0));
        assert!(block.backing_initialized(0));
        assert_eq!(block.persisted_bytes(), 0);
        block.deliver(1, &vec![3; size]);
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes(), size as u64 * 2);
        let updated = fs::read(&path).unwrap();
        assert_eq!(&updated[size * 2..size * 4], [3, 0].repeat(size));

        // Same length, different content at the very end.
        let mut corrupt = updated.clone();
        *corrupt.last_mut().unwrap() ^= 1;
        fs::write(&path, corrupt).unwrap();
        block.set_primary_output(Some(name), name);
        block.write(4, 2).unwrap();
        assert_eq!(fs::read(&path).unwrap(), updated);
        let baseline = block.persisted_bytes();
        block.set_primary_output(Some("other"), name);
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes() - baseline, bytes.len() as u64);
        let saved = block.save();
        block.set_primary_output(Some(name), name);
        block.load(&saved);
        let baseline = block.persisted_bytes();
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes() - baseline, bytes.len() as u64);
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn incremental_flush_writes_only_dirty_sectors_and_preserves_failed_prefix() {
        use crate::devices::{Block, Device};
        use t27_core::isa::format::SECTOR_TRYTES;
        let path = std::env::temp_dir().join(format!("t27-incremental-{}.timg", std::process::id()));
        let size = SECTOR_TRYTES as usize;
        let mut block = Block::new(vec![0; size * 3], SECTOR_TRYTES);
        block.set_backing(0, &path);
        block.write(4, 2).unwrap();
        assert_eq!(block.read(5), Some(0));
        let baseline = block.persisted_bytes();
        block.deliver(1, &vec![7; size]);
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes() - baseline, size as u64 * 2);
        let durable = fs::read(&path).unwrap();
        assert_eq!(&durable[size * 2..size * 4], [7, 0].repeat(size));
        block.inject_fault(3, 2);
        block.write(4, 2).unwrap(); // arm injection
        block.deliver(0, &vec![8; size]);
        block.deliver(2, &vec![9; size]);
        block.write(4, 2).unwrap();
        assert_eq!(block.read(5), Some(-1));
        assert!(block.io_failed());
        let cut = fs::read(&path).unwrap();
        assert_eq!(&cut[..size * 2], [8, 0].repeat(size));
        assert_eq!(&cut[size * 4..], vec![0; size * 2]);
        fs::remove_file(path).unwrap();
    }
    #[test]
    fn restored_incremental_disk_checkpoints_snapshot_before_sector_updates() {
        use crate::devices::{Block, Device};
        use t27_core::isa::format::SECTOR_TRYTES;
        let path = std::env::temp_dir().join(format!("t27-restored-{}.timg", std::process::id()));
        let size = SECTOR_TRYTES as usize;
        let mut block = Block::new(vec![0; size * 3], SECTOR_TRYTES);
        block.set_backing(0, &path);
        block.write(4, 2).unwrap();
        block.deliver(1, &vec![7; size]);
        let saved = block.save(); // includes unflushed working data
        block.deliver(2, &vec![9; size]);
        block.write(4, 2).unwrap();
        block.load(&saved);
        block.write(4, 2).unwrap();
        assert_eq!(block.read(5), Some(0));
        let durable = fs::read(&path).unwrap();
        assert_eq!(&durable[size * 2..size * 4], [7, 0].repeat(size));
        assert_eq!(&durable[size * 4..], vec![0; size * 2]);
        let baseline = block.persisted_bytes();
        block.deliver(0, &vec![8; size]);
        block.write(4, 2).unwrap();
        assert_eq!(block.persisted_bytes() - baseline, size as u64 * 2);
        fs::remove_file(path).unwrap();
    }
    #[test]
    fn injected_transfer_failure_replays_and_never_supplies_stale_data() {
        use crate::devices::{Block, Device};
        use t27_core::isa::format::SECTOR_TRYTES;
        let mut block = Block::new(vec![7; SECTOR_TRYTES as usize], SECTOR_TRYTES);
        block.inject_fault(1, 1);
        block.write(4, 2).unwrap();
        let saved = block.save();
        for _ in 0..2 {
            block.write(4, 1).unwrap();
            assert_eq!(block.read(5), Some(-1));
            assert!(block.take_transfer().is_none());
            assert!(block.io_failed());
            block.load(&saved);
            assert!(!block.io_failed());
        }
    }
    #[test]
    fn replaces_existing_images_and_preserves_them_on_failure() {
        let dir = std::env::temp_dir().join(format!("t27-storage-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("disk");
        atomic_write(&path, b"old").unwrap();
        atomic_write(&path, b"new contents").unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"new contents");
        assert!(atomic_write(&dir, b"cannot replace a directory").is_err());
        assert_eq!(fs::read(&path).unwrap(), b"new contents");
        fs::remove_file(path).unwrap();
        fs::remove_dir(dir).unwrap();
    }

    #[test]
    fn block_flush_persists_before_shutdown_and_reports_failure() {
        use crate::devices::{Block, Device};
        use t27_core::isa::format::SECTOR_TRYTES;
        let path = std::env::temp_dir().join(format!("t27-flush-{}.timg", std::process::id()));
        let mut block = Block::new(vec![7; SECTOR_TRYTES as usize], SECTOR_TRYTES);
        block.set_backing(0, &path);
        block.write(4, 2).unwrap();
        assert_eq!(block.read(5), Some(0));
        assert_eq!(fs::read(&path).unwrap(), [7, 0].repeat(SECTOR_TRYTES as usize));
        block.set_backing(0, path.join("missing-parent"));
        block.write(4, 2).unwrap();
        assert_eq!(block.read(5), Some(-1));
        assert_eq!(fs::read(&path).unwrap().len(), SECTOR_TRYTES as usize * 2);
        fs::remove_file(path).unwrap();
    }
}
