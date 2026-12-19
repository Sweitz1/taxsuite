"""Import IFTA miles from a trip file instead of typing them.

Two kinds of file:
  CSV  from a trip app or ELD that already lists miles per state. Columns are found by
       their names: a date, a state (code or name) and miles (or km). Truck is optional.
  GPX  a GPS track (phone apps like OsmAnd or GPS Logger can record one). The miles
       between each pair of points are given to the state the road was in, using the
       U.S. Census Bureau's free state map. That map is downloaded once (about 1 MB):
       press the button on the IFTA page or run  taxsuite trip-maps.  Canada and Mexico
       are not on that map: miles there show as "outside the map" to add by hand.

An import is only a preview until the owner checks it and presses Add these miles.
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import math
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import config, ifta, receipts

MAP_URL = "https://www2.census.gov/geo/tiger/GENZ2025/kml/cb_2025_us_state_20m.zip"  # checked 2026-12-19
MAP_DIR = config.DATA_DIR / "maps"
MAP_FILE = MAP_DIR / "us-states.kml"
PREVIEW = config.DATA_DIR / "trip-import.json"
UNKNOWN = "??"
KM_PER_MILE = 1.609344
MAX_GAP_MILES = 100  # a jump longer than this between two GPS points is reported, not guessed


class TripError(ValueError):
    pass


# ---------- CSV ----------

def _col(header: list[str], *names: str) -> int | None:
    low = [h.strip().lower() for h in header]
    for name in names:
        for i, h in enumerate(low):
            if h == name:
                return i
    for name in names:
        for i, h in enumerate(low):
            if name in h:
                return i
    return None


def _date(text: str) -> str | None:
    text = text.strip()
    candidates = [text, text.split("T")[0], text.split(" ")[0]]
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%d-%b-%Y", "%b %d, %Y"):
        for c in candidates:
            try:
                return datetime.datetime.strptime(c, fmt).date().isoformat()
            except ValueError:
                continue
    return None


def _state(text: str) -> str | None:
    t = text.strip()
    if t.upper() in ifta.ALL:
        return t.upper()
    return receipts.STATE_NAMES.get(t.lower())


def read_csv(data: bytes) -> dict:
    text = data.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise TripError("That file is empty.")
    header = rows[0]
    c_date = _col(header, "date", "day", "trip date")
    c_state = _col(header, "jurisdiction", "state", "province", "juris")
    c_miles = _col(header, "miles", "mileage", "distance (mi)", "distance")
    c_km = _col(header, "km", "kilometers", "kilometres")
    c_truck = _col(header, "truck", "unit", "vehicle")
    if c_date is None or c_state is None or (c_miles is None and c_km is None):
        raise TripError("The file needs columns for the date, the state and the miles. Found: " + ", ".join(header[:8]))
    use_km = c_miles is None
    by: dict[tuple[str, str], float] = {}
    skipped = []
    trucks = set()
    for n, r in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in r):
            continue
        try:
            day = _date(r[c_date])
            st = _state(r[c_state])
            raw = r[c_km if use_km else c_miles].replace(",", "").strip()
            dist = float(raw) / (KM_PER_MILE if use_km else 1)
        except (IndexError, ValueError):
            day, st, dist = None, None, None
        if not day or not st or dist is None or dist < 0:
            skipped.append(n)
            continue
        if c_truck is not None and c_truck < len(r) and r[c_truck].strip():
            trucks.add(r[c_truck].strip()[:30])
        by[(day, st)] = by.get((day, st), 0.0) + dist
    return _result("CSV", by, skipped=skipped, trucks=sorted(trucks))


# ---------- the state map ----------

def download_map(opener=urllib.request.urlopen) -> str:
    """Download the Census Bureau state map once (public domain)."""
    if config.DEMO:
        raise TripError("The demo does not go online.")
    with opener(MAP_URL, timeout=60) as resp:
        data = resp.read(20_000_000)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".kml")]
        if not names:
            raise TripError("The download had no map in it.")
        kml = z.read(names[0])
    load_states(kml)  # proves it can be read before it is kept
    MAP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MAP_FILE.with_suffix(".tmp")
    tmp.write_bytes(kml)
    tmp.replace(MAP_FILE)
    return str(MAP_FILE)


def have_map() -> bool:
    return MAP_FILE.exists()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def load_states(kml: bytes) -> list[tuple[str, tuple[float, float, float, float], list[list[tuple[float, float]]]]]:
    """[(code, bbox, rings)] where each polygon's first ring is its outline and the rest are holes."""
    root = ET.fromstring(kml)
    out = []
    for pm in root.iter():
        if _local(pm.tag) != "Placemark":
            continue
        code = None
        for el in pm.iter():
            if _local(el.tag) == "SimpleData" and el.get("name") == "STUSPS" and el.text:
                code = el.text.strip().upper()
        if code is None:
            for el in pm:
                if _local(el.tag) == "name" and el.text:
                    code = _state(el.text) or (el.text.strip().upper() if el.text.strip().upper() in ifta.ALL else None)
        if not code:
            continue
        for poly in pm.iter():
            if _local(poly.tag) != "Polygon":
                continue
            rings = []
            for boundary in poly:
                kind = _local(boundary.tag)
                if kind not in ("outerBoundaryIs", "innerBoundaryIs"):
                    continue
                for coords in boundary.iter():
                    if _local(coords.tag) == "coordinates" and coords.text:
                        ring = []
                        for part in coords.text.split():
                            bits = part.split(",")
                            if len(bits) >= 2:
                                ring.append((float(bits[0]), float(bits[1])))
                        if ring:
                            if kind == "outerBoundaryIs":
                                rings.insert(0, ring)
                            else:
                                rings.append(ring)
            if rings:
                xs = [p[0] for p in rings[0]]
                ys = [p[1] for p in rings[0]]
                out.append((code, (min(xs), min(ys), max(xs), max(ys)), rings))
    if not out:
        raise TripError("The state map could not be read.")
    return out


