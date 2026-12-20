"""Stereo PCM for the optional T27 player, using Windows' waveOut device."""
from array import array
from contextlib import contextmanager
from dataclasses import dataclass
import struct
from threading import Event, Lock, Thread

RATE = 11025
FRAMES = 256
# Linux DOOM's default snd_channels. Lower priority numbers win.
CHANNELS = 3
PRIORITY = {
    b"DS" + name: rank
    for rank, names in (
        (32, b"TELEPT PLDETH BRSDTH CYBDTH SPIDTH"),
        (60, b"BAREXP GETPOW"),
        (64, b"PISTOL SHOTGN PLASMA BFG SAWUP SAWIDL SAWFUL SAWHIT RLAUNC PUNCH"),
        (78, b"SWTCHN SWTCHX SLOP ITEMUP WPNUP NOWAY"),
        (90, b"SPISIT"),
        (92, b"CYBSIT"),
        (94, b"BRSSIT"),
        (98, b"POSIT1 POSIT2 POSIT3 BGSIT1 BGSIT2 SGTSIT CACSIT"),
        (120, b"POSACT BGACT DMACT"),
        (96, b"PLPAIN DMPAIN POPAIN OOF"),
        (100, b"PSTART PSTOP DOROPN DORCLS BDOPN BDCLS"),
        (119, b"STNMOV"),
    )
    for name in names.split()
}


@dataclass
class Voice:
    origin: int
    priority: int
    samples: bytes
    left: int
    right: int
    position: int = 0


def samples(wav):
    # effects() emits a canonical 44-byte header and mono unsigned 8-bit data.
    rate, = struct.unpack_from("<I", wav, 24)
    pcm = wav[44:]
    if rate == RATE:
        return pcm
    return bytes(pcm[i * rate // RATE] for i in range(len(pcm) * RATE // rate))


class Mixer:
    def __init__(self, sounds):
        self.sounds = {key: samples(wav) for key, wav in sounds.items()}
        self.voices = []
        self.lock = Lock()

    @staticmethod
    def levels(volume, separation, gain):
        level = min(127, gain) * min(15, volume) // 15
        # Quadratic pan law in i_sound.c, with a centre separation of 128.
        left = level - ((level * (separation + 1)**2) >> 16)
        right = level - ((level * (separation - 256)**2) >> 16)
        return left, right

    def reposition(self, volume, origin, separation, gain):
        """Change an existing voice without rewinding or reviving it."""
        if not origin:
            return
        with self.lock:
            for voice in self.voices:
                if voice.origin == origin:
                    if not gain:
                        self.voices.remove(voice)
                    else:
                        voice.left, voice.right = self.levels(volume, separation, gain)
                    break

    def start(self, name, volume, origin=0, separation=128, gain=127):
        if not volume or not gain or name not in self.sounds:
            return
        left, right = self.levels(volume, separation, gain)
        priority = PRIORITY.get(name, 70)
        voice = Voice(origin, priority, self.sounds[name], left, right)
        with self.lock:
            if origin:
                for index, current in enumerate(self.voices):
                    if current.origin == origin:
                        self.voices[index] = voice
                        return
            if len(self.voices) < CHANNELS:
                self.voices.append(voice)
                return
            for index, current in enumerate(self.voices):
                if current.priority >= priority:
                    self.voices[index] = voice
                    return

    def mix(self, frames):
        mixed = [0] * (2 * frames)
        with self.lock:
            for voice in self.voices:
                start = voice.position
                for i, value in enumerate(voice.samples[start:start + frames]):
                    sample = (value - 128) * 256
                    mixed[2*i] += int(sample * voice.left / 127)
                    mixed[2*i + 1] += int(sample * voice.right / 127)
                voice.position += frames
            self.voices[:] = [v for v in self.voices if v.position < len(v.samples)]
        return array("h", (max(-32768, min(32767, v)) for v in mixed)).tobytes()


@contextmanager
def output(mixer):
    """Keep three short buffers alive until the driver returns them."""
    import ctypes as ct
    from ctypes import wintypes as win

    class Header(ct.Structure):
        _fields_ = [("data", ct.c_void_p), ("length", win.DWORD), ("recorded", win.DWORD),
                    ("user", ct.c_size_t), ("flags", win.DWORD), ("loops", win.DWORD),
                    ("next", ct.c_void_p), ("reserved", ct.c_size_t)]

    audio = ct.WinDLL("winmm")
    handle = win.HANDLE()
    audio.waveOutOpen.argtypes = [ct.POINTER(win.HANDLE), win.UINT, ct.c_void_p,
                                  ct.c_size_t, ct.c_size_t, win.DWORD]
    for call in (audio.waveOutPrepareHeader, audio.waveOutWrite, audio.waveOutUnprepareHeader):
        call.argtypes = [win.HANDLE, ct.POINTER(Header), win.UINT]
    audio.waveOutReset.argtypes = audio.waveOutClose.argtypes = [win.HANDLE]

    def check(result):
        if result:
            raise OSError(f"Windows PCM playback failed (WinMM {result})")

    fmt = ct.create_string_buffer(struct.pack("<HHIIHHH", 1, 2, RATE, RATE * 4, 4, 16, 0))
    check(audio.waveOutOpen(ct.byref(handle), 0xffffffff, fmt, 0, 0, 0))
    buffers = []
    stop = Event()
    errors = []

    def stream():
        try:
            while not stop.is_set():
                for header, data in buffers:
                    while header.flags & 16:  # WHDR_INQUEUE
                        if stop.wait(0.002):
                            return
                    if stop.is_set():
                        return
                    data.raw = mixer.mix(FRAMES)
                    check(audio.waveOutWrite(handle, ct.byref(header), ct.sizeof(header)))
        except OSError as exc:
            errors.append(exc)

    try:
        for _ in range(3):
            data = ct.create_string_buffer(FRAMES * 4)
            header = Header(ct.addressof(data), len(data))
            check(audio.waveOutPrepareHeader(handle, ct.byref(header), ct.sizeof(header)))
            buffers.append((header, data))
        worker = Thread(target=stream, daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()
    finally:
        audio.waveOutReset(handle)
        for header, data in buffers:
            audio.waveOutUnprepareHeader(handle, ct.byref(header), ct.sizeof(header))
        audio.waveOutClose(handle)
    if errors:
        raise errors[0]
