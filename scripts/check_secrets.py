"""Scan repository files for common credential formats without printing values."""

import re
import subprocess
from pathlib import Path

PATTERNS = [
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'),
    re.compile(rb'\bgh[pousr]_[A-Za-z0-9]{30,}\b'),
    re.compile(rb'\bgithub_pat_[A-Za-z0-9_]{40,}\b'),
    re.compile(rb'\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{32,}\b'),
    re.compile(rb'\bAKIA[0-9A-Z]{16}\b'),
    re.compile(rb'\bAIza[0-9A-Za-z_-]{35}\b'),
]


def main():
    result = subprocess.run(
        ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
        check=True,
        capture_output=True,
    )
    paths = sorted(set(result.stdout.split(b'\0')) - {b''})
    findings = []
    for raw in paths:
        path = Path(raw.decode('utf-8', errors='surrogateescape'))
        if path.is_symlink() or not path.is_file():
            continue
        if path.stat().st_size > 10 * 1024 * 1024:
            findings.append((path, 'file exceeds scan limit'))
            continue
        data = path.read_bytes()
        if any(pattern.search(data) for pattern in PATTERNS):
            findings.append((path, 'possible credential'))
    for path, reason in findings:
        print(f'{path}: {reason}')
    print(f'Scanned {len(paths)} files; {len(findings)} warnings.')
    return bool(findings)


if __name__ == '__main__':
    raise SystemExit(main())
