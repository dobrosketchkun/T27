"""The host end of a T27 segment.

A machine on the wire that happens to be written in Python. It builds and reads
the frames in `spec/network.toml` and speaks the protocol in
`spec/transfer.toml`, both through the generated constants, so neither can
drift away from what the guest does.

This is not the host doing the machine's work. The program on the other end
reads its own directories, opens its own files and answers for itself; this is
the far end of a conversation, exactly as another T27 machine would be. What it
does own is the *retrying*, because `spec/transfer.toml` puts every timeout on
the asking side and this is the asking side.
"""

from __future__ import annotations

import socket
import time

from tas.generated import isa

TRYTE_VALUES = 3**isa.TRITS_PER_TRYTE
TRYTE_MAX = (TRYTE_VALUES - 1) // 2


class WireError(Exception):
    """Something the far end said, or did not say."""


# ─── words on a wire ───────────────────────────────────────────────────────


def word_trytes(value: int) -> list[int]:
    """One word as its balanced trytes, least significant first.

    A tryte is nine trits, not six. Getting that wrong produces frames that
    look right for small numbers and are wrong for everything above a few
    hundred -- which is a whole afternoon, so it is written down here once and
    taken from the spec rather than typed again.
    """
    out = []
    for _ in range(isa.TRYTES_PER_WORD):
        rest = value % TRYTE_VALUES
        if rest > TRYTE_MAX:
            rest -= TRYTE_VALUES
        out.append(rest)
        value = (value - rest) // TRYTE_VALUES
    return out


def words_to_bytes(words: list[int]) -> bytes:
    out = bytearray()
    for value in words:
        for tryte in word_trytes(value):
            out += tryte.to_bytes(2, "little", signed=True)
    return bytes(out)


def bytes_to_words(raw: bytes) -> list[int]:
    step = isa.TRYTES_PER_WORD * 2
    words = []
    for at in range(0, len(raw) - len(raw) % step, step):
        total = 0
        for j in range(isa.TRYTES_PER_WORD):
            tryte = int.from_bytes(raw[at + j * 2 : at + j * 2 + 2], "little", signed=True)
            total += tryte * (TRYTE_VALUES**j)
        words.append(total)
    return words


# ─── frames ────────────────────────────────────────────────────────────────

_FRAME = isa.FRAME_HEADER_WORDS


