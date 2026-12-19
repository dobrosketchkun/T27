"""Check sound decoding and the guest modem path without audible playback."""
from io import BytesIO
from pathlib import Path
import subprocess
import threading
import wave

from doom_viewer import ROOT, do, mkimage
from doom_motion import compile_fixture
import doom_sound


def main():
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build" / "doom-audio"
    do.cargo_build_fast()
    raw = (ROOT / "_local/DOOM.WAD").read_bytes()
    sounds = doom_sound.effects(raw)
    assert not doom_sound.effects(raw[:20])
    for key in b"DSPISTOL DSSHOTGN DSRLAUNC DSPLASMA DSBFG DSITEMUP DSDOROPN DSTELEPT".split():
        with wave.open(BytesIO(sounds[key])) as sample:
            assert sample.getnchannels() == sample.getsampwidth() == 1
            assert sample.getnframes() and len(set(sample.readframes(4096))) > 2
    program = compile_fixture(Path(__file__).with_suffix(".t27"))
    disk = do.BUILD / "audio.timg"
    disk.write_bytes(mkimage.install(do._guest_disk(["sh"], []), "audio", program, True))
    received = threading.Event()

    def capture(data):
        if data == sounds[b"DSPISTOL"]:
            received.set()

    with doom_sound.player(raw, capture) as port:
        run = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
                              "--max-steps", "20000000"], input=f" audio {port}\n exit\n".encode(),
                             capture_output=True, timeout=60, check=True)
        assert b"audio passed" in run.stdout and received.wait(2), run.stdout
    print("ok guest sound event and", len(sounds), "decoded effects")


if __name__ == "__main__":
    main()
