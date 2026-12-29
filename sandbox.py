"""Linux filesystem isolation. Network remains available for model APIs."""

import os
import subprocess
from functools import lru_cache
import platform
import hashlib
import tempfile
from pathlib import Path
import shutil


@lru_cache(maxsize=1)
def available():
    binary = shutil.which('bwrap')
    if os.name != 'posix' or not Path('/proc/sys/kernel').exists() or not binary:
        return False
    try:
        result = subprocess.run(
            [binary, '--unshare-user', '--ro-bind', '/', '/', '--', '/bin/true'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def native_cli(path):
    path = Path(path).resolve()
    with path.open('rb') as stream:
        if stream.read(4) == b'\x7fELF':
            return path
    # npm's Codex launcher delegates to an architecture-specific native binary.
    if path.name == 'codex.js':
        modules = path.parent.parent.parent.parent
        arch = {'x86_64': 'x64', 'aarch64': 'arm64'}.get(platform.machine().lower())
        candidates = (
            sorted(modules.glob(f'@openai/codex-linux-{arch}/vendor/*/bin/codex')) if arch else []
        )
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    raise ValueError('Не найден нативный CLI для песочницы. Установите официальный бинарный CLI.')


def seed_home(provider, data):
    paths = {
        'Codex': ['.codex/auth.json'],
        'Google': ['.gemini/oauth_creds.json', '.gemini/google_accounts.json'],
        'Kiro': ['.kiro/identities', '.local/share/kiro-cli/data.sqlite3'],
    }[provider]
    sources = [
        Path.home() / p
        for p in paths
        if (Path.home() / p).exists() and not (Path.home() / p).is_symlink()
    ]
    if not sources:
        raise ValueError('Нет файлов входа для песочницы. Сначала войдите в аккаунт CLI.')
    fingerprint = hashlib.sha256()
    for source in sources:
        entries = [source]
        if source.is_dir():
            for folder, dirs, files in os.walk(source, followlinks=False):
                dirs[:] = [d for d in dirs if not (Path(folder) / d).is_symlink()]
                entries.extend(Path(folder) / f for f in files)
        for entry in sorted(entries):
            if entry.is_symlink():
                continue
            info = entry.stat()
            fingerprint.update(str((entry, info.st_size, info.st_mtime_ns)).encode())
    base = Path(data) / 'sandbox-homes'
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    home = base / (provider.lower() + '-' + fingerprint.hexdigest()[:20])
    if home.is_symlink():
        raise ValueError('Недопустимая папка песочницы.')
    if home.is_dir():
        return home
    staging = Path(tempfile.mkdtemp(prefix='seed-', dir=base))
    try:
        for source in sources:
            dest = staging / source.relative_to(Path.home())
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(
                    source,
                    dest,
                    ignore=lambda folder, names: [
                        n for n in names if (Path(folder) / n).is_symlink()
                    ],
                )
            else:
                shutil.copy2(source, dest)
                dest.chmod(0o600)
        try:
            staging.rename(home)
        except FileExistsError:
            pass
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return home


def command(args, provider, data, workspace):
    if not available():
        raise ValueError('Bubblewrap недоступен.')
    binary = native_cli(args[0])
    home = seed_home(provider, data)
    cmd = [
        shutil.which('bwrap'),
        '--unshare-all',
        '--share-net',
        '--die-with-parent',
        '--new-session',
        '--clearenv',
        '--ro-bind',
        '/usr',
        '/usr',
        '--symlink',
        'usr/bin',
        '/bin',
        '--symlink',
        'usr/lib',
        '/lib',
        '--symlink',
        'usr/lib64',
        '/lib64',
        '--proc',
        '/proc',
        '--dev',
        '/dev',
        '--tmpfs',
        '/tmp',
        '--dir',
        '/etc',
        '--dir',
        '/home',
        '--bind',
        str(home),
        '/home/agent',
        '--bind',
        str(workspace),
        '/workspace',
        '--dir',
        '/opt/agent',
        '--ro-bind',
        str(binary),
        '/opt/agent/cli',
    ]
    for path in (
        '/etc/resolv.conf',
        '/etc/hosts',
        '/etc/nsswitch.conf',
        '/etc/passwd',
        '/etc/group',
        '/etc/ld.so.cache',
        '/etc/ssl/certs',
        '/etc/ssl/openssl.cnf',
    ):
        cmd += ['--ro-bind-try', path, path]
    for key, value in {
        'HOME': '/home/agent',
        'PATH': '/usr/bin:/bin',
        'USER': 'agent',
        'LANG': 'C.UTF-8',
        'TMPDIR': '/tmp',
    }.items():
        cmd += ['--setenv', key, value]
    for key in ('HTTPS_PROXY', 'HTTP_PROXY', 'NO_PROXY', 'https_proxy', 'http_proxy', 'no_proxy'):
        if key in os.environ:
            cmd += ['--setenv', key, os.environ[key]]
    return [*cmd, '--chdir', '/workspace', '--', '/opt/agent/cli', *args[1:]]
