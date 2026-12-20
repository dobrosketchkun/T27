//! This computer, as a machine on a T27 segment.
//!
//! It builds and reads the frames in `spec/network.toml` and speaks the
//! protocol in `spec/transfer.toml`, both through the generated tables, so
//! neither can drift away from what the guest does.
//!
//! It is not the host doing the machine's work. The program on the other end
//! reads its own directories, opens its own files and answers for itself; this
//! is the far end of a conversation, exactly as another T27 machine would be.
//! What it does own is the *retrying*, because `spec/transfer.toml` puts every
//! timeout on the asking side and this is the asking side.

use std::io;
use std::net::{SocketAddr, ToSocketAddrs, UdpSocket};
use std::time::{Duration, Instant};

use t27_core::isa::{self, frame, move_file};

/// How many values a tryte holds. Nine trits, not six — getting that wrong
/// produces frames that are right for small numbers and wrong for everything
/// above a few hundred, which looks exactly like a network dropping some
/// frames and not others.
const TRYTE_VALUES: i64 = {
    let mut total = 1i64;
    let mut left = isa::TRITS_PER_TRYTE;
    while left > 0 {
        total *= 3;
        left -= 1;
    }
    total
};
const TRYTE_MAX: i64 = (TRYTE_VALUES - 1) / 2;

pub const BROADCAST: (i64, i64) = (frame::BROADCAST, frame::BROADCAST);

#[derive(Debug)]
pub enum Trouble {
    /// What the far end said went wrong, in its own words.
    Said(String),
    /// It said nothing at all, often enough to give up.
    Silent,
    Host(io::Error),
}

impl std::fmt::Display for Trouble {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Trouble::Said(what) => write!(out, "{what}"),
            Trouble::Silent => write!(
                out,
                "no answer after {} tries — is `share` running on it?",
                move_file::ATTEMPTS
            ),
            Trouble::Host(error) => write!(out, "{error}"),
        }
    }
}

impl From<io::Error> for Trouble {
    fn from(error: io::Error) -> Self {
        Trouble::Host(error)
    }
}

// ─── words on a wire ───────────────────────────────────────────────────────

/// One word as its balanced trytes, least significant first — the same shape a
/// tryte has on the disk, so there is one encoding and not two.
fn word_bytes(value: i64, out: &mut Vec<u8>) {
    let mut left = value;
    for _ in 0..isa::TRYTES_PER_WORD {
        let mut rest = left.rem_euclid(TRYTE_VALUES);
        if rest > TRYTE_MAX {
            rest -= TRYTE_VALUES;
        }
        out.extend_from_slice(&(rest as i16).to_le_bytes());
        left = (left - rest) / TRYTE_VALUES;
    }
}

pub fn words_to_bytes(words: &[i64]) -> Vec<u8> {
    let mut out = Vec::with_capacity(words.len() * isa::TRYTES_PER_WORD as usize * 2);
    for &word in words {
        word_bytes(word, &mut out);
    }
    out
}

pub fn bytes_to_words(raw: &[u8]) -> Vec<i64> {
    let step = isa::TRYTES_PER_WORD as usize * 2;
    let mut out = Vec::with_capacity(raw.len() / step);
    for chunk in raw.chunks_exact(step) {
        let mut total = 0i64;
        let mut scale = 1i64;
        for pair in chunk.chunks_exact(2) {
            total += i16::from_le_bytes([pair[0], pair[1]]) as i64 * scale;
            scale *= TRYTE_VALUES;
        }
        out.push(total);
    }
    out
}

// ─── frames ────────────────────────────────────────────────────────────────

const HEADER: usize = frame::HEADER_WORDS as usize;

fn build(to: (i64, i64), me: (i64, i64), from_port: i64, to_port: i64, body: &[i64]) -> Vec<u8> {
    let mut words = vec![0i64; HEADER];
    words[frame::DESTINATION_LO] = to.0;
    words[frame::DESTINATION_HI] = to.1;
    words[frame::SOURCE_LO] = me.0;
    words[frame::SOURCE_HI] = me.1;
    words[frame::KIND] = frame::DATAGRAM;
    words[frame::FROM_PORT] = from_port;
    words[frame::TO_PORT] = to_port;
    words[frame::WORDS] = body.len() as i64;
    words[frame::CHECK] = t27_core::wrap_word(body.iter().sum());
    words.extend_from_slice(body);
    words_to_bytes(&words)
}

