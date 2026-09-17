//! The modem: independently selected connections to somewhere else.
//!
//! Dial an address and a port; bytes go out and bytes come in until one end
//! hangs up. The device knows nothing above that — not a name, not a URL, not
//! a packet boundary, and certainly not a certificate. Resolving a name is a
//! query the guest sends to a resolver it dialled, and a device that answered
//! one would be the host having an internet while the machine watched.
//!
//! Bytes cross as words, one word each, holding 0 to 255 — the same shape a
//! file of binary has on the disk.

use crate::devices::{Device, Transfer};
use t27_core::isa::dev;

/// Tags the outbound transfer, so `deliver` knows what it is finishing.
const CHANNELS: i64 = 81; // spec/devices.toml, modem CHANNELS

/// How often the line is asked whether anything has arrived. A system call per
/// instruction would cost more than the emulator; once per simulated
/// millisecond is ten thousand instructions apart and far quicker than any
/// sender across a network.
const POLL_EVERY_NS: i128 = 1_000_000;

/// Whatever the modem is plugged into.
///
/// A trait because the machine must not care whether the far end is a socket,
/// a recording, or nothing at all — and because the emulator builds for wasm,
/// where there is nothing to dial.
pub trait Line {
    /// Begin dialling. `true` if the attempt was accepted; that a connection
    /// was made is `state` saying so, later.
    fn dial(&mut self, address: i64, port: i64) -> bool;

    /// `+1` connected, `0` dialling or never dialled, `-1` gone.
    fn state(&mut self) -> i64;

    /// Queue bytes for the far end.
    fn send(&mut self, bytes: &[u8]);

    /// Take up to `limit` bytes of what has arrived.
    fn receive(&mut self, limit: usize) -> Vec<u8>;

    /// How many bytes have arrived and not been taken.
    fn waiting(&mut self) -> usize;

    /// Hang up. Anything already received stays readable: a server that
    /// answers and closes has still answered.
    fn hang_up(&mut self);

    /// Give the far end a turn — write what is queued, read what is there.
    fn pump(&mut self) {}
}

pub struct Modem {
    lines: std::collections::BTreeMap<i64, Box<dyn Line>>,
    factory: Option<fn() -> Box<dyn Line>>,
    channel: i64,
    address: i64,
    port: i64,
    buffer: i64,
    length: i64,
    status: i64,
    irq_enable: bool,
    transfer: Option<Transfer>,
    sending: bool,
    last_poll_ns: i128,
}

impl Modem {
    pub fn new() -> Self {
        Self {
            lines: std::collections::BTreeMap::new(),
            factory: None,
            channel: 0,
            address: 0,
            port: 0,
            buffer: 0,
            length: 0,
            status: 0,
            irq_enable: false,
            transfer: None,
            sending: false,
            last_poll_ns: 0,
        }
    }

    pub fn attach(&mut self, factory: fn() -> Box<dyn Line>) {
        self.lines.clear();
        self.factory = Some(factory);
    }

    pub fn attached(&self) -> bool {
        self.factory.is_some()
    }

    /// Called on a timer, and by a front end about to wait, so a machine
    /// idling at a prompt still hears the line.
    pub fn pump(&mut self) {
        for line in self.lines.values_mut() {
            line.pump();
        }
    }

    fn state(&mut self) -> i64 {
        match self.lines.get_mut(&self.channel) {
            Some(line) => line.state(),
            None => 0,
        }
    }

    fn waiting(&mut self) -> i64 {
        match self.lines.get_mut(&self.channel) {
            Some(line) => line.waiting() as i64,
            None => 0,
        }
    }
}

impl Default for Modem {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    struct EchoLine(VecDeque<u8>);
    impl Line for EchoLine {
        fn dial(&mut self, address: i64, _: i64) -> bool {
            self.0.push_back(address as u8);
            true
        }
        fn state(&mut self) -> i64 { 1 }
        fn send(&mut self, bytes: &[u8]) { self.0.extend(bytes); }
        fn receive(&mut self, limit: usize) -> Vec<u8> {
            self.0.drain(..limit.min(self.0.len())).collect()
        }
        fn waiting(&mut self) -> usize { self.0.len() }
        fn hang_up(&mut self) { self.0.clear(); }
    }

    #[test]
    fn channels_isolate_receive_transfer_delivery_and_close() {
        let mut modem = Modem::new();
        modem.attach(|| Box::new(EchoLine(VecDeque::new())));
        for channel in [0, 1] {
            modem.write(10, channel);
            modem.write(0, channel + 41);
            modem.write(1, 80);
            modem.write(2, 1);
            assert_eq!(modem.read(3), Some(1));
        }
        for channel in [1, 0] {
            modem.write(10, channel);
            modem.write(6, 1);
            modem.write(2, 3);
            let received = modem.take_transfer().unwrap().into_ram.unwrap();
            assert_eq!(received, vec![(channel + 41) as i16, 0, 0]);
        }
        modem.write(6, 1);
        modem.write(2, 2);
        let sending = modem.take_transfer().unwrap();
        modem.write(10, 1);
        modem.deliver(sending.sector, &[99, 0, 0]);
        assert_eq!(modem.read(7), Some(0));
        modem.write(2, -1);
        assert_eq!(modem.read(4), Some(0));
        modem.write(10, 0);
        assert_eq!(modem.read(4), Some(1));
        assert_eq!(modem.read(7), Some(1));
        modem.write(10, CHANNELS);
        assert_eq!(modem.read(3), Some(-1));
        assert_eq!(modem.read(10), Some(0));
        assert_eq!(modem.lines.len(), 1);
    }
}

