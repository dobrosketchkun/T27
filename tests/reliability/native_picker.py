"""Exercise the actual Windows Common Item Dialog and its returned selections."""
import ctypes
from ctypes import wintypes as w
import json
from pathlib import Path
import subprocess
import time


def run(work):
    user = ctypes.windll.user32
    user.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
    user.FindWindowW.restype = w.HWND
    user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user.GetDlgCtrlID.argtypes = [w.HWND]
    user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPCWSTR]
    callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumChildWindows.argtypes = [w.HWND, callback, w.LPARAM]
    work = Path(work).resolve()
    folder = work / 'picker folders'
    (folder / 'one').mkdir(parents=True)
    (folder / 'two').mkdir()
    files = [folder / 'one.txt', folder / 'two.txt']
    for path in files:
        path.write_text('native picker fixture', encoding='utf-8')

    def choose(kind, paths):
        child = subprocess.Popen(['powershell.exe', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass',
            '-File', str(Path(__file__).with_suffix('.ps1')), '-Kind', kind],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        dialog = None
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                dialog = user.FindWindowW(None, f'T27 picker test {child.pid}')
                if dialog:
                    break
                if child.poll() is not None:
                    raise AssertionError(child.communicate())
                time.sleep(.05)
            assert dialog, 'Native picker did not open'
            if paths is None:
                user.PostMessageW(dialog, 0x10, 0, 0)  # close this test-owned dialog
            else:
                controls = {}
                @callback
                def visit(hwnd, _):
                    cls = ctypes.create_unicode_buffer(128)
                    user.GetClassNameW(hwnd, cls, 128)
                    number = user.GetDlgCtrlID(hwnd)
                    if cls.value == 'Edit' and number == (1148 if kind == 'files' else 1152):
                        controls['name'] = hwnd
                    if cls.value == 'Button' and number == 1:
                        controls['accept'] = hwnd
                    return True
                while time.monotonic() < deadline:
                    user.EnumChildWindows(dialog, visit, 0)
                    if len(controls) == 2:
                        break
                    time.sleep(.05)
                assert len(controls) == 2, 'Native file-name and accept controls missing'
                time.sleep(.5)  # wait for the Shell view to finish initializing
                names = ' '.join(f'"{path}"' for path in paths)
                user.SendMessageW(controls['name'], 0x0c, 0, names)  # WM_SETTEXT
                user.PostMessageW(controls['accept'], 0xf5, 0, 0)  # BM_CLICK
            out, err = child.communicate(timeout=15)
            assert child.returncode == 0, (child.returncode, out, err.decode(errors='replace'))
            selected = json.loads(out.decode('utf-8-sig'))
            assert sorted(selected) == sorted(str(p) for p in (paths or [])), selected
        finally:
            if child.poll() is None:
                if dialog:
                    user.PostMessageW(dialog, 0x10, 0, 0)
                try:
                    child.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill(); child.communicate()

    choose('files', files)
    choose('folders', [folder / 'one', folder / 'two'])
    choose('destination', [folder / 'one'])
    choose('files', None)
    print('ok: native Explorer dialogs return multiple files, multiple folders, a destination, and cancellation', flush=True)