def build_frame(to, sender, from_port: int, to_port: int, payload: list[int]) -> bytes:
    """A datagram, laid out as spec/network.toml says."""
    header = [0] * _FRAME
    header[isa.FRAME_OFF_DESTINATION_LO // isa.TRYTES_PER_WORD] = to[0]
    header[isa.FRAME_OFF_DESTINATION_HI // isa.TRYTES_PER_WORD] = to[1]
    header[isa.FRAME_OFF_SOURCE_LO // isa.TRYTES_PER_WORD] = sender[0]
    header[isa.FRAME_OFF_SOURCE_HI // isa.TRYTES_PER_WORD] = sender[1]
    header[isa.FRAME_OFF_KIND // isa.TRYTES_PER_WORD] = isa.FRAME_DATAGRAM
    header[isa.FRAME_OFF_FROM_PORT // isa.TRYTES_PER_WORD] = from_port
    header[isa.FRAME_OFF_TO_PORT // isa.TRYTES_PER_WORD] = to_port
    header[isa.FRAME_OFF_WORDS // isa.TRYTES_PER_WORD] = len(payload)
    header[isa.FRAME_OFF_CHECK // isa.TRYTES_PER_WORD] = sum(payload)
    return words_to_bytes(header + payload)


def read_frame(raw: bytes):
    """A datagram, or None if it is not one for us to make sense of.

    Everything that would make the guest drop a frame drops one here too, so
    the two ends agree about what a frame is rather than one of them being
    lenient and hiding the other's mistakes.
    """
    words = bytes_to_words(raw)
    if len(words) < _FRAME:
        return None
    if words[isa.FRAME_OFF_KIND // isa.TRYTES_PER_WORD] != isa.FRAME_DATAGRAM:
        return None
    length = words[isa.FRAME_OFF_WORDS // isa.TRYTES_PER_WORD]
    if not 0 <= length <= len(words) - _FRAME:
        return None
    payload = words[_FRAME : _FRAME + length]
    if sum(payload) != words[isa.FRAME_OFF_CHECK // isa.TRYTES_PER_WORD]:
        return None
    return {
        "source": (
            words[isa.FRAME_OFF_SOURCE_LO // isa.TRYTES_PER_WORD],
            words[isa.FRAME_OFF_SOURCE_HI // isa.TRYTES_PER_WORD],
        ),
        "from_port": words[isa.FRAME_OFF_FROM_PORT // isa.TRYTES_PER_WORD],
        "to_port": words[isa.FRAME_OFF_TO_PORT // isa.TRYTES_PER_WORD],
        "payload": payload,
    }


# ─── the asking side ───────────────────────────────────────────────────────

BROADCAST = (isa.NET_BROADCAST, isa.NET_BROADCAST)


class Machine:
    """One conversation with a machine that is running `share`.

    Every exchange is a question and an answer. A question that is not answered
    within `spec/transfer.toml`'s wait is asked again, up to its number of
    attempts -- which is what makes a lossy wire carry a whole file, and why
    the far end needs no timers of its own.
    """

    def __init__(self, port: int, peer: int, address=None, host: str = "127.0.0.1") -> None:
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("0.0.0.0", port))
        self.socket.settimeout(isa.MOVE_WAIT_MS / 1000)
        self.where = (host, peer)
        self.address = address or BROADCAST
        self.mine = (port, 0)
        self.my_port = isa.NET_PORT_LOWEST_FREE

    def close(self) -> None:
        self.socket.close()

    def _ask_once(self, payload: list[int]):
        self.socket.sendto(
            build_frame(self.address, self.mine, self.my_port, isa.MOVE_PORT, payload),
            self.where,
        )
        deadline = time.monotonic() + isa.MOVE_WAIT_MS / 1000
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.socket.settimeout(left)
            try:
                raw, _ = self.socket.recvfrom(65535)
            except socket.timeout:
                return None
            frame = read_frame(raw)
            # Anything not addressed to this conversation is somebody else's.
            if frame and frame["to_port"] == self.my_port:
                return frame

    def ask(self, kind: int, number: int = 0, body: list[int] | None = None):
        """One exchange, retried. Returns (kind, number, body)."""
        payload = [kind, number] + list(body or [])
        for _ in range(isa.MOVE_ATTEMPTS):
            frame = self._ask_once(payload)
            if frame is None:
                continue
            got = frame["payload"]
            # The first answer also settles which machine this is, so later
            # questions go to it rather than to everyone.
            if self.address == BROADCAST:
                self.address = frame["source"]
            reply_kind = got[isa.MSG_OFF_KIND // isa.TRYTES_PER_WORD]
            reply_number = got[isa.MSG_OFF_NUMBER // isa.TRYTES_PER_WORD]
            rest = got[isa.MSG_OFF_BODY // isa.TRYTES_PER_WORD :]
            if reply_kind == isa.MSG_PROBLEM:
                raise WireError(words_to_text(rest))
            return reply_kind, reply_number, rest
        raise WireError(
            f"no answer after {isa.MOVE_ATTEMPTS} tries -- is `share` running on it?"
        )

    def hello(self):
        """Who is out there. Returns the machine's address."""
        self.ask(isa.MSG_HELLO)
        return self.address

    def read(self, path: str, listing: bool = False) -> list[int]:
        """A whole file, as words."""
        _, total, _ = self.ask(isa.MSG_OPEN, 2 if listing else 0, text_to_words(path))
        out: list[int] = []
        block = 0
        while len(out) < total:
            kind, got, body = self.ask(isa.MSG_READ, block)
            if kind != isa.MSG_BLOCK or got != block:
                raise WireError("it answered with a block nobody asked for")
            if not body:
                break
            out += body
            block += 1
        self.ask(isa.MSG_CLOSE)
        return out[:total]

    def write(self, path: str, words: list[int]) -> int:
        """A whole file, from words. Returns how many were sent."""
        self.ask(isa.MSG_OPEN, 1, text_to_words(path))
        block = 0
        at = 0
        while at < len(words):
            piece = words[at : at + isa.MOVE_BLOCK_WORDS]
            kind, got, _ = self.ask(isa.MSG_WRITE, block, piece)
            if kind != isa.MSG_WROTE or got != block:
                raise WireError("it acknowledged a block nobody sent")
            at += len(piece)
            block += 1
        self.ask(isa.MSG_CLOSE)
        return len(words)


# ─── words and text ────────────────────────────────────────────────────────


def text_to_words(text: str) -> list[int]:
    """Text as this machine holds it: one word a character, ending in zero."""
    return [ord(c) for c in text] + [0]


def words_to_text(words: list[int]) -> str:
    out = []
    for value in words:
        if value == 0:
            break
        out.append(chr(value) if 0 < value < 0x110000 else "?")
    return "".join(out)


def words_to_host_bytes(words: list[int]) -> bytes:
    """A file from the machine, as a host file.

    A word a byte, which is how a host file got there in the first place, and
    which is also right for text: this machine holds a character a word, and
    for anything in the first 256 those are the same number. Above that they
    are not, so text that is not Latin-1 comes back as UTF-8 instead -- said
    out loud rather than guessed at silently.
    """
    if all(0 <= value < 256 for value in words):
        return bytes(words)
    return "".join(chr(v) for v in words).encode("utf-8")


def host_bytes_to_words(raw: bytes) -> list[int]:
    """A host file, as this machine stores one: a word a byte."""
    return list(raw)
