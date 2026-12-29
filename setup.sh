#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if [[ "${1:-}" == "--desktop" ]]; then
    .venv/bin/python install_desktop.py
fi
echo "Готово. Запуск через bash launch.sh"
