"""Check sound decoding and the guest modem path without audible playback."""
from io import BytesIO
from pathlib import Path
import struct
import subprocess
import threading
import wave

from doom_viewer import ROOT, do, doom, mkimage, run_fixture
from doom_motion import compile_fixture
import doom_mix
import doom_sound
from doom_midi import Sequencer


def check_sequencer():
    sent = []
    played = threading.Event()
    reset = threading.Event()

    def send(message):
        sent.append(message)
        played.set()

    device = Sequencer(send, reset.set)
    worker = threading.Thread(target=device.play)
    worker.start()
    try:
        start = bytes([255, 1, 0, 0, 0, 0, 0, 0])
        note = bytes([255, 2, 0, 0, 0, 144, 60, 100])
        end = bytes([255, 3, 140, 0, 0, 0, 0, 0])
        for bad in (note[:5] + bytes([240, 1, 0]), note[:-1] + bytes([128])):
            device.packet(start)
            device.packet(note)
            device.packet(bad)
            device.packet(end)
            assert device.track is None
        device.packet(start)
        device.packet(note)
        device.packet(end)
        assert played.wait(2) and sent[0] == 0x643c90
        device.packet(start)
        assert reset.wait(2)
        played.clear()
        device.packet(bytes([255, 4, 0, 0, 0, 15, 6, 0]))
        device.packet(note)
        device.packet(end)
        assert played.wait(2) and sent[-1] == 0x283c90
    finally:
        device.close()
        worker.join(2)
        assert not worker.is_alive()


def check_mixer(sounds):
    mixer = doom_mix.Mixer(sounds)
    mixer.start(b"DSSTNMOV", 15, 1)
    mixer.start(b"DSPISTOL", 15, 2)
    mixer.start(b"DSSHOTGN", 15, 3)
    mixer.start(b"DSPLDETH", 15, 4)
    mixer.start(b"DSSTNMOV", 15, 5)
    assert [v.origin for v in mixer.voices] == [4, 2, 3]
    mixer.start(b"DSPISTOL", 15, 2, 32)
    assert mixer.voices[1].left > mixer.voices[1].right
    mixer.start(b"DSPISTOL", 15, 2, 224)
    assert mixer.voices[1].right > mixer.voices[1].left
    mixer.mix(8)
    mixer.reposition(15, 2, 32, 127)
    assert mixer.voices[1].position == 8 and mixer.voices[1].left > mixer.voices[1].right
    mixer.reposition(15, 2, 32, 0)
    mixer.reposition(15, 2, 128, 127)
    assert [v.origin for v in mixer.voices] == [4, 3]
    mixer.mix(6 * doom_mix.RATE)
    assert not mixer.voices and not any(mixer.mix(8))
    # A short synthetic peak should saturate without wrapping.
    mixer.sounds[b"peak"] = bytes([255, 0])
    mixer.start(b"peak", 15)
    mixer.start(b"peak", 15)
    assert struct.unpack("<hhhh", mixer.mix(2)) == (32767, 32767, -32768, -32768)


def main():
    do.require_conda_env()
    check_sequencer()
    if not do.build_tag:
        do.BUILD = ROOT / "build" / "doom-audio"
    do.cargo_build_fast()
    raw = (ROOT / "_local/DOOM.WAD").read_bytes()
    sounds = doom_sound.effects(raw)
    assert not doom_sound.effects(raw[:20])
    check_mixer(sounds)
    shot = sounds[b"DSPISTOL"]
    assert doom_sound.attenuate(shot, 15) == shot
    assert set(doom_sound.attenuate(shot, 0)[44:]) == {128}
    assert doom_sound.attenuate(shot, 8) != shot
    for key in b"DSPISTOL DSSHOTGN DSRLAUNC DSPLASMA DSBFG DSITEMUP DSWPNUP DSGETPOW DSOOF DSNOWAY DSDOROPN DSTELEPT".split():
        with wave.open(BytesIO(sounds[key])) as sample:
            assert sample.getnchannels() == sample.getsampwidth() == 1
            assert sample.getnframes() and len(set(sample.readframes(4096))) > 2
    program = compile_fixture(Path(__file__).with_suffix(".t27"))
    rom, disk = doom.build(raw)
    run_fixture(rom, disk, "music")
    disk.write_bytes(mkimage.install(disk.read_bytes(), "audio", program, True))
    received = threading.Event()

    updates = []

    class Capture(doom_mix.Mixer):
        def reposition(self, volume, origin, separation, gain):
            super().reposition(volume, origin, separation, gain)
            updates.append((origin, separation, gain))

        def start(self, *args):
            super().start(*args)
            if len(self.voices) == 3:
                received.set()

    mixer = Capture(sounds)

    ready = threading.Event()
    midi = Sequencer(lambda msg: None, lambda: None)

    tracks = []

    def packet(data):
        midi.packet(data)
        if midi.track:
            tracks.append(midi.track)
            ready.set()

    with doom_sound.player(raw, midi=packet, mixer=mixer) as port:
        run = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk),
                              "--max-steps", "100000000"], input=f" audio {port}\n exit\n".encode(),
                             capture_output=True, timeout=60, check=True)
        assert b"audio passed" in run.stdout and received.wait(2), run.stdout
        assert ready.wait(2), 'incomplete MIDI stream'
        centre, left, right = mixer.voices
        assert centre.samples == doom_mix.samples(shot)
        assert left.origin == 1 and left.left > left.right
        assert right.origin == 502 and right.right < right.left < left.left
        assert [origin for origin, _, _ in updates] == [1, 1, 502], updates
        assert updates[0][1] > 128 and updates[1][1] < 128 and updates[2][1] < 128
        events, duration = tracks[0]
        assert f"{len(events)} {duration}".encode() in run.stdout.splitlines()
        assert any(msg & 0xf0 == 0x90 for _, msg in events)
        print("ok MIDI score", len(events), "events over", duration, "ticks")
    print("ok guest sound event and", len(sounds), "decoded effects")


if __name__ == "__main__":
    main()
