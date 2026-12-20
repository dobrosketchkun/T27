"""Optional MIDI output device for the timestamped T27 audio stream."""
from contextlib import contextmanager
from threading import Condition, Thread
from time import monotonic


class Sequencer:
    """Collect a track before playing it. A new header interrupts the old track."""

    def __init__(self, send, reset):
        self.send = send
        self.reset = reset
        self.changes = Condition()
        self.incoming = None
        self.track = None
        self.closed = False
        self.volume = 15

    def packet(self, data):
        op = data[1]
        tick = int.from_bytes(data[2:5], "little")
        if op == 4:
            with self.changes:
                self.volume = min(15, data[6])
                if not self.volume:
                    self.reset()
            return
        if op == 1:
            self.incoming = []
            self.replace(None)
            return
        if self.incoming is None:
            return
        if self.incoming and tick < self.incoming[-1][0]:
            self.incoming = None
            return
        if op == 2:
            status, a, b = data[5:8]
            if (status >> 4 not in (8, 9, 11, 12, 14) or a > 127 or b > 127
                    or len(self.incoming) >= 32768):
                self.incoming = None
                return
            self.incoming.append((tick, status | a << 8 | b << 16))
        elif op == 3:
            if self.incoming and tick:
                self.replace((self.incoming, tick))
            self.incoming = None

    def replace(self, track):
        with self.changes:
            self.track = track
            self.changes.notify_all()

    def close(self):
        with self.changes:
            self.closed = True
            self.changes.notify_all()

    def play(self):
        with self.changes:
            while not self.closed:
                track = self.track
                if track is None:
                    self.changes.wait()
                    continue
                messages, duration = track
                start = monotonic()
                index = 0
                while self.track is track and not self.closed:
                    tick = messages[index][0] if index < len(messages) else duration
                    remaining = start + tick / 140 - monotonic()
                    if remaining > 0:
                        self.changes.wait(remaining)
                    elif index == len(messages):
                        self.reset()
                        index = 0
                        start = monotonic()
                    else:
                        message = messages[index][1]
                        if message & 0xf0 == 0x90:
                            velocity = (message >> 16) * self.volume // 15
                            message = message & 0xffff | velocity << 16
                        self.send(message)
                        index += 1
                self.reset()


@contextmanager
def output():
    import ctypes
    from ctypes import wintypes

    midi = ctypes.WinDLL("winmm")
    handle = wintypes.HANDLE()
    midi.midiOutOpen.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.UINT,
                                 ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
    midi.midiOutShortMsg.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    midi.midiOutReset.argtypes = midi.midiOutClose.argtypes = [wintypes.HANDLE]
    result = midi.midiOutOpen(ctypes.byref(handle), 0xffffffff, 0, 0, 0)
    if result:
        raise OSError(f"cannot open the default MIDI output (WinMM {result})")
    try:
        device = Sequencer(lambda msg: midi.midiOutShortMsg(handle, msg),
                           lambda: midi.midiOutReset(handle))
        thread = Thread(target=device.play, daemon=True)
        thread.start()
        try:
            yield device.packet
        finally:
            device.close()
            thread.join()
    finally:
        midi.midiOutClose(handle)