pub struct Datagram {
    pub source: (i64, i64),
    pub to_port: i64,
    pub payload: Vec<i64>,
}

/// A datagram, or `None` if it is not one worth making sense of.
///
/// Everything that would make the guest drop a frame drops one here too, so
/// the two ends agree about what a frame is rather than one of them being
/// lenient and hiding the other's mistakes.
pub fn parse(raw: &[u8]) -> Option<Datagram> {
    let words = bytes_to_words(raw);
    if words.len() < HEADER || words[frame::KIND] != frame::DATAGRAM {
        return None;
    }
    let length = words[frame::WORDS];
    if length < 0 || length as usize > words.len() - HEADER {
        return None;
    }
    let payload = words[HEADER..HEADER + length as usize].to_vec();
    if t27_core::wrap_word(payload.iter().sum()) != words[frame::CHECK] {
        return None;
    }
    Some(Datagram {
        source: (words[frame::SOURCE_LO], words[frame::SOURCE_HI]),
        to_port: words[frame::TO_PORT],
        payload,
    })
}

// ─── the asking side ───────────────────────────────────────────────────────

/// One conversation with a machine that is running `share`.
///
/// Every exchange is a question and an answer. A question that goes unanswered
/// for `spec/transfer.toml`'s wait is asked again, up to its number of
/// attempts — which is what carries a whole file over a wire that may lose
/// things, and why the far end needs no timers of its own.
pub struct Machine {
    socket: UdpSocket,
    where_to: SocketAddr,
    address: (i64, i64),
    me: (i64, i64),
    my_port: i64,
}

impl Machine {
    pub fn new(port: u16, peer: &str, address: Option<(i64, i64)>) -> Result<Self, Trouble> {
        let socket = UdpSocket::bind(("0.0.0.0", port))?;
        let where_to = resolve(peer)?;
        Ok(Self {
            socket,
            where_to,
            address: address.unwrap_or(BROADCAST),
            me: (port as i64, 0),
            my_port: frame::LOWEST_FREE_PORT,
        })
    }

