//! Checked recursive transfers. The guest still performs every filesystem operation.
use crate::wire::{self, Machine};
use std::io::Write;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy)]
pub enum Format {
    Raw,
    Packed,
    Text,
    Words,
}

fn decode(raw: &[u8], format: Format) -> Result<Vec<i64>> {
    match format {
        Format::Raw => Ok(wire::host_bytes_to_words(raw)),
        Format::Packed => {
            let mut words = Vec::with_capacity(1 + raw.len().div_ceil(5));
            words.push(raw.len() as i64);
            for chunk in raw.chunks(5) {
                let mut bytes = [0; 8];
                bytes[..chunk.len()].copy_from_slice(chunk);
                words.push(i64::from_le_bytes(bytes));
            }
            Ok(words)
        }
        Format::Text => Ok(std::str::from_utf8(raw)
            .map_err(|_| "Not UTF-8 text")?
            .chars()
            .map(|c| c as i64)
            .collect()),
        Format::Words => {
            let words = wire::bytes_to_words(raw);
            if wire::words_to_bytes(&words) != raw {
                return Err("Not canonical native T27 words".into());
            }
            Ok(words)
        }
    }
}

fn encode(words: &[i64], format: Format) -> Result<Vec<u8>> {
    match format {
        Format::Words => Ok(wire::words_to_bytes(words)),
        Format::Packed => {
            let Some((&size, data)) = words.split_first() else {
                return Err("Missing packed length".into());
            };
            let len = usize::try_from(size).map_err(|_| "Invalid packed length")?;
            if data.len() != len.div_ceil(5) {
                return Err("Invalid packed length".into());
            }
            let mut bytes = Vec::with_capacity(len);
            for &word in data {
                let count = (len - bytes.len()).min(5);
                if word < 0 || word >> (count * 8) != 0 {
                    return Err("Invalid packed word or padding".into());
                }
                bytes.extend_from_slice(&word.to_le_bytes()[..count]);
            }
            Ok(bytes)
        }
        Format::Text => Ok(words
            .iter()
            .map(|&w| {
                u32::try_from(w)
                    .ok()
                    .and_then(char::from_u32)
                    .ok_or_else(|| {
                        "Not native character text; use native words for this file".to_string()
                    })
            })
            .collect::<Result<String>>()?
            .into_bytes()),
        Format::Raw => words
            .iter()
            .map(|&w| {
                u8::try_from(w).map_err(|_| {
                    "Not an octet file; select native text or native words".to_string()
                })
            })
            .collect(),
    }
}

type Result<T> = std::result::Result<T, String>;

fn progress(path: &str) {
    println!("Transferring {path}");
    let _ = std::io::stdout().flush();
}

fn local_name(name: &str) -> Result<()> {
    // Guest names are untrusted paths when brought to a Windows host.
    let stem = name.split('.').next().unwrap_or("").to_uppercase();
    if name.is_empty()
        || name == "."
        || name == ".."
        || name.ends_with(['.', ' '])
        || name
            .chars()
            .any(|c| c.is_control() || "\\/:*?\"<>|".contains(c))
        || ["CON", "PRN", "AUX", "NUL"].contains(&stem.as_str())
        || ((stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.len() == 4
            && stem.as_bytes()[3].is_ascii_digit())
    {
        return Err(format!(
            "Filename {name:?} cannot be represented safely on the host"
        ));
    }
    Ok(())
}

fn entries(link: &mut Machine, path: &str) -> Result<Vec<(String, bool)>> {
    let words = link.read(path, true).map_err(|e| e.to_string())?;
    let mut result = Vec::new();
    for line in wire::words_to_text(&words).lines() {
        let directory = line.ends_with('/');
        let name = if directory {
            &line[..line.len() - 1]
        } else {
            line
        };
        local_name(name)?;
        result.push((name.to_owned(), directory));
    }
    Ok(result)
}

pub fn list(link: &mut Machine, path: &str) -> Result<()> {
    for (name, directory) in entries(link, path)? {
        println!("{name}{}", if directory { "/" } else { "" });
    }
    Ok(())
}

fn collect(
    source: &Path,
    destination: &str,
    plan: &mut Vec<(PathBuf, String, bool)>,
) -> Result<()> {
    wire::validate_path(destination).map_err(|e| e.to_string())?;
    let meta = source.symlink_metadata().map_err(|e| e.to_string())?;
    if meta.file_type().is_symlink() || (!meta.is_file() && !meta.is_dir()) {
        return Err(format!(
            "Unsupported link or special file: {}",
            source.display()
        ));
    }
    // Windows junctions are reparse points, too; never follow them into another tree.
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if meta.file_attributes() & 0x400 != 0 {
            return Err(format!("Do not transfer junctions: {}", source.display()));
        }
    }
    plan.push((source.to_owned(), destination.to_owned(), meta.is_dir()));
    if meta.is_dir() {
        let mut children = std::fs::read_dir(source)
            .map_err(|e| e.to_string())?
            .collect::<std::io::Result<Vec<_>>>()
            .map_err(|e| e.to_string())?;
        children.sort_by_key(|e| e.file_name());
        for child in children {
            let name = child
                .file_name()
                .into_string()
                .map_err(|_| "Filename is not Unicode")?;
            collect(
                &child.path(),
                &format!("{}/{name}", destination.trim_end_matches('/')),
                plan,
            )?;
        }
    }
    Ok(())
}

