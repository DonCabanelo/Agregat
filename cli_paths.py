"""Resolve CLI paths for Linux and Windows."""

import os
from pathlib import Path
import platform
import shutil

BASE = Path(__file__).resolve().parent


def executable(name):
    override = os.environ.get('AGREGAT_' + name.upper().replace('-', '_') + '_PATH')
    if override:
        path = Path(override).expanduser().absolute()
        if os.name == 'nt' and path.suffix.lower() != '.exe':
            return None
        return str(path) if path.is_file() else None
    if os.name == 'nt':
        local = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
        roaming = Path(os.environ.get('APPDATA', Path.home() / 'AppData/Roaming'))
        candidates = [
            local / 'agy/bin' / (name + '.exe'),
            local / 'Programs' / name / (name + '.exe'),
            Path.home() / '.local/bin' / (name + '.exe'),
        ]
        if name == 'codex':
            arm = platform.machine().lower() in ('arm64', 'aarch64')
            arch, triple = ('arm64', 'aarch64') if arm else ('x64', 'x86_64')
            for base in (roaming / 'npm/node_modules', BASE / '.tools/node_modules'):
                candidates.append(
                    base
                    / ('@openai/codex-win32-' + arch)
                    / 'vendor'
                    / (triple + '-pc-windows-msvc')
                    / 'bin/codex.exe'
                )
        found = shutil.which(name + '.exe')
    else:
        candidates = [BASE / '.tools/node_modules/.bin' / name, Path.home() / '.local/bin' / name]
        found = shutil.which(name)
    if found:
        candidates.insert(0, Path(found))
    return next((str(p.absolute()) for p in candidates if p.is_file()), None)
