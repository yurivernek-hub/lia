# System package selection for install.sh. This file is sourced by Bash.

lia_package_family() {
    # Prefer the actual distribution, then check its advertised parents.
    local candidate
    for candidate in "$@"; do
        case "$candidate" in
            arch|fedora|debian|ubuntu) printf '%s\n' "$candidate"; return ;;
        esac
    done
    return 1
}

lia_system_packages() {
    if [[ "${2:-kde}" == gnome ]]; then
        case "$1" in
            arch) printf '%s\n' gcc make pkgconf curl ca-certificates portaudio alsa-utils xcb-util-cursor playerctl libpulse ;;
            fedora)
                printf '%s\n' gcc make pkgconf-pkg-config ca-certificates portaudio-devel alsa-utils xcb-util-cursor playerctl pulseaudio-utils
                if ! command -v curl >/dev/null; then printf '%s\n' curl; fi
                ;;
            debian|ubuntu)
                printf '%s\n' build-essential pkg-config curl ca-certificates portaudio19-dev alsa-utils libxcb-cursor0 playerctl pulseaudio-utils
                ;;
            *) return 1 ;;
        esac
        return
    fi
    case "$1" in
        arch)
            printf '%s\n' \
                gcc make pkgconf cmake curl ca-certificates portaudio alsa-utils \
                qt6-base qt6-declarative qt6-wayland layer-shell-qt dbus kconfig akonadi-calendar-tools playerctl libpulse
            ;;
        fedora)
            printf '%s\n' \
                gcc gcc-c++ make pkgconf-pkg-config cmake ca-certificates portaudio-devel alsa-utils \
                qt6-qtbase-devel qt6-qtdeclarative-devel qt6-qtwayland-devel layer-shell-qt layer-shell-qt-devel \
                dbus-tools kf6-kconfig akonadi-calendar-tools playerctl pulseaudio-utils
            # Fedora's curl-minimal also supplies the curl command.
            if ! command -v curl >/dev/null; then
                printf '%s\n' curl
            fi
            ;;
        debian|ubuntu)
            # Debian 13 and Ubuntu 26.04 use the same names for these packages.
            printf '%s\n' \
                build-essential pkg-config cmake curl ca-certificates portaudio19-dev alsa-utils \
                qt6-base-dev qt6-declarative-dev qt6-wayland-dev qt6-wayland \
                layer-shell-qt liblayershellqtinterface-dev \
                qml6-module-qtqml-models qml6-module-qtqml-workerscript qml6-module-qtquick qml6-module-qtquick-window \
                dbus-bin libkf6config-bin konsolekalendar playerctl pulseaudio-utils
            ;;
        *) return 1 ;;
    esac
}

lia_install_system_packages() {
    local family="$1"
    local -a packages
    mapfile -t packages < <(lia_system_packages "$family" "${2:-kde}")
    case "$family" in
        arch)
            # Refreshing the database on Arch requires a full upgrade.
            sudo pacman -Syu --needed "${packages[@]}"
            ;;
        fedora)
            sudo dnf install "${packages[@]}"
            ;;
        debian|ubuntu)
            # APT returns failure if any configured source is broken, even
            # when the distribution's own indexes updated successfully. Do
            # not let unrelated PPAs block LIA; apt-get install below still
            # validates package signatures and reports missing packages.
            if ! sudo apt-get update; then
                printf '[!] Some APT sources failed to update. Continuing with available package indexes; required packages must still be available and verified.\n' >&2
            fi
            sudo apt-get install "${packages[@]}"
            ;;
        *) return 1 ;;
    esac
}
