"""In-process timers with voice alerts and a live Dynamic Island state."""
import math
import threading
import time
import uuid

from events import emit

_lock = threading.RLock()
_timers = {}
_announce = None


def start(announce):
    global _announce
    _announce = announce


def _snapshot(item):
    remaining = max(0, item["deadline"] - time.time()) if item["state"] == "running" else item["remaining"]
    return {"id": item["id"], "label": item["label"], "duration": item["duration"],
            "remaining": math.ceil(remaining), "deadline": item["deadline"], "state": item["state"]}


def _publish(item):
    emit("timer", **_snapshot(item))


def _finish(identifier, generation):
    with _lock:
        item = _timers.get(identifier)
        if not item or item["generation"] != generation or item["state"] != "running":
            return
        item.update(state="finished", remaining=0, deadline=0)
        _publish(item)
        label = item["label"]
    if _announce:
        _announce(f"Timer finished: {label}.", origin="timer")


def _schedule(item):
    item["generation"] += 1
    generation = item["generation"]
    item["deadline"] = time.time() + item["remaining"]
    worker = threading.Timer(item["remaining"], _finish, args=(item["id"], generation))
    worker.daemon = True
    item["worker"] = worker
    worker.start()


def snapshot():
    with _lock:
        return [_snapshot(t) for t in _timers.values() if t["state"] in ("running", "paused")]


def control(action, identifier=""):
    with _lock:
        item = _timers.get(identifier)
        if not item:
            return {"success": False, "error": "Timer not found."}
        state = item["state"]
        if action == "pause" and state == "running":
            item["remaining"] = max(0, item["deadline"] - time.time())
            item["worker"].cancel()
            item["generation"] += 1
            item["state"] = "paused"
        elif action == "resume" and state == "paused":
            item["state"] = "running"
            _schedule(item)
        elif action == "cancel" and state in ("running", "paused"):
            if state == "running":
                item["worker"].cancel()
            item["generation"] += 1
            item.update(state="cancelled", remaining=0, deadline=0)
        else:
            return {"success": False, "error": "Invalid timer action."}
        _publish(item)
        return {"success": True, "timer": _snapshot(item)}


def tool_timer(action="start", seconds=0, label="Timer", id=""):
    if action == "list":
        return {"success": True, "timers": snapshot()}
    if action != "start":
        return control(action, id)
    try:
        seconds = float(seconds)
    except (ValueError, TypeError):
        seconds = 0
    if not math.isfinite(seconds) or not 1 <= seconds <= 604800:
        return {"success": False, "error": "Timer duration must be 1 to 604800 seconds."}
    with _lock:
        item = {"id": uuid.uuid4().hex, "label": str(label or "Timer")[:80],
                "duration": seconds, "remaining": seconds, "state": "running", "generation": 0}
        _timers[item["id"]] = item
        _schedule(item)
        _publish(item)
        return {"success": True, "timer": _snapshot(item)}
