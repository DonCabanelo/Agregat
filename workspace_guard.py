"""Review agent changes using authenticated manifests and checked file paths."""

import contextlib
import difflib
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import stat
import tempfile

EXCLUDED = {
    '.git',
    '.venv',
    'venv',
    '.tools',
    'node_modules',
    '__pycache__',
    '.pytest_cache',
    '.mypy_cache',
    '.ruff_cache',
    '.idea',
    '.vscode',
    'dist',
    'build',
    '.next',
    '.cache',
    '.ssh',
    '.aws',
    '.gnupg',
    '.kube',
    '.config',
    '.azure',
    '.terraform',
    '.git-credentials',
    '.netrc',
    '.npmrc',
    '.pypirc',
    '.docker',
    '.gcloud',
}
MAX_FILE = 128 * 1024 * 1024
MAX_TREE = 2 * 1024 * 1024 * 1024


def allowed(name):
    name = name.lower()
    return (
        name not in EXCLUDED
        and not name.startswith('.env')
        and name
        not in {
            'credentials.json',
            'secrets.json',
            'id_rsa',
            'id_ed25519',
            'id_ecdsa',
            'id_dsa',
            'auth.json',
            'token.json',
        }
        and not name.endswith(('.pem', '.key', '.p12', '.pfx', '.pyc'))
    )


def is_redirect(path):
    try:
        info = path.lstat()
        return stat.S_ISLNK(info.st_mode) or bool(
            getattr(info, 'st_file_attributes', 0)
            & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
        )
    except FileNotFoundError:
        return False


def reserved_name(part):
    stem = part.split('.')[0].upper()
    return stem in {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'} or (
        len(stem) == 4 and stem[:3] in {'COM', 'LPT'} and stem[3] in '123456789¹²³'
    )


def safe_path(root, relative):
    rel = Path(relative)
    if (
        rel.anchor
        or not rel.parts
        or any(
            p in {'.', '..'}
            or not allowed(p)
            or ':' in p
            or reserved_name(p)
            or p.rstrip(' .') != p
            for p in rel.parts
        )
    ):
        raise ValueError(f'Недопустимый путь: {relative}')
    path = Path(root)
    if is_redirect(path):
        raise ValueError(f'Недопустимая папка: {path}')
    for part in rel.parts:
        path /= part
        if is_redirect(path):
            raise ValueError(f'Ссылка запрещена: {relative}')
    return path


@contextlib.contextmanager
def parent_fd(root, relative, create=False):
    """Anchor traversal to directory descriptors on POSIX; reject redirects elsewhere."""
    target = safe_path(root, relative)
    if os.name != 'posix':
        if create:
            target.parent.mkdir(parents=True, exist_ok=True)
        safe_path(root, relative)
        yield None, target.name, target.parent
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        parts = Path(relative).parts
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd, parts[-1], target.parent
    finally:
        os.close(fd)


def open_read(root, relative):
    with parent_fd(root, relative) as (fd, name, parent):
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        file_fd = os.open(
            name if fd is not None else parent / name,
            flags,
            **({'dir_fd': fd} if fd is not None else {}),
        )
    info = os.fstat(file_fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
        os.close(file_fd)
        raise ValueError(f'Недопустимый или слишком большой файл: {relative}')
    return os.fdopen(file_fd, 'rb')


def file_hash(root, relative):
    h = hashlib.sha256()
    size = 0
    with open_read(root, relative) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            size += len(chunk)
            if size > MAX_FILE:
                raise ValueError(f'Файл слишком большой: {relative}')
            h.update(chunk)
    return h.hexdigest()


def copy_file(src_root, src_name, dst_root, dst_name, expected=None):
    with open_read(src_root, src_name) as source:
        mode = os.fstat(source.fileno()).st_mode & 0o777
        with parent_fd(dst_root, dst_name, create=True) as (fd, name, parent):
            tmp = '.agregat-' + secrets.token_hex(16)
            location = tmp if fd is not None else parent / tmp
            kw = {'dir_fd': fd} if fd is not None else {}
            out_fd = os.open(
                location,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0),
                0o600,
                **kw,
            )
            try:
                h, size = hashlib.sha256(), 0
                with os.fdopen(out_fd, 'wb') as out:
                    for chunk in iter(lambda: source.read(1024 * 1024), b''):
                        size += len(chunk)
                        if size > MAX_FILE:
                            raise ValueError(f'Файл слишком большой: {src_name}')
                        out.write(chunk)
                        h.update(chunk)
                    if os.name == 'posix':
                        os.fchmod(out.fileno(), mode)
                if expected is not None and h.hexdigest() != expected:
                    raise ValueError(f'Файл изменился после проверки: {src_name}')
                if fd is None:
                    safe_path(dst_root, dst_name)
                    os.replace(parent / tmp, parent / name)
                else:
                    os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
            finally:
                try:
                    os.unlink(location, **kw)
                except FileNotFoundError:
                    pass


