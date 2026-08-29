//! The network link.
//!
//! The device carries frames and does nothing else. Everything above a frame —
//! addressing, ordering, retransmission, the idea of a connection — is the
//! guest's, in guest code. A device that answered a name or completed a
//! handshake would be the host having a network while the machine watched.

use crate::devices::{Device, Transfer};
use t27_core::isa::dev;

/// Whatever the link is attached to.
///
/// A trait because the emulator must not care whether the other end is a
/// socket, a second machine in the same process, or nothing at all — and
/// because `t27-emu` builds for wasm, where there are no sockets to have.
pub trait Wire {
    /// Put a frame on the wire. It may not arrive; that is what a wire is.
    fn send(&mut self, frame: &[i16]);

    /// The next frame that has arrived, if one has.
    fn receive(&mut self) -> Option<Vec<i16>>;

    /// Frames lost on the way out, since the machine started.
    fn dropped(&self) -> i64 {
        0
    }
}

/// How many frames may wait before the oldest is lost. A guest that has stopped
/// receiving loses frames rather than growing the host's memory until it dies,
/// which is also what a real link does.
const INBOX_DEPTH: usize = 64;

/// How often the wire is asked whether anything has arrived. Every instruction
/// would mean a system call per instruction; once per simulated millisecond is
/// ten thousand instructions apart and still far quicker than any sender.
const POLL_EVERY_NS: i128 = 1_000_000;

/// Tags the outbound transfer, so `deliver` can tell what it is finishing.
const SENDING: i64 = 0;

/// A shared segment: every frame put on the wire reaches every other machine
/// attached to it, and a machine that does not want one drops it itself.
pub struct Net {
    wire: Option<Box<dyn Wire>>,
    inbox: std::collections::VecDeque<Vec<i16>>,
    mtu: i64,
    hardware: (i64, i64),
    buffer: i64,
    length: i64,
    status: i64,
    irq_enable: bool,
    dropped: i64,
    transfer: Option<Transfer>,
    /// Sending is not instant: the machine has to read the frame out of RAM
    /// first and hand it back through `deliver`.
    sending: bool,
    last_poll_ns: i128,
}

impl Net {
    pub fn new(mtu: i64, hardware: (i64, i64)) -> Self {
        Self {
            wire: None,
            inbox: std::collections::VecDeque::new(),
            mtu,
            hardware,
            buffer: 0,
            length: 0,
            status: 0,
            irq_enable: false,
            dropped: 0,
            transfer: None,
            sending: false,
            last_poll_ns: 0,
        }
    }

    /// The hardware, with nothing plugged into it. Reads report no link, so a
    /// guest can tell "unplugged" from "no network device at all".
    pub fn unattached(mtu: i64) -> Self {
        Self::new(mtu, (0, 0))
    }

    pub fn attach(&mut self, wire: Box<dyn Wire>, hardware: (i64, i64)) {
        self.wire = Some(wire);
        self.hardware = hardware;
    }

    pub fn attached(&self) -> bool {
        self.wire.is_some()
    }

    /// Take whatever has arrived. Called on a timer from `tick`, and by a front
    /// end that is about to wait, so a machine idling at a prompt still hears
    /// the wire.
    pub fn pump(&mut self) {
        let Some(wire) = self.wire.as_mut() else {
            return;
        };
        while let Some(frame) = wire.receive() {
            if frame.len() as i64 > self.mtu {
                self.dropped += 1;
                continue;
            }
            if self.inbox.len() >= INBOX_DEPTH {
                // The oldest goes: a guest that has stopped listening is not
                // helped by being handed a minute-old frame first.
                self.inbox.pop_front();
                self.dropped += 1;
            }
            self.inbox.push_back(frame);
        }
    }
}

impl Device for Net {
    fn slot(&self) -> i64 {
        dev::NET_SLOT
    }

    fn as_any_mut(&mut self) -> &mut dyn std::any::Any {
        self
    }

    fn read(&mut self, index: i64) -> Option<i64> {
        match index {
            0 => Some(self.mtu),
            1 => Some(self.buffer),
            2 => Some(self.length),
            4 => Some(self.status),
            5 => Some(self.inbox.len() as i64),
            6 => Some(self.attached() as i64),
            7 => Some(self.irq_enable as i64),
            // Two words, because one is not wide enough to be sure two
            // machines did not pick the same address by accident. Two whole
            // words rather than one number split across them: a word here is
            // balanced and signed, and a carry between halves of an address
            // would be arithmetic nobody needs.
            9 => Some(self.hardware.0),
            10 => Some(self.hardware.1),
            11 => Some(self.dropped + self.wire.as_ref().map_or(0, |w| w.dropped())),
            _ => None,
        }
    }

