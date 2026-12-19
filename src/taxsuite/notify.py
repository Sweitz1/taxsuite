"""Phone alerts with ntfy (free app for Android and iPhone, no account needed).

Off until you turn it on in Settings. Then the Pi sends a short alert when:
  - the nightly backup (or the USB backup) fails,
  - a due date is 14 days, 3 days or 0 days away,
  - receipts or amounts are waiting for you to check (at most once a day).

Alerts never hold amounts, names, document titles or file paths: only what happened and
where to look. They travel through the ntfy server you choose (ntfy.sh by default, run by
the ntfy project). The topic name works like a password, so it is made long and random.
"""

from __future__ import annotations

import datetime
import json
import re
import secrets
import urllib.request

from . import config

SENT = config.DATA_DIR / "alerts-sent.json"
TOPIC_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")
DEADLINE_DAYS = (14, 3, 0)
DAILY_HOUR = 9  # the "things to check" alert waits until 9 AM


def new_topic() -> str:
    return "taxsuite-" + secrets.token_urlsafe(18).replace("_", "x").replace("-", "y")


def enabled(settings: dict | None = None) -> bool:
    s = settings or config.load_settings()
    return bool(s.get("ntfy_on")) and bool(TOPIC_RE.fullmatch(s.get("ntfy_topic", "")))


def topic_url(settings: dict | None = None) -> str:
    s = settings or config.load_settings()
    return s.get("ntfy_server", "https://ntfy.sh").rstrip("/") + "/" + s.get("ntfy_topic", "")


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode()  # HTTP header values must be plain text


def send(title: str, message: str, priority: int = 3, tags: str = "", settings: dict | None = None,
         opener=urllib.request.urlopen, force: bool = False) -> bool:
    """Send one alert. Never raises; False when off, in the demo, or when it could not be sent."""
    s = settings or config.load_settings()
    if config.DEMO or not (enabled(s) or force):
        return False
    if not TOPIC_RE.fullmatch(s.get("ntfy_topic", "")) or not s.get("ntfy_server", "").startswith(("https://", "http://")):
        return False
    req = urllib.request.Request(topic_url(s), data=message.encode(), method="POST",
                                 headers={"Title": _ascii(title)[:120], "Priority": str(int(priority)),
                                          "Tags": _ascii(tags)[:60]})
    try:
        with opener(req, timeout=15) as resp:
            return 200 <= resp.status < 300
    except (OSError, ValueError):
        return False


def _sent() -> dict:
    try:
        return json.loads(SENT.read_text())
    except (OSError, ValueError):
        return {}


def _mark(key: str, value: str) -> None:
    data = _sent()
    data[key] = value
    # forget keys older than a year so the file stays small
    cutoff = (datetime.date.today() - datetime.timedelta(days=400)).isoformat()
    data = {k: v for k, v in data.items() if v >= cutoff}
    SENT.parent.mkdir(parents=True, exist_ok=True)
    tmp = SENT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(SENT)


def waiting_count(year: int) -> int:
    from . import extract
    return sum(1 for i in extract.load_queue(year) if i.get("status") == "pending")


def check(now: datetime.datetime | None = None, sender=None, counter=None) -> list[str]:
    """Send the alerts that are due now (each one only once). Returns their titles."""
    from . import filing
    now = now or datetime.datetime.now()
    sender = sender or send
    counter = counter or waiting_count
    if not enabled() or config.DEMO:
        return []
    today = now.date()
    sent = _sent()
    out = []
    for d in filing.upcoming(today, max(DEADLINE_DAYS)):
        days = (d["due"] - today).days
        bucket = min(t for t in DEADLINE_DAYS if t >= days)  # a missed day (Pi off) still alerts once
        key = f"due:{d['due']}:{d['what'][:40]}:{bucket}"
        if key in sent:
            continue
        when = "today" if days == 0 else f"in {days} days ({d['due']:%b %d})"
        title = f"Due {when}"
        if sender(title, d["what"], 4 if days <= 3 else 3, "date"):
            _mark(key, today.isoformat())
            out.append(title)
    if now.hour >= DAILY_HOUR and f"waiting:{today}" not in sent:
        count = sum(counter(y) for y in (today.year - 1, today.year))
        if count:
            title = f"{count} item(s) to check"
            if sender(title, "Open Check numbers in the Tax Suite to look them over.", 2, "receipt"):
                _mark(f"waiting:{today}", today.isoformat())
                out.append(title)
    return out
