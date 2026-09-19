#[cfg(windows)]
pub fn open() -> Result<(), String> {
    use std::os::windows::process::CommandExt;
    let script = std::env::temp_dir().join(format!("t27-transfer-{}.ps1", std::process::id()));
    std::fs::write(&script, include_bytes!("../gui.ps1")).map_err(|e| e.to_string())?;
    let result = std::process::Command::new("powershell.exe")
        .creation_flags(0x08000000)
        .args(["-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File"])
        .arg(&script)
        .arg("-CopyExe")
        .arg(
            std::env::current_exe()
                .map_err(|e| e.to_string())?
                .with_file_name("t27-copy.exe"),
        )
        .arg("-NameLimit")
        .arg((t27_core::isa::move_file::NAME_WORDS - 1).to_string())
        .status()
        .map_err(|e| e.to_string());
    let _ = std::fs::remove_file(script);
    if result?.success() {
        Ok(())
    } else {
        Err("File Transfer window could not start".into())
    }
}
#[cfg(not(windows))]
pub fn open() -> Result<(), String> {
    Err("The host GUI currently requires Windows. Use --recursive for command-line folder transfers.".into())
}
