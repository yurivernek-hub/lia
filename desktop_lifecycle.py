"""Launch and supervise LIA in the user's graphical session."""

import fcntl
import os
import shlex
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from user_settings import PRIVATE_DIR, PROJECT, SETTINGS_FILE

UNIT = "lia.service"
LEGACY_PATTERN = "app-jarvisb@*.service"
SESSION_VARIABLES = ("WAYLAND_DISPLAY", "DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE")


def _xdg(name, default):
    return Path(os.environ.get(name) or Path.home() / default)


def _autostart_folder():
    return _xdg("XDG_CONFIG_HOME", ".config") / "autostart"


def _run(*arguments, timeout=2):
    try:
        return subprocess.run(arguments, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError("The desktop service manager did not respond.") from None


def _ctl(*arguments):
    return _run("systemctl", "--user", *arguments)


def _checked(*arguments):
    result = _ctl(*arguments)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not contact the user service manager.")


def _write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.flush()
            temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _quote(value, desktop=False):
    value = str(value)
    if any(char in value for char in "\r\n"):
        raise ValueError("Installation paths cannot contain line breaks.")
    value = value.replace("%", "%%")
    specials = '\\"$`' if desktop else '\\"'
    value = "".join("\\" + char if char in specials else char for char in value)
    if desktop:
        value = value.replace("\\", "\\\\")
    else:
        value = value.replace("$", "$$")
    return f'"{value}"'


def _entry(name, *arguments):
    command = " ".join(_quote(arg, desktop=True) for arg in (sys.executable, *arguments))
    return (f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\n"
            "Icon=preferences-system\nTerminal=false\nCategories=Utility;\n")


def set_autostart(enabled, *, reload=True):
    path = _autostart_folder() / "lia.desktop"
    if enabled:
        _write(path, _entry("LIA", PROJECT / "desktop_lifecycle.py", "autostart"))
    else:
        path.unlink(missing_ok=True)
    if reload:
        _checked("daemon-reload")


def autostart_enabled():
    return (_autostart_folder() / "lia.desktop").is_file()


def _legacy_entry():
    path = _autostart_folder() / "jarvisb.desktop"
    try:
        source = path.read_text(encoding="utf-8")
        if "[Desktop Entry]" not in source.splitlines():
            return None
        fields = dict(line.split("=", 1) for line in source.splitlines()
                      if "=" in line and not line.lstrip().startswith("#"))
        command = shlex.split(fields.get("Exec", ""))
        if fields.get("Name") != "Jarvis B" or len(command) != 1:
            return None
        launcher = Path(command[0])
        if not launcher.is_absolute() or launcher.name != "jarvisb-start":
            return None
        if "jarvisb.py" not in launcher.read_text(encoding="utf-8"):
            return None
        return path, source, fields
    except (OSError, ValueError):
        return None


def install_desktop():
    marker = PRIVATE_DIR / "desktop-installed"
    first_install = not marker.exists() and not SETTINGS_FILE.exists()
    PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = _xdg("XDG_CONFIG_HOME", ".config")
    apps = _xdg("XDG_DATA_HOME", ".local/share") / "applications"
    panel = PROJECT / "interface" / "settings_ui.py"
    executable = _quote(sys.executable)
    core = _quote(PROJECT / "jarvisb.py")
    directory = str(PROJECT).replace("%", "%%")
    unit = (
        "[Unit]\nDescription=LIA desktop assistant\nPartOf=graphical-session.target\n\n"
        "[Service]\nType=notify\nNotifyAccess=main\n"
        f"WorkingDirectory={directory}\nExecStart={executable} -u {core}\n"
        "TimeoutStartSec=180\nTimeoutStopSec=8\nKillSignal=SIGINT\nKillMode=mixed\n"
        "UMask=0077\n"
    )
    _write(config / "systemd" / "user" / UNIT, unit)
    _checked("daemon-reload")
    _write(apps / "liasense.desktop", _entry("LiaSense", panel, "--launch"))
    _write(apps / "lia-settings.desktop", _entry("LIA Settings", panel, "--startup"))

    legacy = _legacy_entry()
    if legacy:
        path, source, fields = legacy
        if fields.get("Hidden", "").lower() != "true":
            if fields.get("X-KDE-autostart-enabled", "").lower() != "false":
                set_autostart(True, reload=False)
            # Retain the old entry and executable. Hidden prevents the old
            # desktop entry from also starting the assistant on future logins.
            lines = [line for line in source.splitlines() if not line.startswith("Hidden=")]
            lines.insert(lines.index("[Desktop Entry]") + 1, "Hidden=true")
            _write(path, "\n".join(lines) + "\n")
            _checked("daemon-reload")

    if first_install and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        subprocess.Popen([sys.executable, str(panel), "--startup"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    _write(marker, "1\n", 0o600)


def running_legacy_unit():
    result = _ctl("list-units", "--type=service", "--state=active,activating,deactivating",
                  "--plain", "--no-legend", LEGACY_PATTERN)
    if result.returncode == 0:
        for line in result.stdout.splitlines():
            name = line.split()[0]
            if name.startswith("app-jarvisb@") and name.endswith(".service"):
                return name
    return None


def _unit_status(unit):
    result = _ctl("show", unit, "-p", "LoadState", "-p", "ActiveState", "-p", "StatusText", "-p", "Result")
    if result.returncode and not result.stdout:
        raise RuntimeError("The user service manager is unavailable.")
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def status():
    data = _unit_status(UNIT)
    state = data.get("ActiveState")
    unit = UNIT
    if state not in {"active", "activating", "deactivating"}:
        legacy = running_legacy_unit()
        if legacy:
            unit, data = legacy, _unit_status(legacy)
            state = data.get("ActiveState")
    label = {"active": "Running", "activating": "Starting", "deactivating": "Stopping", "failed": "Error"}.get(state, "Stopped")
    if state == "active" and data.get("StatusText") == "Listening for Hey, Lia":
        label = "Listening"
    detail = data.get("StatusText") or ""
    if state == "failed":
        detail = f"Startup failed ({data.get('Result', 'unknown error')}). View logs for details."
    if unit == UNIT and data.get("LoadState") == "not-found":
        detail = "Run install.sh to register the LIA service."
    return label, detail, unit


def start():
    label, _, _ = status()
    if label in {"Listening", "Running", "Starting"}:
        return False
    if label == "Stopping":
        raise RuntimeError("LIA is still stopping. Wait a moment and try again.")
    variables = [name for name in SESSION_VARIABLES if os.environ.get(name)]
    if os.environ.get("GROQ_API_KEY"):
        variables.append("GROQ_API_KEY")
    if variables:
        _checked("import-environment", *variables)
    _checked("start", "--no-block", UNIT)
    return True


def stop():
    label, _, unit = status()
    if label in {"Listening", "Running", "Starting"}:
        _checked("stop", "--no-block", unit)


def autostart():
    from groq_key import load_key_optional

    if load_key_optional("GROQ_API_KEY"):
        return start()

    # Do not fail silently on sign-in: explain the missing required
    # credential and let the user enter it in the normal UI.
    subprocess.Popen(
        [sys.executable, str(PROJECT / "interface" / "settings_ui.py"), "--launch"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return False


def logs():
    _, _, unit = status()
    result = _run("journalctl", "--user", "-u", unit, "-n", "70", "--no-pager",
                  "--output=cat", timeout=3)
    if result.stdout.strip() or unit == UNIT:
        return result.stdout.strip() or "No session logs are available."
    legacy_log = _xdg("XDG_STATE_HOME", ".local/state") / "jarvisb" / "autostart.log"
    if legacy_log.is_file():
        with legacy_log.open("rb") as stream:
            stream.seek(max(0, stream.seek(0, os.SEEK_END) - 16384))
            return stream.read().decode(errors="replace")
    return "No session logs are available."


def acquire_core_lock():
    runtime = _xdg("XDG_RUNTIME_DIR", ".cache") / "lia"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (runtime / "core.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("LIA is already running.") from None
    return lock


def notify_service(message):
    target = os.environ.get("NOTIFY_SOCKET")
    if target:
        address = "\0" + target[1:] if target.startswith("@") else target
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as connection:
                connection.settimeout(0.2)
                connection.sendto(message.encode(), address)
        except OSError:
            pass


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["install"]:
            install_desktop()
        elif sys.argv[1:] == ["autostart"]:
            autostart()
        else:
            raise RuntimeError("Expected install or autostart.")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"LIA: {error}", file=sys.stderr)
        sys.exit(1)