    fn write(&mut self, index: i64, value: i64) -> Option<()> {
        match index {
            1 => self.buffer = value,
            2 => self.length = value,
            3 => {
                if value > 0 {
                    // Receive. The length is readable at once, because a guest
                    // that has to wait for the transfer to learn how much
                    // arrived cannot size what it is about to look at.
                    match self.inbox.pop_front() {
                        Some(frame) => {
                            self.length = frame.len() as i64;
                            self.transfer = Some(Transfer {
                                address: self.buffer,
                                sector: SENDING,
                                trytes: frame.len() as i64,
                                into_ram: Some(frame),
                            });
                            self.status = 1;
                        }
                        None => {
                            self.length = 0;
                            self.status = -1;
                        }
                    }
                } else if value < 0 {
                    // Send. The frame does not exist yet: the machine has to
                    // read RAM for us, and `deliver` finishes it.
                    if self.length <= 0 || self.length > self.mtu || self.wire.is_none() {
                        self.status = -1;
                    } else {
                        self.transfer = Some(Transfer {
                            address: self.buffer,
                            sector: SENDING,
                            trytes: self.length,
                            into_ram: None,
                        });
                        self.sending = true;
                        self.status = 1;
                    }
                }
            }
            7 => self.irq_enable = value == 1,
            8 => {
                // Acknowledged. Nothing is lowered here: the interrupt stands
                // for "a frame is waiting", and one still is until it is taken.
            }
            _ => return None,
        }
        Some(())
    }

    fn asserting(&self) -> bool {
        self.irq_enable && !self.inbox.is_empty()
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
        let was = self.inbox.len();
        self.pump();
        self.inbox.len() != was
    }

    fn take_transfer(&mut self) -> Option<Transfer> {
        self.transfer.take()
    }

    fn deliver(&mut self, _tag: i64, data: &[i16]) {
        if !std::mem::take(&mut self.sending) {
            return;
        }
        match self.wire.as_mut() {
            Some(wire) => wire.send(data),
            None => self.status = -1,
        }
    }

    fn save(&self) -> Vec<i64> {
        // The wire is not saved: it is a socket somebody else owns, and a
        // machine restored an hour later is not still attached to it.
        vec![
            self.mtu,
            self.hardware.0,
            self.hardware.1,
            self.buffer,
            self.length,
            self.status,
            self.irq_enable as i64,
            self.dropped,
        ]
    }

    fn load(&mut self, state: &[i64]) {
        if state.len() < 8 {
            return;
        }
        self.mtu = state[0];
        self.hardware = (state[1], state[2]);
        self.buffer = state[3];
        self.length = state[4];
        self.status = state[5];
        self.irq_enable = state[6] == 1;
        self.dropped = state[7];
    }
}

// ─── a wire made of sockets ────────────────────────────────────────────────

/// A segment on the loopback interface: one datagram per frame, to every other
/// machine named as a peer.
///
/// The host carries frames between machines and does nothing else with them --
/// no addressing, no ordering, no acknowledgement. Those are the parts that
/// make a network a network, and they are the guest's.
///
/// Not built for wasm, which has no sockets. A machine there has the hardware
/// and no wire, which is a state the guest already has to handle.
#[cfg(not(target_arch = "wasm32"))]
pub struct UdpWire {
    socket: std::net::UdpSocket,
    peers: Vec<std::net::SocketAddr>,
    buffer: Vec<u8>,
    lost: i64,
}

#[cfg(not(target_arch = "wasm32"))]
impl UdpWire {
    /// `port` is where this machine listens; `peers` are the other machines on
    /// the same segment, each `host:port` or a bare port on this computer.
    ///
    /// Bound on every interface rather than the loopback, because a segment
    /// whose machines must all be on one computer is not a network, it is an
    /// arrangement of processes.
    pub fn bind(port: u16, peers: &[String], mtu: i64) -> std::io::Result<Self> {
        let socket = std::net::UdpSocket::bind(("0.0.0.0", port))?;
        socket.set_nonblocking(true)?;
        let mut named = Vec::new();
        for peer in peers {
            named.push(Self::resolve(peer)?);
        }
        Ok(Self {
            socket,
            peers: named,
            // A whole frame, with each tryte as two bytes -- the same shape a
            // tryte has on the disk, so there is one encoding and not two.
            buffer: vec![0; mtu as usize * 2],
            lost: 0,
        })
    }

    /// `host:port`, or a bare port meaning this computer.
    fn resolve(peer: &str) -> std::io::Result<std::net::SocketAddr> {
        use std::net::ToSocketAddrs;
        let named = match peer.parse::<u16>() {
            Ok(port) => return Ok(std::net::SocketAddr::from(([127, 0, 0, 1], port))),
            Err(_) => peer,
        };
        named.to_socket_addrs()?.next().ok_or_else(|| {
            std::io::Error::new(
                std::io::ErrorKind::InvalidInput,
                format!("{peer} is not a machine on a segment"),
            )
        })
    }
}

