//! The console, in both the shapes it has to take.
//!
//! **Batch.** stdin is drained once at startup. Every run produces the same
//! trace, which is what the conformance suite depends on.
//!
//! **Interactive.** A thread reads the terminal and keystrokes reach the guest
//! as they are typed, with the host's line editing turned off so the guest can
//! do its own — which is the point of having a line discipline at all.
//!
//! Which one is chosen by whether stdin is a terminal, so a person gets the
//! interactive one and a script gets the reproducible one without either
//! having to ask.

use std::io::{IsTerminal, Read, Write, stdout};

use t27_emu::Console;

/// Turns off the terminal's own line editing for as long as it exists, so the
/// guest sees each keystroke instead of a finished line.
pub struct RawMode {
    #[cfg(windows)]
    previous: Option<u32>,
}

#[cfg(windows)]
mod windows_console {
    type Handle = *mut core::ffi::c_void;

    pub const STD_INPUT_HANDLE: u32 = -10i32 as u32;
    pub const ENABLE_PROCESSED_INPUT: u32 = 0x0001;
    pub const ENABLE_LINE_INPUT: u32 = 0x0002;
    pub const ENABLE_ECHO_INPUT: u32 = 0x0004;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        pub fn GetStdHandle(which: u32) -> Handle;
        pub fn GetConsoleMode(handle: Handle, mode: *mut u32) -> i32;
        pub fn SetConsoleMode(handle: Handle, mode: u32) -> i32;
    }

    pub fn mode() -> Option<u32> {
        unsafe {
            let handle = GetStdHandle(STD_INPUT_HANDLE);
            let mut mode = 0u32;
            (GetConsoleMode(handle, &mut mode) != 0).then_some(mode)
        }
    }

    pub fn set(mode: u32) {
        unsafe {
            SetConsoleMode(GetStdHandle(STD_INPUT_HANDLE), mode);
        }
    }
}

impl RawMode {
    pub fn enter() -> Self {
        #[cfg(windows)]
        {
            use windows_console::*;
            let previous = mode();
            if let Some(mode) = previous {
                // Ctrl+C keeps working: only line assembly and echo go, which
                // is exactly what the guest is about to take over.
                set(mode & !(ENABLE_LINE_INPUT | ENABLE_ECHO_INPUT | ENABLE_PROCESSED_INPUT));
            }
            Self { previous }
        }
        #[cfg(not(windows))]
        {
            // Elsewhere the terminal keeps its own line editing. The guest's
            // discipline still runs; it just sees whole lines at once.
            Self {}
        }
    }
}

impl Drop for RawMode {
    fn drop(&mut self) {
        #[cfg(windows)]
        if let Some(mode) = self.previous {
            windows_console::set(mode);
        }
    }
}

/// Characters the guest has not read yet.
///
/// Shared with the reading thread, so `ready` can answer without needing to
/// mutate anything — the guest polls it far more often than it reads.
type Queue = std::sync::Arc<std::sync::Mutex<std::collections::VecDeque<i64>>>;

/// Set once the source of characters is exhausted -- the pipe was fully drained,
/// or the terminal reported end of file. Separate from the queue being empty,
/// which only means nothing has arrived *yet*.
type Ended = std::sync::Arc<std::sync::atomic::AtomicBool>;

/// Read the terminal forever, decoding UTF-8 as it goes.
///
/// Bytes are gathered until a sequence finishes, so a multi-byte character
/// never reaches the guest as fragments.
fn read_into(queue: Queue, ended: Ended) {
    let mut partial: Vec<u8> = Vec::new();
    let finish = |ended: &Ended| ended.store(true, std::sync::atomic::Ordering::Release);
    for byte in std::io::stdin().bytes() {
        let Ok(byte) = byte else {
            finish(&ended);
            return;
        };
        partial.push(byte);
        if let Ok(text) = std::str::from_utf8(&partial) {
            let mut held = match queue.lock() {
                Ok(held) => held,
                Err(_) => {
                    finish(&ended);
                    return;
                }
            };
            held.extend(text.chars().map(|c| c as i64));
            drop(held);
            partial.clear();
        } else if partial.len() >= 4 {
            partial.clear(); // not valid UTF-8; drop it rather than stall
        }
    }
    finish(&ended);
}

pub struct Terminal {
    queue: Queue,
    ended: Ended,
    /// Kept alive for as long as the terminal is, and restored on the way out.
    _raw: Option<RawMode>,
}

impl Terminal {
    /// No input at all, for when the debugger has the terminal. One stdin
    /// cannot serve two readers.
    pub fn silent() -> Self {
        // Nothing is coming, and saying so beats leaving a guest blocked on a
        // console the debugger has taken away from it.
        Self {
            queue: Default::default(),
            ended: std::sync::Arc::new(true.into()),
            _raw: None,
        }
    }

    pub fn new() -> Self {
        let queue: Queue = Default::default();
        let ended: Ended = Default::default();
        if std::io::stdin().is_terminal() {
            let thread_queue = queue.clone();
            let thread_ended = ended.clone();
            // A thread, because reading a terminal blocks and the machine
            // must not.
            std::thread::spawn(move || read_into(thread_queue, thread_ended));
            Self {
                queue,
                ended,
                _raw: Some(RawMode::enter()),
            }
        } else {
            // Piped or redirected: take it all now, so the run is reproducible
            // and the conformance suite keeps meaning something. There is by
            // definition no more after it, so the end is known immediately.
            let mut text = String::new();
            let _ = std::io::stdin().read_to_string(&mut text);
            queue.lock().unwrap().extend(text.chars().map(|c| c as i64));
            ended.store(true, std::sync::atomic::Ordering::Release);
            Self {
                queue,
                ended,
                _raw: None,
            }
        }
    }
}

impl Console for Terminal {
    fn transmit(&mut self, scalar: i64) {
        match u32::try_from(scalar).ok().and_then(char::from_u32) {
            Some(c) => {
                print!("{c}");
                // Unbuffered: a guest that faults mid-line should still have
                // shown what it managed to print, and a prompt with no newline
                // after it has to appear before anyone can type at it.
                let _ = stdout().flush();
            }
            None => eprintln!("t27: guest sent {scalar}, which is not a Unicode scalar"),
        }
    }

    fn receive(&mut self) -> Option<i64> {
        self.queue.lock().ok()?.pop_front()
    }

    fn ready(&self) -> i64 {
        match self.queue.lock() {
            Ok(queue) if !queue.is_empty() => 1,
            _ if self.ended.load(std::sync::atomic::Ordering::Acquire) => -1,
            _ => 0,
        }
    }
}
