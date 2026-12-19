"""Highlights: the owner marks a receipt, document or amount in colour, with a short note.

Yellow = check this, red = ask my preparer, green = checked. Red and yellow highlights are
listed on Home and on the cover of the preparer packet.
"""

from __future__ import annotations

import datetime
import html
import json
from pathlib import Path

from . import config

COLORS = {"yellow": "Check this", "red": "Ask my preparer", "green": "Checked"}
CSS = {"yellow": "#fff3b0", "red": "#ffd6d1", "green": "#d6f5dc"}


def path(year: int) -> Path:
    return config.vault_path() / str(year) / "08-Workpapers" / "highlights.json"


def load(year: int) -> dict[str, dict]:
    try:
        return json.loads(path(year).read_text())
    except (OSError, ValueError):
        return {}


def _save(year: int, data: dict) -> None:
    p = path(year)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(p)


def set_highlight(year: int, key: str, color: str, note: str, title: str) -> str:
    if not key or len(key) > 80:
        return "Unknown item."
    data = load(year)
    if color not in COLORS:
        data.pop(key, None)
        _save(year, data)
        return "Highlight removed."
    data[key] = {"color": color, "note": note.strip()[:300], "title": title.strip()[:200],
                 "when": datetime.datetime.now().isoformat(timespec="seconds")}
    _save(year, data)
    return f"Highlighted: {COLORS[color]}."


def open_items(year: int) -> list[dict]:
    """Red first, then yellow."""
    rows = [dict(v, key=k) for k, v in load(year).items() if v.get("color") in ("red", "yellow")]
    return sorted(rows, key=lambda r: (r["color"] != "red", r.get("when", "")))


def reminders(year: int) -> list[str]:
    rows = open_items(year)
    red = sum(1 for r in rows if r["color"] == "red")
    out = []
    if red:
        out.append(f"{red} highlighted item(s) to ask your tax preparer about.")
    if len(rows) - red:
        out.append(f"{len(rows) - red} highlighted item(s) to check.")
    return out


def marked(text: str, marks: list) -> str:
    """Escape text and wrap the found parts in <mark>."""
    out, pos = [], 0
    for a, b in sorted((int(a), int(b)) for a, b in marks):
        if a < pos or b > len(text):
            continue
        out.append(html.escape(text[pos:a]))
        out.append("<mark>" + html.escape(text[a:b]) + "</mark>")
        pos = b
    out.append(html.escape(text[pos:]))
    return "".join(out)