pub fn upload(
    link: &mut Machine,
    source: &Path,
    destination: &str,
    format: Format,
    replace: bool,
) -> Result<()> {
    let mut plan = Vec::new();
    collect(source, destination, &mut plan)?;
    let existing = link.stat(destination).map_err(|e| e.to_string())?;
    if replace {
        if existing != 1 || plan[0].2 {
            return Err("Replacement requires one existing guest file and a local file".into());
        }
    } else if existing == 1 && !plan[0].2 {
        return Err(format!("Destination file already exists: {destination}"));
    } else if existing != 0 {
        return Err(format!(
            "Destination already exists: {destination}. Choose a new name."
        ));
    }
    let total = plan.len();
    for (index, (local, remote, directory)) in plan.into_iter().enumerate() {
        progress(&format!("{remote} ({}/{total})", index + 1));
        if directory {
            link.mkdir(&remote).map_err(|e| e.to_string())?;
        } else {
            let raw = std::fs::read(&local).map_err(|e| e.to_string())?;
            let words = decode(&raw, format).map_err(|e| format!("{}: {e}", local.display()))?;
            link.write(&remote, &words, replace)
                .map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

fn gather_remote(
    link: &mut Machine,
    source: &str,
    destination: &Path,
    directory: bool,
    plan: &mut Vec<(String, PathBuf, bool)>,
) -> Result<()> {
    wire::validate_path(source).map_err(|e| e.to_string())?;
    // Detect case-insensitive collisions before writing anything on Windows.
    let key = destination.to_string_lossy().to_lowercase();
    if plan
        .iter()
        .any(|(_, p, _)| p.to_string_lossy().to_lowercase() == key)
    {
        return Err(format!(
            "Host filename collision: {}",
            destination.display()
        ));
    }
    plan.push((source.into(), destination.into(), directory));
    if directory {
        for (name, is_dir) in entries(link, source)? {
            gather_remote(
                link,
                &format!("{}/{name}", source.trim_end_matches('/')),
                &destination.join(name),
                is_dir,
                plan,
            )?;
        }
    }
    Ok(())
}

pub fn download(
    link: &mut Machine,
    source: &str,
    destination: &Path,
    format: Format,
) -> Result<()> {
    if destination.symlink_metadata().is_ok() {
        return Err(format!(
            "Destination already exists: {}. Choose a new name.",
            destination.display()
        ));
    }
    let kind = link.stat(source).map_err(|e| e.to_string())?;
    if kind == 0 {
        return Err(format!("No such guest file or folder: {source}"));
    }
    let mut plan = Vec::new();
    gather_remote(link, source, destination, kind == 2, &mut plan)?;
    let total = plan.len();
    for (index, (remote, local, directory)) in plan.into_iter().enumerate() {
        progress(&format!("{remote} ({}/{total})", index + 1));
        if directory {
            std::fs::create_dir(&local).map_err(|e| e.to_string())?;
        } else {
            let words = link.read(&remote, false).map_err(|e| e.to_string())?;
            let raw = encode(&words, format)?;
            // Publish only complete files, and refuse even a concurrent destination creation.
            let staging =
                local.with_file_name(format!(".t27-pending-{}-{index}", std::process::id()));
            let mut out = std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&staging)
                .map_err(|e| e.to_string())?;
            let result = out.write_all(&raw).and_then(|_| out.sync_all());
            drop(out);
            let result = result.and_then(|_| std::fs::hard_link(&staging, &local));
            let _ = std::fs::remove_file(&staging);
            result.map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn formats_are_explicit_and_lossless() {
        let words = [-3812798742493, -1, 0, 256, 3812798742493];
        let raw = encode(&words, Format::Words).unwrap();
        assert_eq!(decode(&raw, Format::Words).unwrap(), words);
        assert!(decode(&raw[..raw.len() - 1], Format::Words).is_err());
        let text = "caf\u{e9} \u{3042}\n".as_bytes();
        assert_eq!(
            encode(&decode(text, Format::Text).unwrap(), Format::Text).unwrap(),
            text
        );
        assert!(encode(&words, Format::Raw).is_err());
        assert!(encode(&words, Format::Text).is_err());
    }
    #[test]
    fn packed_binary_matches_guest_layout() {
        let bytes = [255, 254, 253, 252, 251, 250];
        assert_eq!(decode(&bytes, Format::Packed).unwrap(), [6, 0xfbfcfdfeff, 250]);
        for len in 0..=bytes.len() {
            let words = decode(&bytes[..len], Format::Packed).unwrap();
            assert_eq!(encode(&words, Format::Packed).unwrap(), &bytes[..len]);
        }
        for bad in [&[][..], &[-1], &[1], &[1, 256], &[5, -1], &[5, 1 << 40]] {
            assert!(encode(bad, Format::Packed).is_err());
        }
    }

    #[test]
    fn unsafe_names_and_paths_are_rejected() {
        for name in ["..", "a/b", "a\\b", "CON.txt", "a:", "x.", "x\n"] {
            assert!(local_name(name).is_err(), "{name}");
        }
        assert!(local_name("hello world.txt").is_ok());
        assert!(wire::validate_path("/workspace/notes.txt").is_ok());
        let limit = t27_core::isa::move_file::NAME_WORDS as usize - 1;
        assert!(wire::validate_path(&format!("/{}", "x".repeat(limit))).is_ok());
        assert!(wire::validate_path(&format!("/{}", "x".repeat(limit + 1))).is_err());
        assert!(wire::validate_path(&format!("/{}", "é".repeat(limit))).is_ok());
        for path in [
            "relative",
            "/../escape",
            "/x\n",
        ] {
            assert!(wire::validate_path(path).is_err(), "{path}");
        }
    }
}
