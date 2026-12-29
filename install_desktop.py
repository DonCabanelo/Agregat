"""Install the Agregat launcher and icon for the current Linux user."""

from pathlib import Path
import ast
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share'))
APPLICATIONS = DATA / 'applications'
ICONS = DATA / 'icons/hicolor/scalable/apps'


def desktop_argument(value):
    # Desktop Entry Exec uses double quotes and percent field codes.
    value = (
        str(value)
        .replace('\\', '\\\\')
        .replace('"', '\\"')
        .replace('`', '\\`')
        .replace('$', '\\$')
        .replace('%', '%%')
    )
    return '"' + value + '"'


def main():
    APPLICATIONS.mkdir(parents=True, exist_ok=True)
    ICONS.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / 'assets/agregat-ai.svg', ICONS / 'agregat-ai.svg')
    launcher = APPLICATIONS / 'agregat-ai.desktop'
    launcher.write_text(
        '[Desktop Entry]\n'
        'Type=Application\n'
        'Name=Agregat AI\n'
        'Comment=Агрегатор ИИ-агентов для работы с кодом\n'
        f'Exec=/usr/bin/bash {desktop_argument(ROOT / "launch.sh")}\n'
        'Icon=agregat-ai\n'
        'Terminal=false\n'
        'Categories=Development;IDE;\n'
        'StartupNotify=true\n'
        'StartupWMClass=agregat-ai\n',
        encoding='utf-8',
    )
    print(launcher)
    if shutil.which('gsettings') and 'GNOME' in os.environ.get('XDG_CURRENT_DESKTOP', '').upper():
        key = ['gsettings', 'get', 'org.gnome.shell', 'favorite-apps']
        current = subprocess.run(key, capture_output=True, text=True)
        try:
            favorites = ast.literal_eval(current.stdout.strip().removeprefix('@as '))
            if current.returncode == 0 and isinstance(favorites, list):
                if launcher.name not in favorites:
                    favorites.append(launcher.name)
                    subprocess.run(
                        ['gsettings', 'set', 'org.gnome.shell', 'favorite-apps', repr(favorites)],
                        check=True,
                    )
                print('Добавлено в избранное GNOME.')
                return
        except (ValueError, SyntaxError, subprocess.CalledProcessError):
            pass
    print('Ярлык установлен. При необходимости закрепите его в панели приложений.')


if __name__ == '__main__':
    main()
