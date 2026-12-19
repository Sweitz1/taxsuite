"""The all-in-one printer: scanning into the inbox and printing.

Scanning uses SANE (`scanimage`) with the sane-airscan backend, which works with any
AirPrint / Mopria / eSCL scanner on the network or over USB (with ipp-usb), with no driver.
Printing uses CUPS (`lp`); driverless (IPP Everywhere / AirPrint) printers show up by themselves.
"""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config

DEVICE_LINE = re.compile(r"device `([^']+)' is a (.+)")
SOURCE_LINE = re.compile(r"--source\s+([^\[]+?)\s*\[")
RESOLUTIONS = (150, 200, 300, 600)
MODES = ("Gray", "Color")


def is_feeder(source: str) -> bool:
    """ADF names differ by backend: "ADF", "ADF Duplex" (eSCL), "Automatic Document Feeder" (Canon pixma)."""
    s = source.lower()
    return "adf" in s or "feeder" in s


def default_source(srcs: list[str]) -> str:
    """The plain one-sided feeder if there is one, otherwise the first source."""
    feeders = [x for x in srcs if is_feeder(x) and "duplex" not in x.lower()]
    return (feeders or srcs or ["ADF"])[0]


def can_scan() -> bool:
    return shutil.which("scanimage") is not None


def can_print() -> bool:
    return shutil.which("lp") is not None and shutil.which("lpstat") is not None


def find_scanners(runner=subprocess.run) -> list[dict]:
    """Scanners SANE can see, e.g. {"device": "airscan:e0:Brother MFC", "label": "eSCL Brother MFC ip=..."}."""
    if not can_scan():
        return []
    try:
        out = runner(["scanimage", "-L"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = [{"device": m.group(1), "label": m.group(2).strip()} for m in DEVICE_LINE.finditer(out)]
    # The same scanner can appear more than once (eSCL, WSD, and a maker's own backend such as
    # Canon "pixma:"). AirPrint scanning (eSCL) is listed first, the maker's backend next.
    def rank(d):
        dev = d["device"]
        return (0 if dev.startswith("airscan:e") else 1 if not dev.startswith("airscan:") else 2, dev)
    return sorted(found, key=rank)


def sources(device: str, runner=subprocess.run) -> list[str]:
    """Paper sources the scanner offers, e.g. ["Flatbed", "ADF", "ADF Duplex"]."""
    try:
        out = runner(["scanimage", "-d", device, "-A"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    m = SOURCE_LINE.search(out)
    return [s.strip() for s in m.group(1).split("|")] if m else []


def _to_pdf(images: list[Path], target: Path) -> None:
    import img2pdf
    target.write_bytes(img2pdf.convert([str(p) for p in images]))


def _unique(path: Path) -> Path:
    n, candidate = 1, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def scan(device: str, source: str = "ADF", resolution: int = 300, mode: str = "Gray",
         separate: bool = False, runner=subprocess.run) -> dict:
    """Scan everything in the feeder (or one flatbed page) into the Paperless inbox as PDF.

    separate=True makes one PDF per page, for a stack of receipts.
    """
    if config.DEMO:
        return {"files": [], "pages": 0, "message": "Scanning is turned off in the demo."}
    if not device:
        return {"files": [], "pages": 0, "message": "Pick a scanner in Settings first."}
    resolution = resolution if resolution in RESOLUTIONS else 300
    mode = mode if mode in MODES else "Gray"
    inbox = config.vault_path() / "00-Inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="taxsuite-scan-") as tmp:
        cmd = ["scanimage", "-d", device, "--resolution", str(resolution), "--mode", mode, "--format=jpeg"]
        if source:
            cmd += ["--source", source]
        if is_feeder(source):
            cmd += [f"--batch={tmp}/page-%03d.jpg"]
        else:
            cmd += ["-o", f"{tmp}/page-001.jpg"]
        try:
            proc = runner(cmd, capture_output=True, text=True, timeout=1800)
        except subprocess.TimeoutExpired:
            return {"files": [], "pages": 0, "message": "The scanner did not finish within 30 minutes."}
        pages = sorted(p for p in Path(tmp).glob("page-*.jpg") if p.stat().st_size > 0)
        if not pages:
            err = (proc.stderr or "").strip().splitlines()[-1:] or ["no pages came back"]
            hint = " Is there paper in the feeder?" if is_feeder(source) else ""
            return {"files": [], "pages": 0, "message": f"Nothing was scanned: {err[0]}.{hint}"}
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        files = []
        groups = [[p] for p in pages] if separate else [pages]
        for i, group in enumerate(groups, 1):
            name = f"Scan {stamp}" + (f" page {i}" if separate else "") + ".pdf"
            target = _unique(inbox / name)
            _to_pdf(group, target)
            files.append(target.name)
    what = f"{len(files)} document(s)" if separate else "1 document"
    return {"files": files, "pages": len(pages),
            "message": f"Scanned {len(pages)} page(s) into {what}. Paperless will read them in a minute or two."}


# ---------- printing ----------

def printers(runner=subprocess.run) -> list[str]:
    if not can_print():
        return []
    try:
        out = runner(["lpstat", "-e"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def print_file(path: str, printer: str, two_sided: bool = True, runner=subprocess.run) -> str:
    if config.DEMO:
        return "Printing is turned off in the demo."
    if not printer:
        return "Pick a printer in Settings first."
    if printer not in printers(runner):
        return f"The printer {printer} was not found. Is it turned on?"
    cmd = ["lp", "-d", printer, "-t", Path(path).name]
    if two_sided:
        cmd += ["-o", "sides=two-sided-long-edge"]
    proc = runner(cmd + ["--", str(path)], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return "The printer refused the job: " + (proc.stderr or "").strip()[-200:]
    return f"Sent {Path(path).name} to {printer}."


def packet_pdf(zip_path: str) -> Path:
    """Take the combined PDF out of a packet ZIP so it can be printed."""
    import zipfile
    out = Path(tempfile.mkdtemp(prefix="taxsuite-print-"))
    with zipfile.ZipFile(zip_path) as z:
        name = next((n for n in z.namelist() if n.startswith("TaxPacket-") and n.endswith(".pdf")), None)
        if name is None:
            raise FileNotFoundError("This packet has no combined PDF.")
        target = out / Path(name).name
        target.write_bytes(z.read(name))
    return target
