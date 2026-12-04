"""KDE Plasma integration on native Wayland without XWayland.

KWin controls window position and stacking on Wayland. ensure_rule() creates or updates
the jarvisb rule for a centered, borderless, always-on-top window outside the taskbar that
does not steal focus. load_script() loads a KWin script to position the panel near the top
and centered horizontally on the monitor under the cursor. If the script fails, the
centered window rule applies.
"""

import os
import re
import shutil
import subprocess

GROUP = "jarvisb"
TITLE_WINDOW = "Jarvis"


def _in_kde():

    return "KDE" in os.environ.get("XDG_CURRENT_DESKTOP","").upper()


_LAST_ERROR = ""


def _run(arguments):

    global _LAST_ERROR

    try:

        output = subprocess.run(
            arguments,
            capture_output=True,
            text=True,
            timeout=5
        )

        _LAST_ERROR = output.stderr.strip()

        return output.stdout.strip()

    except Exception as e:

        _LAST_ERROR = str(e)

        return ""


RULE_VERSION = "3"

GROUP_ENVIRONMENT = "jarvisb-ambiente"


def ensure_rule():
    """Create or update the window rules and return True when they are in effect."""

    if not _in_kde():
        return False

    write = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
    read = shutil.which("kreadconfig6") or shutil.which("kreadconfig5")

    if not write or not read:
        return False

    def read_key(group,key):
        return _run([read,"--file","kwinrulesrc","--group",group,"--key",key])

    def write_key(group,key,value):
        _run([write,"--file","kwinrulesrc","--group",group,"--key",key,value])

    rules = [
        r for r in read_key("General","rules").split(",") if r
    ]

    if (
        GROUP in rules
        and GROUP_ENVIRONMENT in rules
        and read_key(GROUP,"versao") == RULE_VERSION
    ):
        return True

    # Code 2 = "Force", 1 = "Do not affect" in the KWin window rule.
    # PANEL: "always on top" and "no focus" are NOT forced (the
    # panel receives clicks/keyboard input and moves behind when you click another
    # window; the KWin script handles that).
    panel = {
        "versao": RULE_VERSION,
        "Description": "Jarvis B - painel",
        "title": TITLE_WINDOW,
        "titlematch": "1",
        "placement": "Centered",
        "placementrule": "2",
        "positionrule": "1",
        "aboverule": "1",
        "acceptfocusrule": "1",
        "noborder": "true",
        "noborderrule": "2",
        "skiptaskbar": "true",
        "skiptaskbarrule": "2",
        "skippager": "true",
        "skippagerrule": "2",
        "skipswitcher": "true",
        "skipswitcherrule": "2",
    }

    # ENVIRONMENT: below everything, borderless, excluded from the taskbar, no
    # focus ("Jarvis Ambient ..." = title that STARTS this way -> substring).
    environment = {
        "Description": "Jarvis B - ambiente (desktop)",
        "title": "Jarvis Ambient",
        "titlematch": "2",
        "below": "true",
        "belowrule": "2",
        "noborder": "true",
        "noborderrule": "2",
        "skiptaskbar": "true",
        "skiptaskbarrule": "2",
        "skippager": "true",
        "skippagerrule": "2",
        "skipswitcher": "true",
        "skipswitcherrule": "2",
        "acceptfocus": "false",
        "acceptfocusrule": "2",
    }

    for group,configuration in ((GROUP,panel),(GROUP_ENVIRONMENT,environment)):

        for key,value in configuration.items():
            write_key(group,key,value)

    # Keys from older versions of the panel rule.
    for obsolete in ("position","above","acceptfocus"):
        _run([
            write,"--file","kwinrulesrc","--group",GROUP,
            "--key",obsolete,"--delete"
        ])

    changed = False

    for group in (GROUP,GROUP_ENVIRONMENT):

        if group not in rules:
            rules.append(group)
            changed = True

    if changed:

        write_key("General","rules",",".join(rules))
        write_key("General","count",str(len(rules)))

    _run([
        "dbus-send","--session","--type=method_call",
        "--dest=org.kde.KWin","/KWin","org.kde.KWin.reconfigure"
    ])

    return True


def load_script(path_js):
    """Load or reload the positioning script and return success and details."""

    if not _in_kde():
        return False,"não é KDE"

    if not os.path.isfile(path_js):
        return False,f"arquivo não encontrado: {path_js}"

    dbus = shutil.which("dbus-send")

    if not dbus:
        return False,"dbus-send não encontrado"

    base = [dbus,"--session","--print-reply","--dest=org.kde.KWin"]

    _run(base + [
        "/Scripting","org.kde.kwin.Scripting.unloadScript",
        f"string:{GROUP}"
    ])

    output = _run(base + [
        "/Scripting","org.kde.kwin.Scripting.loadScript",
        f"string:{path_js}",f"string:{GROUP}"
    ])

    match = re.search(r"int32\s+(-?\d+)",output)

    if not match or int(match.group(1)) < 0:
        return False,f"loadScript falhou: {output or _LAST_ERROR}"

    number = match.group(1)

    for obj in (f"/Scripting/Script{number}",f"/{number}"):

        return_value = _run(base + [obj,"org.kde.kwin.Script.run"])

        if "method return" in return_value:
            return True,""

    return False,f"run falhou: {_LAST_ERROR}"


def log_script(how_many=8):
    """Latest script messages. KWin sends print() output to the journal."""

    journalctl = shutil.which("journalctl")

    if not journalctl:
        return []

    for scope in (["--user"],[]):

        output = _run(
            [journalctl] + scope + [
                "-b","-r","-n",str(how_many),"-g","jarvisb:",
                "--no-pager","-o","cat"
            ]
        )

        if output:
            return list(reversed(output.splitlines()))

    return []


if __name__ == "__main__":

    # Quick diagnostics:  python3 kde.py
    path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "kwin_center.js"
    )

    print("KDE:",_in_kde(),"| regra:",ensure_rule())
    print("script:",load_script(path))
    print("log:",*log_script(),sep="\n  ")