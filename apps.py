import os
import re
import glob
import shlex
import shutil
import subprocess

from utils import normalize_text


def open_command(command):
    """Start a detached process without blocking Jarvis or inheriting its terminal. Pass an
    argument list rather than a shell command string to avoid shell interpretation.
    """

    try:

        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )

        return True

    except Exception:

        return False


# Standard Linux .desktop shortcut directories, covering native,
# Flatpak, and Snap installations.
DIRECTORIES_DESKTOP_ENTRIES = [
    "/usr/share/applications",
    "/usr/local/share/applications",
    os.path.expanduser("~/.local/share/applications"),
    "/var/lib/snapd/desktop/applications",
    "/var/lib/flatpak/exports/share/applications",
    os.path.expanduser(
        "~/.local/share/flatpak/exports/share/applications"
    ),
]

# Common aliases that differ from the actual executable name.
ALIASES_APPLICATIONS = {
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "chrome": "google-chrome",
    "google chrome": "google-chrome",
    "navegador": "firefox",
    "gerenciador de arquivos": "nautilus",
    "arquivos": "nautilus",
    "calculadora": "gnome-calculator",
    "file manager": "dolphin",
    "files": "dolphin",
    "web browser": "firefox",
    "browser": "firefox",
    "terminal": "konsole",
    "calculator": "kcalc",
}


def _list_desktop_entries():

    entries = []

    for directory in DIRECTORIES_DESKTOP_ENTRIES:

        entries.extend(
            glob.glob(os.path.join(directory,"*.desktop"))
        )

    return entries


def _read_field_desktop(path,field):
    """Read a field such as Name or Exec from the [Desktop Entry] section of a .desktop file,
    ignoring localized variants such as Name[pt_BR].
    """

    try:

        with open(path,"r",encoding="utf-8",errors="ignore") as f:

            inside_main_section = False

            for line in f:

                line = line.strip()

                if line.startswith("["):
                    inside_main_section = (
                        line == "[Desktop Entry]"
                    )
                    continue

                if (
                    inside_main_section
                    and line.startswith(f"{field}=")
                ):
                    return line.split("=",1)[1].strip()

    except Exception:
        pass

    return None


def _resolve_command_desktop(exec_raw):
    """Convert a .desktop Exec value into an argument list and remove field codes (%u, %U,
    %f, %F, %c, %k, %i).
    """

    if not exec_raw:
        return None

    try:
        parts = shlex.split(exec_raw)
    except ValueError:
        parts = exec_raw.split()

    parts = [
        p for p in parts
        if not re.fullmatch(r"%[a-zA-Z]",p)
    ]

    return parts or None


def tool_open_application(name=""):
    """Open an installed application by name. Try its binary on PATH, then look for a
    .desktop shortcut whose Name matches the request (including Flatpak and Snap).
    """

    if not name or not name.strip():

        return {
            "success": False,
            "error": "No application name was given."
        }

    name_normalized = normalize_text(name)

    binary_candidates = [
        ALIASES_APPLICATIONS.get(name_normalized,name_normalized),
        name_normalized.replace(" ",""),
        name_normalized.replace(" ","-"),
    ]

    for candidate in binary_candidates:

        path_bin = shutil.which(candidate)

        if not path_bin:
            continue

        if open_command([path_bin]):
            return {
                "success": True,
                "metodo": "binario_no_path",
                "command": path_bin
            }

        return {
            "success": False,
            "error": f"I found the binary \"{path_bin}\" but "
                    f"failed to start it."
        }

    matching_shortcut = None

    for path_desktop in _list_desktop_entries():

        name_app = _read_field_desktop(path_desktop,"Name")

        if not name_app:
            continue

        name_app_normalized = normalize_text(name_app)

        if name_app_normalized == name_normalized:
            matching_shortcut = path_desktop
            break

        if (
            not matching_shortcut
            and name_normalized in name_app_normalized
        ):
            matching_shortcut = path_desktop

    if matching_shortcut:

        command = _resolve_command_desktop(
            _read_field_desktop(matching_shortcut,"Exec")
        )

        if command and open_command(command):

            return {
                "success": True,
                "metodo": "atalho_desktop",
                "command": " ".join(command)
            }

    return {
        "success": False,
        "error": f"I couldn't find \"{name}\" installed, neither as a "
                f"binary in the PATH nor as an application shortcut."
    }