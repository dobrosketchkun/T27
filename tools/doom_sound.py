"""Optional loopback audio sink for the local WAD launcher."""
from contextlib import contextmanager
from io import BytesIO
import socket
import struct
import threading
import wave


def effects(wad):
    """Convert bounded DMX format 3 samples to in-memory unsigned PCM WAVs."""
    if len(wad) < 12 or wad[:4] != b"IWAD":
        return {}
    count, offset = struct.unpack_from("<II", wad, 4)
    if count > 8192 or offset + 16 * count > len(wad):
        return {}
    sounds = {}
    for pos, size, name in struct.iter_unpack("<II8s", wad[offset:offset + 16 * count]):
        if not name.startswith(b"DS") or size < 8 or pos + size > len(wad):
            continue
        fmt, rate, n = struct.unpack_from("<HHI", wad, pos)
        if fmt != 3 or not 4000 <= rate <= 48000 or not 32 < n <= min(size - 8, rate * 5):
            continue
        out = BytesIO()
        with wave.open(out, "wb") as writer:
            writer.setparams((1, 1, rate, 0, "NONE", ""))
            writer.writeframes(wad[pos + 24:pos + 8 + n - 16])
        sounds[name.rstrip(b"\0")] = out.getvalue()
    return sounds


def attenuate(sound, volume):
    """effects() produces canonical 44-byte WAV headers and unsigned 8-bit PCM."""
    if volume == 15:
        return sound
    table = bytes(128 + round((sample - 128) * volume / 15) for sample in range(256))
    return sound[:44] + sound[44:].translate(table)


def serve(listener, sounds, play, stop, midi):
    # A desktop relaunch creates a new guest connection.
    listener.settimeout(0.2)
    while not stop.is_set():
        try:
            connection, _ = listener.accept()
        except TimeoutError:
            continue
        except OSError:
            return
        with connection:
            connection.settimeout(0.2)
            volume = 15
            pending = b""
            while not stop.is_set():
                try:
                    data = connection.recv(1024)
                except TimeoutError:
                    continue
                except OSError:
                    break
                if not data:
                    break
                pending += data
                # Keep every MIDI packet in order. Effects use a single
                # voice, so only play the most recent one in each batch.
                end = len(pending) // 8 * 8
                sound = None
                for i in range(0, end, 8):
                    packet = pending[i:i + 8]
                    if packet[:2] == bytes([255, 4]):
                        volume = min(15, packet[5])
                        if midi:
                            midi(packet)
                    elif packet[0] == 255:
                        if midi:
                            midi(packet)
                    else:
                        sound = sounds.get(packet.rstrip(b"\0"), sound)
                pending = pending[end:]
                if sound and volume:
                    play(attenuate(sound, volume))
        if midi:
            midi(bytes([255, 1, 0, 0, 0, 0, 0, 0]))


@contextmanager
def player(wad, play=None, midi=None):
    if play is None:
        import winsound

        def play(data):
            winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)

    sounds = effects(wad)
    if not sounds:
        raise ValueError("no supported WAD sound effects")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        stop = threading.Event()
        worker = threading.Thread(target=serve, args=(listener, sounds, play, stop, midi), daemon=True)
        worker.start()
        try:
            yield listener.getsockname()[1]
        finally:
            stop.set()
            worker.join(0.5)
