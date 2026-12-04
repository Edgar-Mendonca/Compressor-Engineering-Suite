"""Client layouts remembered on this PC: how a client's row labels map to case book fields.

When the reader does not recognise a row, the user picks its meaning once on the review screen and it is
stored here for that client (and used for every later import of that client's datasheets).
"""

from __future__ import annotations

import json

from compsuite.core.paths import data_dir


def _file():
    return data_dir() / "datasheet_clients.json"


def load() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"clients": {}}


def labels(client: str | None) -> dict[str, str]:
    return dict(load()["clients"].get(client or "", {}).get("labels", {})) if client else {}


def learn(client: str, key: str, field: str) -> dict:
    d = load()
    c = d["clients"].setdefault(client, {"labels": {}})
    if field:
        c["labels"][key] = field
    else:
        c["labels"].pop(key, None)
    _file().write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    return c


def clients() -> list[dict]:
    return [{"name": k, "labels": len(v.get("labels", {}))} for k, v in sorted(load()["clients"].items())]
