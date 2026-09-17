//! Host persistence for a block image: write and flush a sibling, then replace.
use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

static NEXT: AtomicU64 = AtomicU64::new(0);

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
