"""Remember recent task requests, outcomes and files created or modified across restarts.

Conversation history is limited by MAX_HISTORY and disappears on restart. Requests like
"run the script we made this morning" need a reliable file reference. Store up to
MAX_RECORDS tasks in ~/.local/state/jarvisb/tarefas_recentes.json using only the standard
library.
"""

import datetime as _dt
import json
import os
import re
import threading

FILE = os.path.expanduser("~/.local/state/jarvisb/tarefas_recentes.json")
MAX_RECORDS = 30
MAX_SUMMARY = 240

_lock = threading.Lock()

STOPWORDS = {
    "the","a","an","of","to","in","and","or","for","with","my","me","that",
    "this","it","on","at","is","was","we","you","please","make","create",
    "write","run","do","file","script","background","task","from","about",
    "earlier","today","yesterday","morning","just","some","which",
}


def _load():

    try:
        with open(FILE,encoding="utf-8") as f:
            data = json.load(f)
        return [d for d in data if isinstance(d,dict)]
    except (OSError,ValueError):
        return []


def _save(records):

    try:

        os.makedirs(os.path.dirname(FILE),exist_ok=True)

        temporary = FILE + ".tmp"

        with open(temporary,"w",encoding="utf-8") as f:
            json.dump(records,f,ensure_ascii=False,indent=1)

        os.replace(temporary,FILE)

    except OSError as e:
        print(f"[!] Não consegui salvar a memória de tarefas: {e}")


def register(id_task,request,state,response,files,steps=0):
    """Called at the end of each task from any thread."""

    record = {
        "id": id_task,
        "data": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "pedido": " ".join((request or "").split())[:300],
        "state": state,
        "resumo": " ".join((response or "").split())[:MAX_SUMMARY],
        "arquivos": sorted(set(files or []))[:20],
        "steps": steps,
    }

    with _lock:

        records = _load()
        records.append(record)
        _save(records[-MAX_RECORDS:])

    return record


def _words(text):
    return [
        p for p in re.findall(r"[a-z0-9_\-\.]+",(text or "").lower())
        if p not in STOPWORDS and len(p) > 1
    ]


def search(term="",limit=5):
    """Return recent tasks matching any word in the search term, newest first. An empty term
    returns the latest tasks.
    """

    with _lock:
        records = _load()

    if not records:
        return []

    keys = _words(term)

    if not keys:
        return list(reversed(records))[:limit]

    matches_found = []

    for r in reversed(records):

        target = " ".join([
            r.get("pedido",""),
            r.get("resumo",""),
            " ".join(os.path.basename(a) for a in r.get("arquivos",[])),
        ]).lower()

        checkpoints = sum(1 for c in keys if c in target)

        if checkpoints:
            matches_found.append((checkpoints,r))

    matches_found.sort(key=lambda x: -x[0])

    return [r for _,r in matches_found[:limit]]


def tool_query_tasks_recent(term=""):

    found = search(term)

    if not found:
        return {
            "success": True,
            "tarefas": [],
            "resultado": "No recent task matches that.",
        }

    return {
        "success": True,
        "tarefas": [
            {
                "quando": r.get("data",""),
                "pedido": r.get("pedido",""),
                "state": r.get("state",""),
                "resumo": r.get("resumo",""),
                "arquivos": r.get("arquivos",[]),
            }
            for r in found
        ],
    }