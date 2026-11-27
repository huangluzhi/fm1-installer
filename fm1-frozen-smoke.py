import ctypes
import subprocess
import sys
import time
import zipfile
from ctypes import wintypes
from pathlib import Path
from tempfile import TemporaryDirectory


user32 = ctypes.WinDLL("user32")
callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.EnumWindows.argtypes = (callback, wintypes.LPARAM)
user32.EnumChildWindows.argtypes = (wintypes.HWND, callback, wintypes.LPARAM)
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def windows(pid):
    result = {}

    def caption(hwnd):
        buffer = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd) + 1)
        user32.GetWindowTextW(hwnd, buffer, len(buffer))
        return buffer.value

    @callback
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and caption(hwnd):
            parts = [caption(hwnd)]

            @callback
            def child(handle, _):
                parts.append(caption(handle))
                return True

            user32.EnumChildWindows(hwnd, child, 0)
            result[hwnd] = "\n".join(filter(None, parts))
        return True

    user32.EnumWindows(visit, 0)
    return result


with TemporaryDirectory(dir=Path(__file__).parent) as staging:
    with zipfile.ZipFile(sys.argv[1]) as archive:
        archive.extractall(staging)
    exe = Path(staging) / "FM1 Installer" / "FM1 Installer.exe"
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    process = subprocess.Popen([exe], cwd=exe.parent, startupinfo=startup)
    try:
        for _ in range(90):
            if process.poll() is not None:
                raise RuntimeError(f"Exited with code {process.returncode} before the installer opened")
            found = windows(process.pid)
            for title in found.values():
                if title.splitlines()[0] == "FM-1 固件安装器":
                    print("PASS: freshly extracted executable opened the FM-1 main window")
                    sys.exit(0)
                if "Failed to execute script" in title or "Unhandled exception" in title:
                    print(title)
                    raise RuntimeError("Frozen application runtime error")
            time.sleep(0.1)
        raise RuntimeError(f"Main window did not open: {windows(process.pid)}")
    finally:
        for hwnd in windows(process.pid):
            user32.PostMessageW(hwnd, 0x0010, 0, 0)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=4)