impl Device for Modem {
    fn slot(&self) -> i64 {
        dev::MODEM_SLOT
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.address),
            1 => Some(self.port),
            3 => Some(self.status),
            4 => Some(self.state()),
            5 => Some(self.buffer),
            6 => Some(self.length),
            7 => Some(self.waiting()),
            8 => Some(self.irq_enable as i64),
            10 => Some(self.channel),
            11 => Some(CHANNELS),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            0 => self.address = value,
            1 => self.port = value,
            2 => match value {
                1 => {
                    // Dial. An address of zero or a port outside the range is
                    // refused here rather than by the host: a guest that
                    // forgot to resolve a name should hear about it now.
                    let sane = self.address != 0 && (1..=65_535).contains(&self.port);
                    let (address, port) = (self.address, self.port);
                    if sane {
                        if let Some(factory) = self.factory {
                            self.lines.entry(self.channel).or_insert_with(factory);
                        }
                    }
                    self.status = match (sane, self.lines.get_mut(&self.channel)) {
                        (true, Some(line)) => line.dial(address, port) as i64 * 2 - 1,
                        _ => -1,
                    };
                }
                -1 => {
                    if let Some(line) = self.lines.get_mut(&self.channel) {
                        line.hang_up();
                    }
                    self.lines.remove(&self.channel);
                    self.status = 1;
                }
                2 => {
                    // Send. The bytes do not exist yet: the machine has to
                    // read RAM for us, and `deliver` finishes it.
                    if self.length <= 0 || !self.lines.contains_key(&self.channel) || self.state() != 1 {
                        self.status = -1;
                    } else {
                        self.transfer = Some(Transfer {
                            address: self.buffer,
                            sector: self.channel,
                            trytes: self.length * 3,
                            into_ram: None,
                        });
                        self.sending = true;
                        self.status = 1;
                    }
                }
                3 => {
                    // Receive. LENGTH is readable at once, because a guest
                    // that has to wait for the transfer to learn how much
                    // arrived cannot size what it is about to look at.
                    let limit = self.length.max(0) as usize;
                    let bytes = match self.lines.get_mut(&self.channel) {
                        Some(line) => line.receive(limit),
                        None => Vec::new(),
                    };
                    self.length = bytes.len() as i64;
                    if bytes.is_empty() {
                        self.status = -1;
                    } else {
                        // A byte is a word, and every byte fits in one tryte,
                        // so the two above it are zero.
                        let mut trytes = vec![0i16; bytes.len() * 3];
                        for (i, byte) in bytes.iter().enumerate() {
                            trytes[i * 3] = *byte as i16;
                        }
                        self.transfer = Some(Transfer {
                            address: self.buffer,
                            sector: self.channel,
                            trytes: bytes.len() as i64 * 3,
                            into_ram: Some(trytes),
                        });
                        self.status = 1;
                    }
                }
                _ => {}
            },
            10 => {
                if (0..CHANNELS).contains(&value) {
                    self.channel = value;
                } else {
                    self.status = -1;
                }
            }
            5 => self.buffer = value,
            6 => self.length = value,
            8 => self.irq_enable = value == 1,
            9 => {
                // Acknowledged. Nothing is lowered: the line stands for "there
                // is something to do", and there still is until it is done.
            }
            _ => return None,
        }
        Some(())
    }

    fn take_transfer(&mut self) -> Option<Transfer> {
        self.transfer.take()
    }

    fn deliver(&mut self, channel: i64, data: &[i16]) {
        if !self.sending {
            return;
        }
        self.sending = false;
        let mut bytes = Vec::with_capacity(data.len() / 3);
        for word in data.chunks_exact(3) {
            let value = word[0] as i64
                + word[1] as i64 * 19_683
                + word[2] as i64 * 19_683 * 19_683;
            bytes.push(value.rem_euclid(256) as u8);
        }
        if let Some(line) = self.lines.get_mut(&channel) {
            line.send(&bytes);
        }
    }

    fn asserting(&self) -> bool {
        self.irq_enable
    }

    fn keeps_time(&self) -> bool {
        true
    }

    fn next_tick_ns(&self) -> Option<i128> {
        Some(self.last_poll_ns + POLL_EVERY_NS)
    }

    fn tick(&mut self, now_ns: i128) -> bool {
        if now_ns - self.last_poll_ns < POLL_EVERY_NS {
            return false;
        }
        self.last_poll_ns = now_ns;
        let before: usize = self.lines.values_mut().map(|line| line.waiting()).sum();
        self.pump();
        let after: usize = self.lines.values_mut().map(|line| line.waiting()).sum();
        after != before
    }
}

