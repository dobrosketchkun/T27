"""Upgrade a pinned pre-journal installation through guest file operations."""
from pathlib import Path
import hashlib
import io
import json
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do

REVISION = "cf86d191bd26892db8ee94209a15703ac7650580"
PROGRAMS = ["sh", "bootctl", "echo", "cat", "cp", "fsck"]


def run():
    do.require_conda_env()
    checkout = do.BUILD / "historical-source"
    checkout.mkdir(exist_ok=True)
    archive = subprocess.check_output(["git", "archive", "--format=zip", REVISION], cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        source.extractall(checkout)
    # Separate interpreter and source root prevent importing today's compiler
    # into yesterday's fixture. This immutable Git revision is the fixture.
    script = f"import do; do.BUILD.mkdir(exist_ok=True); (do.BUILD/'historical.timg').write_bytes(do._guest_disk({PROGRAMS!r}, [])); do.build_rom()"
    subprocess.run([sys.executable, "-c", script], cwd=checkout, check=True, timeout=180)
    image = (checkout / "build/historical.timg").read_bytes()
    original_hash = hashlib.sha256(image).hexdigest()
    do.tas_module()
    import mkimage
    # Installation media is present before the old machine's first boot.
    # Once that boot has saved user data, every upgrade write is guest I/O.
    kernel = do.build_texe("sw/kernel")[1]
    isa = do.tas_module().generated.isa
    header_bytes = isa.TEXE_HEADER_TRYTES * 2
    kernel = kernel[:header_bytes] + bytes(isa.SECTOR_TRYTES * 2 - header_bytes) + kernel[header_bytes:]
    image = mkimage.install(image, "next-kernel", kernel, False)
    for name in PROGRAMS:
        image = mkimage.install(image, "next-" + name, do.build_texe("sw/user/" + name)[1], True)
    disk = do.BUILD / "historical-working.timg"
    disk.write_bytes(image)
    old_rom = checkout / "build/rom.bin"
    commands = "echo previous-release-work > /document\nbootctl prepare next\ncp /apps/next-kernel /systems/next/kernel\n"
    commands += "".join(f"cp /apps/next-{name} /systems/next/system/{name}\n" for name in PROGRAMS)
    commands += "bootctl seal next\nbootctl stage next\nexit\n"
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(old_rom), "--disk", str(disk),
        "--disk-out", str(disk), "--max-steps", "2000000000"], input=commands.encode(), capture_output=True, timeout=240)
    output = result.stdout.decode(errors="replace")
    (do.BUILD / "historical-stage.log").write_text(output, encoding="utf-8")
    assert result.returncode == 0 and "candidate staged" in output, output
    staged = disk.read_bytes()
    output, tree = do._guest_run(staged,
        "cat /document\nbootctl health next\nbootctl confirm\nfsck\nexit\n", "historical-confirm")
    assert "candidate confirmed" in output and "the disk is sound" in output, output
    assert do._guest_text(tree, "document") == "previous-release-work\n"
    confirmed = (do.BUILD / "historical-confirm-after.timg").read_bytes()
    output, _ = do._guest_run(confirmed, "bootctl rollback\nexit\n", "historical-rollback")
    output, tree = do._guest_run((do.BUILD / "historical-rollback-after.timg").read_bytes(),
        "cat /document\nbootctl status\nfsck\nexit\n", "historical-old-again")
    assert "active 0" in output and "the disk is sound" in output, output
    assert do._guest_text(tree, "document") == "previous-release-work\n"
    (do.BUILD / "historical-result.json").write_text(json.dumps({
        "revision": REVISION, "fixture_sha256": original_hash,
        "upgrade": "passed", "rollback": "passed", "userdata": "preserved",
    }, indent=2), encoding="utf-8")
    print(f"ok: historical {REVISION[:7]} upgrade, journal migration and rollback preserve user data")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