    fn ask_once(&mut self, payload: &[i64]) -> Result<Option<Datagram>, Trouble> {
        let out = build(
            self.address,
            self.me,
            self.my_port,
            move_file::PORT,
            payload,
        );
        self.socket.send_to(&out, self.where_to)?;

        let wait = Duration::from_millis(move_file::WAIT_MS as u64);
        let deadline = Instant::now() + wait;
        let mut buffer = vec![0u8; isa::net::MTU_TRYTES as usize * 2];
        loop {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return Ok(None);
            }
            self.socket.set_read_timeout(Some(left))?;
            let read = match self.socket.recv_from(&mut buffer) {
                Ok((read, sender)) if sender == self.where_to => read,
                Ok(_) => continue,
                // A refusal from a machine that is not running comes back here
                // on Windows as a connection that was never a connection.
                // Broadcasting to nobody is an ordinary thing to do.
                Err(_) => return Ok(None),
            };
            if let Some(frame) = parse(&buffer[..read])
                && frame.to_port == self.my_port
                && (self.address == BROADCAST || frame.source == self.address)
            {
                return Ok(Some(frame));
            }
        }
    }

    /// One exchange, retried. Returns the answer's kind, its number and its body.
    pub fn ask(
        &mut self,
        kind: i64,
        number: i64,
        body: &[i64],
    ) -> Result<(i64, i64, Vec<i64>), Trouble> {
        let mut payload = vec![kind, number];
        payload.extend_from_slice(body);
        for _ in 0..move_file::ATTEMPTS {
            let Some(frame) = self.ask_once(&payload)? else {
                continue;
            };
            // The first answer also settles which machine this is, so later
            // questions go to it rather than to everyone.
            if self.address == BROADCAST {
                self.address = frame.source;
            }
            let got = &frame.payload;
            if got.len() < move_file::BODY_WORD {
                continue;
            }
            let reply = got[move_file::KIND_WORD];
            let reply_number = got[move_file::NUMBER_WORD];
            let rest = got[move_file::BODY_WORD..].to_vec();
            if reply == move_file::PROBLEM {
                return Err(Trouble::Said(words_to_text(&rest)));
            }
            let expected = match kind {
                move_file::HELLO => move_file::HERE,
                move_file::OPEN => move_file::OPENED,
                move_file::READ => move_file::BLOCK,
                move_file::WRITE => move_file::WROTE,
                move_file::CLOSE => move_file::CLOSED,
                move_file::STAT => move_file::INFO,
                move_file::MKDIR => move_file::MADE,
                move_file::ABORT => move_file::ABORTED,
                move_file::SIZE => move_file::SIZED,
                _ => return Err(Trouble::Said("unknown transfer request".into())),
            };
            if reply != expected
                || ((kind == move_file::READ || kind == move_file::WRITE) && number != reply_number)
            {
                continue;
            }
            return Ok((reply, reply_number, rest));
        }
        Err(Trouble::Silent)
    }

    /// Who is out there.
    pub fn hello(&mut self) -> Result<(i64, i64), Trouble> {
        self.ask(move_file::HELLO, 0, &[])?;
        Ok(self.address)
    }

    pub fn stat(&mut self, path: &str) -> Result<i64, Trouble> {
        validate_path(path)?;
        let (kind, value, _) = self.ask(move_file::STAT, 0, &text_to_words(path))?;
        if kind != move_file::INFO || !(0..=2).contains(&value) {
            return Err(Trouble::Said("invalid folder entry reply".into()));
        }
        Ok(value)
    }

    pub fn mkdir(&mut self, path: &str) -> Result<(), Trouble> {
        validate_path(path)?;
        let (kind, _, _) = self.ask(move_file::MKDIR, 0, &text_to_words(path))?;
        if kind != move_file::MADE {
            return Err(Trouble::Said("invalid create folder reply".into()));
        }
        Ok(())
    }

    /// A whole file, as words.
    pub fn read(&mut self, path: &str, listing: bool) -> Result<Vec<i64>, Trouble> {
        validate_path(path)?;
        let (opened, total, _) = self.ask(
            move_file::OPEN,
            if listing { 2 } else { 0 },
            &text_to_words(path),
        )?;
        if opened != move_file::OPENED || total < 0 {
            return Err(Trouble::Said("invalid file size reply".into()));
        }
        if !listing {
            progress(0, total as usize, false);
        }
        let mut out: Vec<i64> = Vec::new();
        let mut block = 0i64;
        while (out.len() as i64) < total {
            let (kind, got, body) = self.ask(move_file::READ, block, &[])?;
            if kind != move_file::BLOCK || got != block {
                return Err(Trouble::Said(
                    "it answered with a block nobody asked for".into(),
                ));
            }
            if body.is_empty() {
                return Err(Trouble::Said("incomplete file received".into()));
            }
            out.extend_from_slice(&body);
            block += 1;
            if !listing && (block % 64 == 0 || out.len() as i64 >= total) {
                progress(out.len().min(total as usize), total as usize, false);
            }
        }
        self.ask(move_file::CLOSE, 0, &[])?;
        out.truncate(total.max(0) as usize);
        if !listing {
            progress(out.len(), total as usize, true);
        }
        Ok(out)
    }

    /// A whole file, from words.
    pub fn write(&mut self, path: &str, words: &[i64], replace: bool) -> Result<(), Trouble> {
        validate_path(path)?;
        self.ask(move_file::OPEN, if replace { 3 } else { 1 }, &text_to_words(path))?;
        self.ask(move_file::SIZE, words.len() as i64, &[])?;
        progress(0, words.len(), false);
        let mut block = 0i64;
        for piece in words.chunks(move_file::BLOCK_WORDS as usize) {
            let (kind, got, _) = self.ask(move_file::WRITE, block, piece)?;
            if kind != move_file::WROTE || got != block {
                return Err(Trouble::Said("it acknowledged a block nobody sent".into()));
            }
            block += 1;
            let done = (block as usize * move_file::BLOCK_WORDS as usize).min(words.len());
            if block % 64 == 0 || done == words.len() {
                progress(done, words.len(), false);
            }
        }
        self.ask(move_file::CLOSE, words.len() as i64, &[])?;
        progress(words.len(), words.len(), true);
        Ok(())
    }
}

/// `host:port`, or a bare port meaning this computer.
fn resolve(peer: &str) -> Result<SocketAddr, Trouble> {
    if let Ok(port) = peer.parse::<u16>() {
        return Ok(SocketAddr::from(([127, 0, 0, 1], port)));
    }
    peer.to_socket_addrs()?.next().ok_or_else(|| {
        Trouble::Host(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!("{peer} is not a machine on a segment"),
        ))
    })
}

// ─── words and text ────────────────────────────────────────────────────────

