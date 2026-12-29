"""Load PortAudio from the OS or the optional local Linux runtime."""

import ctypes.util
import importlib
from pathlib import Path
import threading

_lock = threading.Lock()


def audio_backend(data):
    with _lock:
        original = ctypes.util.find_library
        local = next(
            (Path(data) / 'voice-runtime' / 'usr' / 'lib').glob('*/libportaudio.so.2'), None
        )
        if local:
            ctypes.util.find_library = lambda name: (
                str(local) if name == 'portaudio' else original(name)
            )
        try:
            return importlib.import_module('sounddevice')
        finally:
            ctypes.util.find_library = original