def _inside(lon: float, lat: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class StateFinder:
    def __init__(self, states):
        self.states = states
        self.last = None

    def find(self, lon: float, lat: float) -> str:
        order = ([self.last] if self.last is not None else []) + list(range(len(self.states)))
        for idx in order:
            code, (x0, y0, x1, y1), rings = self.states[idx]
            if x0 <= lon <= x1 and y0 <= lat <= y1 and _inside(lon, lat, rings[0]) \
                    and not any(_inside(lon, lat, hole) for hole in rings[1:]):
                self.last = idx
                return code
        return UNKNOWN


# ---------- GPX ----------

def _miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def _points(data: bytes) -> list[tuple[float, float, str | None]]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise TripError("That is not a GPX file that can be read.") from exc
    pts = []
    for el in root.iter():
        if _local(el.tag) in ("trkpt", "rtept"):
            try:
                lat, lon = float(el.get("lat")), float(el.get("lon"))
            except (TypeError, ValueError):
                continue
            when = next((c.text for c in el if _local(c.tag) == "time" and c.text), None)
            pts.append((lat, lon, when))
    return pts


def _local_day(when: str | None, fallback: str, tz) -> str:
    if not when:
        return fallback
    try:
        stamp = datetime.datetime.fromisoformat(when.strip().replace("Z", "+00:00"))
    except ValueError:
        return fallback
    if stamp.tzinfo is not None and tz is not None:
        stamp = stamp.astimezone(tz)
    return stamp.date().isoformat()


def read_gpx(data: bytes, day: str = "", states=None) -> dict:
    if states is None:
        if not have_map():
            raise TripError("Get the state map first (button on the IFTA page, or  taxsuite trip-maps).")
        states = load_states(MAP_FILE.read_bytes())
    pts = _points(data)
    if len(pts) < 2:
        raise TripError("The GPX file has no track points.")
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(config.load_settings()["timezone"])
    except Exception:  # noqa: BLE001
        tz = None
    fallback = day or datetime.date.today().isoformat()
    finder = StateFinder(states)
    by: dict[tuple[str, str], float] = {}
    gaps = 0
    for a, b in zip(pts, pts[1:]):
        dist = _miles(a[:2], b[:2])
        if dist > MAX_GAP_MILES:
            gaps += 1
            continue
        mid_lat, mid_lon = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        code = finder.find(mid_lon, mid_lat)
        key = (_local_day(b[2], fallback, tz), code)
        by[key] = by.get(key, 0.0) + dist
    return _result("GPX", by, gaps=gaps, points=len(pts))


# ---------- preview ----------

def _result(kind: str, by: dict, **extra) -> dict:
    rows = [{"date": d, "jurisdiction": s, "miles": round(m, 1)} for (d, s), m in sorted(by.items()) if round(m, 1) >= 0.1]
    known = [r for r in rows if r["jurisdiction"] != UNKNOWN]
    return {"kind": kind, "rows": known, "outside": [r for r in rows if r["jurisdiction"] == UNKNOWN],
            "total": round(sum(r["miles"] for r in known), 1), **extra}


def read_file(name: str, data: bytes, day: str = "") -> dict:
    if len(data) > 30_000_000:
        raise TripError("That file is larger than 30 MB.")
    low = name.lower()
    if low.endswith(".gpx") or data.lstrip()[:200].lower().startswith((b"<?xml", b"<gpx")):
        result = read_gpx(data, day)
    elif low.endswith((".csv", ".txt")):
        result = read_csv(data)
    else:
        raise TripError("Choose a .gpx or .csv file.")
    result["file"] = Path(name).name[:80]
    return result


def save_preview(result: dict) -> None:
    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    PREVIEW.write_text(json.dumps(result) + "\n")


def load_preview() -> dict | None:
    try:
        return json.loads(PREVIEW.read_text())
    except (OSError, ValueError):
        return None


def clear_preview() -> None:
    PREVIEW.unlink(missing_ok=True)


def accept_preview(truck: str) -> str:
    result = load_preview()
    if not result:
        return "There is no import waiting."
    added, problems = ifta.add_imported_miles(result["rows"], truck, f"Imported from {result.get('file', 'a file')}")
    clear_preview()
    msg = f"Added {added} day-and-state line(s), {result['total']:,.1f} miles."
    if problems:
        msg += " Not added: " + "; ".join(problems[:5])
    return msg

