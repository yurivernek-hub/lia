"""Data adapters for the Dynamic Island widgets. No desktop background rendering."""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid

from events import emit
from calendar_tools import tool_query_calendars

_task_lock = threading.RLock()
TASK_FILE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "jarvisb/todo.json"


def _card(kind, title, data):
    emit("widget", widget=kind, title=title, data=data)


def _command(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=4, check=True).stdout.strip()


def tool_calendar(days=7):
    result = tool_query_calendars(days)
    if not result.get("success"):
        return result
    raw = result["events"]
    items = []
    current = {}
    for line in raw.splitlines():
        match = re.match(r"\s*(Date|Start Time|End Time|Summary|Location):\s*(.*)", line, re.I)
        if not match:
            continue
        key, value = match.group(1).lower(), match.group(2).strip()
        if key == "date":
            if current.get("summary"):
                items.append(current)
            current = {"date": value}
        else:
            current[key] = value
    if current.get("summary"):
        items.append(current)
    _card("calendar", "Calendar", {"items": items[:12], "raw": raw[:3000] if not items else ""})
    return result


def _load_tasks():
    try:
        data = json.loads(TASK_FILE.read_text(encoding="utf-8"))
        return [t for t in data if isinstance(t, dict) and "id" in t and "title" in t]
    except (OSError, ValueError, TypeError):
        return []


def _save_tasks(items):
    TASK_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = TASK_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, TASK_FILE)


def tool_todos(action="list", title="", id=""):
    try:
        with _task_lock:
            items = _load_tasks()
            if action == "add":
                title = " ".join(str(title).split())[:200]
                if not title:
                    return {"success": False, "error": "Task title required."}
                items.append({"id": uuid.uuid4().hex, "title": title, "done": False})
                _save_tasks(items)
            elif action in ("complete", "reopen", "delete"):
                item = next((t for t in items if t["id"] == id), None)
                if not item:
                    return {"success": False, "error": "Task not found."}
                if action == "delete":
                    items.remove(item)
                else:
                    item["done"] = action == "complete"
                _save_tasks(items)
            elif action != "list":
                return {"success": False, "error": "Unknown task action."}
            _card("todos", "Tasks", {"items": items[-30:]})
            return {"success": True, "items": items}
    except OSError as error:
        return {"success": False, "error": str(error)}


def _media_status():
    try:
        status = _command(["playerctl", "status"])
        values = _command(["playerctl", "metadata", "--format",
                           "{{artist}}|||{{title}}|||{{playerName}}"]).split("|||")
        return {"status": status, "artist": values[0] if values else "",
                "title": values[1] if len(values) > 1 else "",
                "player": values[2] if len(values) > 2 else ""}
    except (OSError, subprocess.SubprocessError):
        return {"status": "Unavailable", "title": "No active player", "artist": ""}


def tool_media(action="status"):
    if action not in ("status", "play-pause", "next", "previous"):
        return {"success": False, "error": "Unknown media action."}
    try:
        if action != "status":
            _command(["playerctl", action])
        data = _media_status()
        _card("media", "Media", data)
        return {"success": data["status"] != "Unavailable", **data}
    except (OSError, subprocess.SubprocessError) as error:
        return {"success": False, "error": str(error)}


def _volume_status():
    volume = _command(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
    mute = _command(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
    values = re.findall(r"(\d+)%", volume)
    if not values:
        raise ValueError("Volume unavailable.")
    return {"volume": round(sum(map(int, values)) / len(values)), "muted": "yes" in mute.lower()}


def tool_volume(action="status", value=0):
    try:
        if action == "set":
            value = max(0, min(100, int(value)))
            _command(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{value}%"])
        elif action in ("mute", "unmute"):
            _command(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if action == "mute" else "0"])
        elif action != "status":
            return {"success": False, "error": "Unknown volume action."}
        data = _volume_status()
        _card("volume", "Volume", data)
        return {"success": True, **data}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        return {"success": False, "error": str(error)}


def _cpu():
    values = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    ticks = list(map(int, values))
    return sum(ticks), ticks[3] + ticks[4]


def tool_system_status():
    try:
        total1, idle1 = _cpu()
        time.sleep(0.12)
        total2, idle2 = _cpu()
        cpu = round(100 * (1 - (idle2 - idle1) / max(1, total2 - total1)))
        memory = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            memory[key] = int(value.split()[0])
        total = memory["MemTotal"]
        used = total - memory.get("MemAvailable", memory.get("MemFree", 0))
        batteries = []
        for path in Path("/sys/class/power_supply").glob("*"):
            try:
                if (path / "type").read_text().strip() != "Battery":
                    continue
                batteries.append({"name": path.name, "percent": int((path / "capacity").read_text()),
                                  "status": (path / "status").read_text().strip()})
            except (OSError, ValueError):
                continue
        data = {"cpu": max(0, min(100, cpu)), "memory_percent": round(100 * used / total),
                "memory_used_gib": round(used / 1048576, 1),
                "memory_total_gib": round(total / 1048576, 1), "batteries": batteries}
        _card("system", "System", data)
        return {"success": True, **data}
    except (OSError, ValueError, KeyError, ZeroDivisionError) as error:
        return {"success": False, "error": str(error)}


def handle_action(kind, action, value=""):
    if kind == "timer":
        import timer_service
        timer_service.control(action, value)
    elif kind == "media":
        tool_media(action)
    elif kind == "volume":
        tool_volume(action, value)
    elif kind == "todos":
        tool_todos(action, id=str(value))