def files(root, excluded_root=None):
    root = Path(root)
    if is_redirect(root):
        raise ValueError('Рабочая папка содержит ссылку')
    result, total = {}, 0
    for folder, dirs, names in os.walk(root, followlinks=False):
        base = Path(folder)
        dirs[:] = [
            n
            for n in dirs
            if allowed(n)
            and not is_redirect(base / n)
            and (excluded_root is None or (base / n).resolve() != excluded_root)
        ]
        for name in names:
            path = base / name
            if allowed(name) and not is_redirect(path) and path.is_file():
                relative = path.relative_to(root).as_posix()
                total += path.stat().st_size
                if total > MAX_TREE:
                    raise ValueError('Рабочая копия превышает 2 ГБ')
                result[relative] = file_hash(root, relative)
    return result


def key_for(run, create=False):
    run = Path(run)
    if run.parent.name != 'runs' or not run.name.startswith('run-') or is_redirect(run):
        raise ValueError('Недопустимая папка запуска')
    path = run.parent.parent / 'manifest.key'
    if create:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(secrets.token_bytes(32))
    if is_redirect(path):
        raise ValueError('Недопустимый ключ')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(fd, 'rb') as stream:
        key = stream.read(33)
    if len(key) != 32:
        raise ValueError('Повреждён ключ проверки')
    return key


def canonical(info):
    return json.dumps(info, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def write_manifest(run, info):
    signature = hmac.new(key_for(run), canonical(info), hashlib.sha256).hexdigest()
    data = canonical({'payload': info, 'signature': signature})
    fd, tmp = tempfile.mkstemp(dir=run)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(tmp, run / 'manifest.json')
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def manifest(run):
    path = Path(run) / 'manifest.json'
    if is_redirect(path):
        raise ValueError('Недопустимый файл проверки')
    with path.open('rb') as stream:
        raw = stream.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        raise ValueError('Слишком большой файл проверки')
    try:
        envelope = json.loads(raw)
        info = envelope['payload']
        expected = hmac.new(key_for(run), canonical(info), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, envelope['signature']):
            raise ValueError('Подпись файла проверки недействительна')
        return info
    except (KeyError, TypeError) as exc:
        raise ValueError('Неверный формат файла проверки') from exc


def bound_manifest(run, project):
    info = manifest(run)
    if Path(info['project']).resolve() != Path(project).resolve():
        raise ValueError('Запуск относится к другому проекту')
    return info


def create_run(project, data):
    project, data = Path(project).resolve(), Path(data).resolve()
    if (project == data or data in project.parents) and project != data / 'system-workspace':
        raise ValueError('Выбери папку проекта вне хранилища агрегатора')
    runs = data / 'runs'
    runs.mkdir(mode=0o700, parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='run-', dir=runs))
    key_for(run, create=True)
    work = run / 'workspace'
    work.mkdir(mode=0o700)
    baseline = files(project, data)
    for name, expected in baseline.items():
        copy_file(project, name, work, name, expected)
    write_manifest(run, {'project': str(project), 'baseline': baseline, 'state': 'running'})
    return run


