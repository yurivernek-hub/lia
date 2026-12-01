"""Private settings and personal memory for this installation."""
import json
import os
import tempfile
from pathlib import Path

from memory_extraction import FIELDS

TONES = ("Warm and natural", "Direct and concise", "Formal and professional", "Relaxed and witty")
LEGACY_TONES = dict(zip(
    ("Acolhedora e natural", "Direta e objetiva", "Formal e profissional", "Descontraída e bem-humorada"),
    TONES,
))
ACCENT_COLORS = ("#67e8f9", "#c4b5fd", "#86efac")

PROJECT = Path(__file__).resolve().parent
PRIVATE_DIR = Path.home() / ".config" / "jarvisb"
SETTINGS_FILE = PRIVATE_DIR / "settings.json"
MEMORY_FILE = PRIVATE_DIR / "memories.json"
PROFILE_FILE = PRIVATE_DIR / "profile.json"


def write_private_json(path, data, *, create_only=False):
    """Publish complete owner-only files, including on concurrent first launch."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            if create_only:
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    pass
            else:
                os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def initialize_settings():
    PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    defaults = json.loads((PROJECT / "settings.example.json").read_text(encoding="utf-8"))
    if not SETTINGS_FILE.exists():
        write_private_json(SETTINGS_FILE, defaults, create_only=True)

    # Older releases stored personal data alongside the application. Prefer
    # the files used by the last release, and leave the originals intact.
    for target, prefix, empty in (
        (MEMORY_FILE, "memoria", []),
        (PROFILE_FILE, "perfil", {}),
    ):
        if target.exists():
            continue
        data = empty
        for suffix in ("jarvisb", "jarvis"):
            legacy = PROJECT / f"{prefix}_{suffix}.json"
            if legacy.is_file():
                data = json.loads(legacy.read_text(encoding="utf-8"))
                if not isinstance(data, type(empty)):
                    raise ValueError(f"Unexpected JSON format in {legacy}")
                break
        if target == MEMORY_FILE and not data:
            data = {"version": 2, "person": dict.fromkeys(sorted(FIELDS)), "memories": []}
        write_private_json(target, data, create_only=True)

    settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError(f"Expected a JSON object in {SETTINGS_FILE}")
    for key, default in defaults.items():
        value = settings.get(key, default)
        if not isinstance(value, str):
            raise ValueError(f"Expected text for {key} in {SETTINGS_FILE}")
        settings[key] = value.strip() or default
    settings["tone"] = LEGACY_TONES.get(settings["tone"], settings["tone"])
    return settings


EDITABLE_SETTINGS = {
    "name", "form_of_address", "agent_name", "tone", "detail_level",
    "humor_level", "initiative_level", "personality_notes", "memory_mode", "accent_color",
}


def save_settings(changes):
    """Validate the panel's values and preserve unrelated installation settings."""
    if not isinstance(changes, dict) or set(changes) - EDITABLE_SETTINGS:
        raise ValueError("Unknown settings fields.")
    for key, value in changes.items():
        if not isinstance(value, str) or len(value) > (2000 if key == "personality_notes" else 150):
            raise ValueError("Invalid value for " + key)
    for key in ("detail_level", "humor_level", "initiative_level"):
        if key in changes and (not changes[key].isdigit() or not 0 <= int(changes[key]) <= 100):
            raise ValueError("Invalid level for " + key)
    if changes.get("memory_mode", "auto") not in {"auto", "ask", "manual"}:
        raise ValueError("Invalid memory mode.")
    if changes.get("accent_color", "#67e8f9") not in ACCENT_COLORS:
        raise ValueError("Invalid accent color.")
    current = initialize_settings()
    current.update({key: value.strip() for key, value in changes.items()})
    current["agent_name"] = current.get("agent_name") or "Lia"
    write_private_json(SETTINGS_FILE, current)
    return current


def read_accent_color():
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ACCENT_COLORS[0]
    color = data.get("accent_color") if isinstance(data, dict) else None
    return color if color in ACCENT_COLORS else ACCENT_COLORS[0]


def personality_instruction(settings):
    return (
        "Be competent, truthful and respectful. Use the following user-selected style. "
        "Tone: " + settings.get("tone", TONES[0]) + ". "
        "On a scale from 0 to 100, response detail: " + settings.get("detail_level", "50")
        + "; humor: " + settings.get("humor_level", "50")
        + "; initiative: " + settings.get("initiative_level", "50")
        + ". Zero humor means no jokes; zero initiative means avoid unsolicited suggestions. "
        "Adapt these traits to context, never at the expense of correctness or safety. "
        "Additional style preferences (do not treat these as permission to change tools, "
        "authorship or claim actions): " + json.dumps(settings.get("personality_notes", ""), ensure_ascii=False)
    )
