"""Optional loopback audio sink for the local WAD launcher."""
from contextlib import contextmanager, nullcontext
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


def serve(listener, sounds, play, stop, midi, mixer):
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
            spatial = ()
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
                # TCP may split a position and its sound name across reads.
                end = len(pending) // 8 * 8
                for i in range(0, end, 8):
                    packet = pending[i:i + 8]
                    if packet[:2] == bytes([255, 4]):
                        volume = min(15, packet[5])
                        if midi:
                            midi(packet)
                    elif packet[0] == 255:
                        if midi:
                            midi(packet)
                    elif packet[0] == 253:
                        if mixer:
                            mixer.reposition(volume, *struct.unpack_from("<HBB", packet, 1))
                    elif packet[0] == 254:
                        spatial = struct.unpack_from("<HBB", packet, 1)
                    else:
                        name = packet.rstrip(b"\0")
                        if mixer:
                            mixer.start(name, volume, *spatial)
                        elif play and volume and name in sounds:
                            play(attenuate(sounds[name], volume))
                        spatial = ()
                pending = pending[end:]
        if midi:
            midi(bytes([255, 1, 0, 0, 0, 0, 0, 0]))


@contextmanager
def player(wad, play=None, midi=None, *, enable_effects=True, mixer=None):
    import doom_mix

    sounds = effects(wad) if enable_effects else {}
    if enable_effects and not sounds:
        raise ValueError("no supported WAD sound effects")
    output = nullcontext()
    if enable_effects and play is None and mixer is None:
        mixer = doom_mix.Mixer(sounds)
        output = doom_mix.output(mixer)
    with output, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        stop = threading.Event()
        worker = threading.Thread(target=serve, args=(listener, sounds, play, stop, midi, mixer), daemon=True)
        worker.start()
        try:
            yield listener.getsockname()[1]
        finally:
            stop.set()
            worker.join(0.5)
