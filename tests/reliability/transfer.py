"""Real guest/host transfers: trees, text, conflicts and interrupted writes."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run(image=None):
    do.require_conda_env()
    do.BUILD.mkdir(parents=True, exist_ok=True)
    if image is None:
        do.cargo_build_fast()
        image, _ = do.assemble('sw/kernel')
    do.tas_module()
    import mkimage
    work = Path(tempfile.mkdtemp(prefix='transfer-', dir=do.BUILD))
    source = work / 'source'
    (source / 'nested' / 'empty').mkdir(parents=True)
    (source / 'nested' / 'all.bin').write_bytes(bytes(range(256)) * 4)
    (source / 'empty.txt').write_bytes(b'')
    (source / 'hello world.txt').write_bytes(b'hello\r\nworld\n')
    (source / 'utf8.txt').write_text('caf\u00e9 \u3042\n', encoding='utf-8')
    ports, reserves = [], []
    for _ in range(2):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Reserve on the same interfaces as the emulator and copy client.
        s.bind(('0.0.0.0', 0)); ports.append(s.getsockname()[1]); reserves.append(s)
    for s in reserves: s.close()
    guest_port, host_port = ports
    transcript = (work / 'guest.log').open('w+b')
    machine = subprocess.Popen([str(do.FAST_CLI), '--rom', str(do.build_rom()), '--disk', str(image),
        '--max-steps', '0', '--net', str(guest_port), '--net-peer', str(host_port)],
        stdin=subprocess.PIPE, stdout=transcript, stderr=transcript)
    machine.stdin.write(b'share replace\n'); machine.stdin.close(); machine.stdin = None
    def copy(*args, success=True):
        result = subprocess.run([str(do.FAST_COPY), '--port', str(host_port), '--peer', str(guest_port), *map(str,args)],
            capture_output=True, encoding='utf-8', timeout=90)
        assert (result.returncode == 0) == success, (args, result.stdout, result.stderr)
        return result.stdout + result.stderr
    try:
        time.sleep(3)
        copy('--who')
        copy('--recursive', source, 't27:/workspace/transfer')
        copy('--recursive', 't27:/workspace/transfer', work / 'back')
        for p in source.rglob('*'):
            q = work / 'back' / p.relative_to(source)
            assert q.is_dir() if p.is_dir() else q.read_bytes() == p.read_bytes(), p
        assert 'already exists' in copy(source, 't27:/workspace/transfer', success=False)
        assert 'already exists' in copy('t27:/workspace/transfer', work / 'back', success=False)
        item = 't27:/workspace/replace.bin'
        copy('--replace', source / 'empty.txt', item, success=False)
        copy(source / 'empty.txt', item)
        copy('--replace', source, item, success=False)
        copy('--replace', source / 'empty.txt', 't27:/workspace/transfer', success=False)
        copy('--replace', '--packed', source / 'nested/all.bin', item)
        copy('--packed', item, work / 'unpacked.bin')
        assert (work / 'unpacked.bin').read_bytes() == bytes(range(256)) * 4
        copy('--text', source / 'utf8.txt', 't27:/workspace/native.txt')
        copy('--text', 't27:/workspace/native.txt', work / 'native.txt')
        assert (work / 'native.txt').read_bytes() == (source / 'utf8.txt').read_bytes()
        copy('t27:/workspace/native.txt', work / 'not-binary', success=False)
        assert not (work / 'not-binary').exists()
        native = work / 'native.words'
        native.write_bytes(mkimage._words([-3812798742493, -1, 0, 256, 3812798742493]))
        copy('--words', native, 't27:/workspace/native.words')
        copy('--words', 't27:/workspace/native.words', work / 'words-back')
        assert (work / 'words-back').read_bytes() == native.read_bytes()
        for name in ['a normal document name longer than twenty-three.txt', 'n' * 215]:
            remote = 't27:/workspace/' + name
            sent = copy(source / 'utf8.txt', remote)
            received = copy(remote, work / 'long-back')
            assert '0%' in sent and '100%' in sent and '100%' in received
            assert (work / 'long-back').read_bytes() == (source / 'utf8.txt').read_bytes()
            (work / 'long-back').unlink()
            assert name in copy('--entries', 't27:/workspace')
        copy(source, 't27:/workspace/' + 'n' * 216, success=False)
        big = work / 'big.bin'; big.write_bytes(bytes(range(256)) * 4096)
        writer = subprocess.Popen([str(do.FAST_COPY), '--port', str(host_port), '--peer', str(guest_port),
            str(big), 't27:/workspace/interrupted.bin'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            assert b'Transferring' in writer.stdout.readline()
            while True:
                progress = writer.stdout.readline()
                assert progress, 'writer stopped before transferring data'
                if b'words' in progress and b' 0 / ' not in progress:
                    break
        finally:
            writer.kill(); writer.communicate(timeout=10)
        copy('--abort')
        listing = copy('--entries', 't27:/workspace')
        assert 'interrupted.bin' not in listing and '.pending-' not in listing, listing
        writer = subprocess.Popen([str(do.FAST_COPY), '--port', str(host_port), '--peer', str(guest_port),
            '--replace', str(big), item], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for line in writer.stdout:
                if b'words' in line and b' 0 / ' not in line:
                    break
            else:
                raise AssertionError('replacement stopped before transferring data')
        finally:
            writer.kill()
            writer.communicate(timeout=10)
        copy('--abort')
        copy('--packed', item, work / 'retained.bin')
        assert (work / 'retained.bin').read_bytes() == bytes(range(256)) * 4
        copy(source / 'empty.txt', 't27:/workspace/after-cancel.txt')
        print('ok: nested/empty folders, all octets, UTF-8/native text, conflicts, path limits and interrupted writes', flush=True)
        if sys.platform == 'win32':
            from native_picker import run as native_pickers
            native_pickers(work)
            result = subprocess.run(['powershell.exe', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File',
                str(Path(__file__).with_name('transfer_gui.ps1')), '-CopyExe', str(do.FAST_COPY),
                '-GuestPort', str(guest_port), '-HostPort', str(host_port), '-Work', str(work)],
                capture_output=True, encoding='utf-8', errors='replace', timeout=90)
            assert result.returncode == 0, result.stdout + result.stderr
            print(result.stdout.strip(), flush=True)
        # Launcher policy must enable real guest access; offline still shows a useful window.
        from PIL import Image
        from ui_reader import locate
        for online in (False, True):
            shot = work / ('guest-online.ppm' if online else 'guest-offline.ppm')
            # This separate launcher has no peer. Let the OS bind a fresh
            # port atomically while keeping a nonzero simulated link address.
            args = ['--net', '0', '--net-address', str(host_port)] if online else []
            result = subprocess.run([str(do.FAST_GUI), '--rom', str(do.build_rom()), '--disk', str(image),
                '--frames', '650', '--screenshot', str(shot), *args],
                input=do.desktop_keys('runapp /system/share\n').encode(), capture_output=True, timeout=120)
            assert result.returncode == 0, result.stderr
            assert locate(shot, 'Exchange files with your host computer', style=2)
            assert locate(shot, 'Stop sharing' if online else 'Offline. Restart the simulator with --net 9001 --net-peer 9002.')
            Image.open(shot).save(shot.with_suffix('.png'))
        print('ok: guest launcher opens File Transfer with network access and useful offline feedback', flush=True)
        return 0
    finally:
        machine.kill(); machine.communicate(timeout=10); transcript.close()


if __name__ == '__main__':
    raise SystemExit(run(Path(sys.argv[1]) if len(sys.argv) > 1 else None))
