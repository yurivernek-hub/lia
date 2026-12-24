#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
root="$(pwd -P)"

skip_system=false
desktop=kde
session="${XDG_CURRENT_DESKTOP:-}"
session=":${session^^}:"
if [[ "$session" == *:GNOME:* && "$session" != *:KDE:* ]]; then
    desktop=gnome
fi
for arg in "$@"; do
    case "$arg" in
        --skip-system) skip_system=true ;;
        --help|-h)
            printf 'Usage: ./install.sh [--skip-system]\n'
            printf '  --skip-system  Skip OS packages when the system dependencies are already installed.\n'
            exit 0
            ;;
        *) printf 'Unknown option: %s\n' "$arg" >&2; exit 2 ;;
    esac
done

if [[ "$(uname -s)" != Linux || "$(uname -m)" != x86_64 ]]; then
    printf 'This installer supports x86-64 Linux. Use KDE Plasma 6 or GNOME Shell 49–51 on Wayland.\n' >&2
    exit 1
fi
if (( EUID == 0 )); then
    printf 'Run ./install.sh as your normal user. It will request sudo for system packages.\n' >&2
    exit 1
fi
trap 'printf "\nInstallation failed. Fix the error above and run ./install.sh again.\n" >&2' ERR

if ! "$skip_system"; then
    source "$root/packaging/system-packages.sh"
    os_release=/etc/os-release
    if [[ ! -r "$os_release" ]]; then
        os_release=/usr/lib/os-release
    fi
    if [[ ! -r "$os_release" ]]; then
        printf 'Could not detect the Linux distribution. See README.md for system requirements.\n' >&2
        exit 1
    fi
    source "$os_release"
    read -r -a parents <<< "${ID_LIKE:-}"
    if ! family="$(lia_package_family "${ID:-}" "${parents[@]}")"; then
        printf 'No automatic package list for %s. See README.md for system requirements.\n' "${PRETTY_NAME:-your distribution}" >&2
        exit 1
    fi
    printf 'Installing system packages for %s (%s package list)…\n' "${PRETTY_NAME:-$family}" "$family"
    lia_install_system_packages "$family" "$desktop"
fi

commands=(curl pkg-config aplay systemctl)
if [[ "$desktop" == kde ]]; then
    commands+=(cmake c++)
else
    commands+=(gnome-shell gnome-extensions gjs gcc)
fi
for command in "${commands[@]}"; do
    if ! command -v "$command" >/dev/null; then
        printf 'Missing system dependency: %s. Run ./install.sh without --skip-system.\n' "$command" >&2
        exit 1
    fi
done
if ! pkg-config --exists portaudio-2.0; then
    printf 'PortAudio development files are missing. Run ./install.sh without --skip-system.\n' >&2
    exit 1
fi

uv_bin="$(command -v uv || true)"
if [[ -z "$uv_bin" && -x "${XDG_BIN_HOME:-$HOME/.local/bin}/uv" ]]; then
    uv_bin="${XDG_BIN_HOME:-$HOME/.local/bin}/uv"
fi
if [[ -z "$uv_bin" ]]; then
    printf 'Installing uv to download and manage Python 3.11…\n'
    installer="$(mktemp)"
    trap 'rm -f -- "$installer"' EXIT
    curl --fail --location --silent --show-error --retry 3 --proto '=https' \
        --output "$installer" https://astral.sh/uv/0.12.0/install.sh
    UV_NO_MODIFY_PATH=1 UV_INSTALL_DIR="$HOME/.local/bin" bash "$installer"
    uv_bin="$HOME/.local/bin/uv"
fi

printf 'Preparing Python 3.11 and installing Python packages…\n'
if [[ ! -x .venv/bin/python ]]; then
    "$uv_bin" venv --python 3.11 .venv
elif ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 11))'; then
    printf 'The existing .venv uses a different Python. Move it aside and run ./install.sh again.\n' >&2
    exit 1
fi
"$uv_bin" pip install --python "$root/.venv/bin/python" -r requirements.txt

printf 'Installing and checking the audio models…\n'
.venv/bin/python voice_assets.py

if [[ "$desktop" == gnome ]]; then
    bash gnome/install-extension.sh
else
    printf 'Building the Qt desktop background…\n'
    cmake -S background -B background/build -DCMAKE_BUILD_TYPE=Release
    cmake --build background/build --parallel 2
    cmake -S interface/island -B interface/island/build -DCMAKE_BUILD_TYPE=Release
    cmake --build interface/island/build --parallel 2
fi

printf 'Registering LIA and the desktop shortcuts…\n'
.venv/bin/python desktop_lifecycle.py install
printf '\nLIA is ready. Open LiaSense or LIA Settings from the application menu.\n'
