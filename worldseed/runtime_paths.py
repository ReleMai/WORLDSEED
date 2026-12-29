"""Paths needed before the frozen game sets its working directory and imports config."""
import os
from pathlib import Path


def windows_runtime() -> Path:
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'WORLDSEED'


def mark_game_running(*, launcher=False):
    """Inno Setup checks this process-scoped mutex before touching game files."""
    if os.name == 'nt':
        import ctypes
        mutex = ctypes.windll.kernel32.CreateMutexW
        mutex.restype = ctypes.c_void_p
        # Windows releases the handle when the game exits.
        name = r'Local\WorldseedLauncherRunning' if launcher else r'Local\WorldseedGameRunning'
        if not mutex(None, False, name):
            raise ctypes.WinError()
