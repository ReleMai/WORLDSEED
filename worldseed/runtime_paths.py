"""Paths needed before the frozen game sets its working directory and imports config."""
import os
from pathlib import Path


def windows_runtime() -> Path:
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'WORLDSEED'
