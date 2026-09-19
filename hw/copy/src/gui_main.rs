//! A double-clickable host application with no console window.
#![cfg_attr(windows, windows_subsystem = "windows")]
mod gui;
fn main() -> std::process::ExitCode {
    match gui::open() {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(error) => {
            #[cfg(windows)]
            {
                #[link(name = "user32")]
                unsafe extern "system" {
                    fn MessageBoxW(
                        window: *mut std::ffi::c_void,
                        text: *const u16,
                        caption: *const u16,
                        flags: u32,
                    ) -> i32;
                }
                let text: Vec<u16> = error.encode_utf16().chain([0]).collect();
                let caption: Vec<u16> = "T27 File Transfer".encode_utf16().chain([0]).collect();
                unsafe {
                    MessageBoxW(std::ptr::null_mut(), text.as_ptr(), caption.as_ptr(), 0x10);
                }
            }
            #[cfg(not(windows))]
            eprintln!("{error}");
            std::process::ExitCode::FAILURE
        }
    }
}