// ─── a real connection ─────────────────────────────────────────────────────
//
// Not built for wasm, which has no sockets. A machine there has the hardware
// and nothing plugged into it, which is a state the guest already has to
// handle: an unplugged modem refuses to dial.

/// A TCP connection, dialled on a thread so that a host which never answers
/// costs the machine nothing but time it was going to spend waiting anyway.
#[cfg(not(target_arch = "wasm32"))]
pub struct TcpLine {
    stream: Option<std::net::TcpStream>,
    dialling: Option<std::sync::mpsc::Receiver<std::io::Result<std::net::TcpStream>>>,
    inbox: std::collections::VecDeque<u8>,
    outbox: Vec<u8>,
    gone: bool,
}

#[cfg(not(target_arch = "wasm32"))]
impl TcpLine {
    pub fn new() -> Self {
        Self {
            stream: None,
            dialling: None,
            inbox: std::collections::VecDeque::new(),
            outbox: Vec::new(),
            gone: false,
        }
    }

    /// How long to wait for a host that is not answering.
    const DIAL_SECONDS: u64 = 10;

    fn settle(&mut self) {
        let Some(waiting) = self.dialling.as_ref() else {
            return;
        };
        match waiting.try_recv() {
            Ok(Ok(stream)) => {
                let _ = stream.set_nonblocking(true);
                self.stream = Some(stream);
                self.dialling = None;
            }
            Ok(Err(_)) => {
                self.gone = true;
                self.dialling = None;
            }
            Err(std::sync::mpsc::TryRecvError::Empty) => {}
            Err(std::sync::mpsc::TryRecvError::Disconnected) => {
                self.gone = true;
                self.dialling = None;
            }
        }
    }
}

#[cfg(not(target_arch = "wasm32"))]
impl Default for TcpLine {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(not(target_arch = "wasm32"))]
impl Line for TcpLine {
    fn dial(&mut self, address: i64, port: i64) -> bool {
        self.hang_up();
        self.inbox.clear();
        self.gone = false;
        let octets = [
            (address >> 24) as u8,
            (address >> 16) as u8,
            (address >> 8) as u8,
            address as u8,
        ];
        let where_to =
            std::net::SocketAddr::from((std::net::Ipv4Addr::from(octets), port as u16));
        let (tell, hear) = std::sync::mpsc::channel();
        let timeout = std::time::Duration::from_secs(Self::DIAL_SECONDS);
        if std::thread::Builder::new()
            .name("t27-dial".into())
            .spawn(move || {
                let _ = tell.send(std::net::TcpStream::connect_timeout(&where_to, timeout));
            })
            .is_err()
        {
            return false;
        }
        self.dialling = Some(hear);
        true
    }

    fn state(&mut self) -> i64 {
        self.settle();
        if self.stream.is_some() {
            // Still connected, or gone but with something left to read: what
            // arrived before the far end hung up is still an answer.
            if self.gone && self.inbox.is_empty() { -1 } else { 1 }
        } else if self.dialling.is_some() {
            0
        } else if self.gone {
            -1
        } else {
            0
        }
    }

    fn send(&mut self, bytes: &[u8]) {
        self.outbox.extend_from_slice(bytes);
        self.pump();
    }

    fn receive(&mut self, limit: usize) -> Vec<u8> {
        self.pump();
        let take = limit.min(self.inbox.len());
        self.inbox.drain(..take).collect()
    }

    fn waiting(&mut self) -> usize {
        self.pump();
        self.inbox.len()
    }

    fn hang_up(&mut self) {
        if let Some(stream) = self.stream.take() {
            let _ = stream.shutdown(std::net::Shutdown::Both);
        }
        self.dialling = None;
        self.outbox.clear();
        self.gone = false;
    }

    fn pump(&mut self) {
        use std::io::{Read, Write};
        self.settle();
        let Some(stream) = self.stream.as_mut() else {
            return;
        };
        if !self.outbox.is_empty() {
            match stream.write(&self.outbox) {
                Ok(0) => self.gone = true,
                Ok(n) => {
                    self.outbox.drain(..n);
                }
                Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {}
                Err(_) => self.gone = true,
            }
        }
        let mut chunk = [0u8; 8192];
        loop {
            match stream.read(&mut chunk) {
                // Zero bytes on a readable socket is the far end closing, not
                // a quiet moment.
                Ok(0) => {
                    self.gone = true;
                    break;
                }
                Ok(n) => self.inbox.extend(&chunk[..n]),
                Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => break,
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(_) => {
                    self.gone = true;
                    break;
                }
            }
        }
    }
}