def mark_state(run, state):
    info = manifest(run)
    info['state'] = state
    write_manifest(run, info)


def changes(run):
    baseline = manifest(run)['baseline']
    current = files(Path(run) / 'workspace')
    return {
        name: ('new' if name not in baseline else 'deleted' if name not in current else 'modified')
        for name in sorted(baseline.keys() | current.keys())
        if baseline.get(name) != current.get(name)
    }


def review_text(root, name, expected=None):
    with open_read(root, name) as stream:
        data = stream.read(256_001)
    if len(data) > 256_000 or b'\0' in data or data.count(b'\n') > 4000:
        raise ValueError(f'Файл слишком большой или двоичный: {name}. Проверьте вручную.')
    if expected is not None and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'Предложение изменилось после открытия: {name}')
    try:
        return data.decode('utf-8').splitlines(keepends=True)
    except UnicodeDecodeError as exc:
        raise ValueError(f'Файл не в UTF-8: {name}') from exc


def diff_text(run, name, project, reviewed):
    bound_manifest(run, project)
    try:
        original = review_text(project, name)
    except FileNotFoundError:
        original = []
    try:
        proposed = review_text(Path(run) / 'workspace', name, reviewed.get(name))
    except FileNotFoundError:
        proposed = []
    return ''.join(
        difflib.unified_diff(original, proposed, fromfile='Проект', tofile='Предложение')
    )


def apply_changes(run, names, project, reviewed):
    info = bound_manifest(run, project)
    available = changes(run)
    work = Path(run) / 'workspace'
    backups = Path(run) / 'backups'
    backups.mkdir(mode=0o700, exist_ok=True)
    for name in names:
        if available.get(name) not in {'new', 'modified'} or name not in reviewed:
            raise ValueError(f'Нельзя применить: {name}')
        review_text(work, name, reviewed[name])
        if file_hash(work, name) != reviewed[name]:
            raise ValueError(f'Предложение изменилось после проверки: {name}')
        target = safe_path(project, name)
        if target.is_file():
            review_text(project, name)
        actual = file_hash(project, name) if target.is_file() else None
        if (target.exists() and not target.is_file()) or actual != info['baseline'].get(name):
            raise ValueError(f'Файл проекта изменился: {name}')
    for name in names:
        target = safe_path(project, name)
        actual = file_hash(project, name) if target.is_file() else None
        if actual != info['baseline'].get(name):
            raise ValueError(f'Файл проекта изменился: {name}')
        if actual is not None:
            copy_file(project, name, backups, name, actual)
        copy_file(work, name, project, name, reviewed[name])
        info.setdefault('applied', {})[name] = reviewed[name]
        info['state'] = 'applied'
        write_manifest(run, info)


def rollback(run, project):
    info = bound_manifest(run, project)
    applied = info.get('applied', {})
    if info['state'] != 'applied' or not applied:
        raise ValueError('Нет применённых изменений для отката')
    backups = Path(run) / 'backups'
    saved = Path(run) / 'rollback_saved'
    saved.mkdir(mode=0o700, exist_ok=True)
    for name, expected in applied.items():
        if file_hash(project, name) != expected:
            raise ValueError(f'Файл изменился после применения: {name}')
        if name in info['baseline'] and file_hash(backups, name) != info['baseline'][name]:
            raise ValueError(f'Резервная копия повреждена: {name}')
    for name, expected in applied.items():
        copy_file(project, name, saved, name, expected)
        if name in info['baseline']:
            copy_file(backups, name, project, name, info['baseline'][name])
        else:
            with parent_fd(project, name) as (fd, leaf, parent):
                os.unlink(
                    leaf if fd is not None else parent / leaf,
                    **({'dir_fd': fd} if fd is not None else {}),
                )
    mark_state(run, 'rolled_back')