#[cfg(not(target_arch = "wasm32"))]
impl Wire for UdpWire {
    fn send(&mut self, frame: &[i16]) {
        let mut bytes = Vec::with_capacity(frame.len() * 2);
        for tryte in frame {
            bytes.extend_from_slice(&tryte.to_le_bytes());
        }
        for peer in &self.peers {
            // A wire that could not deliver has lost a frame. It is not an
            // error to report upward: losing frames is what wires do, and a
            // guest whose protocol cannot survive it does not have one.
            if self.socket.send_to(&bytes, peer).is_err() {
                self.lost += 1;
            }
        }
    }

    fn receive(&mut self) -> Option<Vec<i16>> {
        loop {
            // An error is not news. On Windows a datagram sent to a port
            // nobody is listening on comes back as an ICMP refusal and shows
            // up here, on the *next* read, as a connection that was never a
            // connection. Broadcasting to a machine that is not running is an
            // ordinary thing to do, so this cannot be a complaint.
            let Ok((read, _)) = self.socket.recv_from(&mut self.buffer) else {
                return None;
            };
            if read % 2 != 0 {
                // Half a tryte is not a short frame, it is a wrong one.
                self.lost += 1;
                continue;
            }
            return Some(
                self.buffer[..read]
                    .chunks_exact(2)
                    .map(|pair| i16::from_le_bytes([pair[0], pair[1]]))
                    .collect(),
            );
        }
    }

    fn dropped(&self) -> i64 {
        self.lost
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::devices::Device;

    /// A wire with both ends in one place, for testing what the device does
    /// with what arrives rather than whether sockets work.
    struct Loop {
        queue: std::collections::VecDeque<Vec<i16>>,
    }

    impl Wire for Loop {
        fn send(&mut self, frame: &[i16]) {
            self.queue.push_back(frame.to_vec());
        }
        fn receive(&mut self) -> Option<Vec<i16>> {
            self.queue.pop_front()
        }
    }

    #[test]
    fn a_frame_sent_on_a_looped_wire_comes_back() {
        let mut link = Net::new(2187, (5, 0));
        link.attach(Box::new(Loop { queue: Default::default() }), (5, 0));
        assert_eq!(link.read(6), Some(1), "a wire is attached");
        assert_eq!(link.read(9), Some(5), "and the machine knows its own address");

        // Sending is two steps: the device asks for the frame, the machine
        // reads RAM and hands it back.
        link.write(2, 3).unwrap();
        link.write(3, -1).unwrap();
        let out = link.take_transfer().expect("a send asks for a transfer");
        assert_eq!(out.trytes, 3);
        assert!(out.into_ram.is_none());
        link.deliver(out.sector, &[7, 8, 9]);

        link.pump();
        assert_eq!(link.read(5), Some(1), "one frame waiting");

        link.write(1, 400).unwrap();
        link.write(3, 1).unwrap();
        assert_eq!(link.read(2), Some(3), "its length is readable at once");
        let back = link.take_transfer().expect("a receive asks for a transfer");
        assert_eq!(back.address, 400);
        assert_eq!(back.into_ram.as_deref(), Some(&[7i16, 8, 9][..]));
        assert_eq!(link.read(5), Some(0), "and it has been taken");
    }

    #[test]
    fn a_guest_that_stops_listening_loses_frames_rather_than_memory() {
        let mut link = Net::new(2187, (1, 0));
        let mut queue = std::collections::VecDeque::new();
        for i in 0..(INBOX_DEPTH + 10) {
            queue.push_back(vec![i as i16]);
        }
        link.attach(Box::new(Loop { queue }), (1, 0));
        link.pump();
        assert_eq!(link.read(5), Some(INBOX_DEPTH as i64));
        assert_eq!(link.read(11), Some(10), "and it says how many it lost");
    }

    #[test]
    fn an_oversized_frame_is_dropped_rather_than_written_past_a_buffer() {
        let mut link = Net::new(4, (1, 0));
        let mut queue = std::collections::VecDeque::new();
        queue.push_back(vec![1, 2, 3, 4, 5]);
        queue.push_back(vec![1, 2]);
        link.attach(Box::new(Loop { queue }), (1, 0));
        link.pump();
        assert_eq!(link.read(5), Some(1), "only the one that fits");
        assert_eq!(link.read(11), Some(1));
    }

    #[test]
    #[cfg(not(target_arch = "wasm32"))]
    fn two_wires_on_the_loopback_reach_each_other() {
        // Ports nothing else in the suite uses. If this is flaky it is telling
        // you something true about the host, not about the device.
        let mut here = UdpWire::bind(9331, &["9332".into()], 2187).expect("bind 9331");
        let mut there = UdpWire::bind(9332, &["9331".into()], 2187).expect("bind 9332");
        here.send(&[1, 2, 3]);
        for _ in 0..100 {
            if let Some(frame) = there.receive() {
                assert_eq!(frame, vec![1, 2, 3]);
                return;
            }
            std::thread::sleep(std::time::Duration::from_millis(10));
        }
        panic!("nothing arrived on the loopback within a second");
    }
}