/// Text as this machine holds it: one word a character, ending in zero.
pub fn text_to_words(text: &str) -> Vec<i64> {
    let mut out: Vec<i64> = text.chars().map(|c| c as i64).collect();
    out.push(0);
    out
}

pub fn words_to_text(words: &[i64]) -> String {
    words
        .iter()
        .take_while(|&&value| value != 0)
        .map(|&value| {
            u32::try_from(value)
                .ok()
                .and_then(char::from_u32)
                .unwrap_or('?')
        })
        .collect()
}

/// A host file, as this machine stores one: a word a byte.
pub fn host_bytes_to_words(raw: &[u8]) -> Vec<i64> {
    raw.iter().map(|&byte| byte as i64).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    const WORD_MAX: i64 = t27_core::WORD_MAX;

    #[test]
    fn a_tryte_is_nine_trits() {
        // The mistake this module exists to stop making twice. Six trits to a
        // tryte gives frames that are right for small numbers and wrong for
        // everything above a few hundred.
        assert_eq!(TRYTE_VALUES, 19683);
        assert_eq!(bytes_to_words(&words_to_bytes(&[500])), vec![500]);
        assert_eq!(bytes_to_words(&words_to_bytes(&[19683])), vec![19683]);
    }

    #[test]
    fn words_survive_the_wire() {
        let numbers = vec![0, 1, -1, 209, 500, 9841, -9841, 19683, WORD_MAX, -WORD_MAX];
        assert_eq!(bytes_to_words(&words_to_bytes(&numbers)), numbers);
    }

    #[test]
    fn a_frame_reads_back_as_it_was_built() {
        let payload = vec![1, 2, 3, 400, -5];
        let raw = build((11, 0), (22, 0), 100, move_file::PORT, &payload);
        let got = parse(&raw).expect("a frame");
        assert_eq!(got.source, (22, 0));
        assert_eq!(got.to_port, move_file::PORT);
        assert_eq!(got.payload, payload);
    }

    #[test]
    fn checksum_wraps_like_the_guest_for_large_binary_words() {
        for word in [0xffffffffff, -0xffffffffff] {
            let body = vec![word; move_file::BLOCK_WORDS as usize];
            let raw = build((11, 0), (22, 0), 100, move_file::PORT, &body);
            assert_eq!(parse(&raw).unwrap().payload, body);
        }
    }

    #[test]
    fn a_bent_frame_is_refused() {
        let raw = build((11, 0), (22, 0), 100, 7, &[1, 2, 3]);
        let mut words = bytes_to_words(&raw);
        words[HEADER] += 1; // a payload word, without fixing the checksum
        assert!(parse(&words_to_bytes(&words)).is_none());
        assert!(parse(&[]).is_none());
        assert!(parse(&[0; 6]).is_none());
    }

    #[test]
    fn text_is_a_word_a_character() {
        assert_eq!(text_to_words("hi"), vec![104, 105, 0]);
        assert_eq!(words_to_text(&[104, 105, 0, 33]), "hi");
    }

    #[test]
    fn a_host_file_is_a_word_a_byte() {
        let raw: Vec<u8> = (0..=255).collect();
        assert_eq!(
            host_bytes_to_words(&raw),
            raw.iter().map(|&b| b as i64).collect::<Vec<_>>()
        );
    }
}

/// Validate before sending, rather than silently truncating a guest filename.
pub fn validate_path(path: &str) -> Result<(), Trouble> {
    if !path.starts_with('/') || path.chars().count() >= move_file::PATH_WORDS as usize {
        return Err(Trouble::Said(
            "guest path must be absolute and at most 240 characters".into(),
        ));
    }
    for name in path.split('/').filter(|s| !s.is_empty()) {
        if name == "."
            || name == ".."
            || name.chars().count() >= move_file::NAME_WORDS as usize
            || name.chars().any(|c| c.is_control() || c == '\\')
        {
            return Err(Trouble::Said(format!(
                "unsupported guest filename {name:?}: use 1-{} characters, no control characters", move_file::NAME_WORDS - 1
            )));
        }
    }
    Ok(())
}


fn progress(done: usize, total: usize, complete: bool) {
    use std::io::Write;
    let percent = if complete {
        100
    } else if total == 0 {
        0
    } else {
        ((done as u128 * 100 / total as u128).min(99)) as usize
    };
    println!("  {percent}% — {done} / {total} words");
    let _ = std::io::stdout().flush();
}
