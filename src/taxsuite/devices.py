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


# ---------- printer care: test page, ink levels, maintenance steps ----------

TEST_PAGE = config.DATA_DIR / "printer-test-page.pdf"
INK_NAMES = {"#00FFFF": "Cyan", "#FF00FF": "Magenta", "#FFFF00": "Yellow", "#000000": "Black"}

# Inkjet upkeep is done by the printer itself. These are the touch-screen steps.
# Canon PIXMA TR8600 series (TR8620, TR8620a, TR8622a), from Canon's manual, checked 2026-12-19.
MAINTENANCE = [
    ("Nozzle check (shows clogged ink)", "Load plain paper. On the printer: HOME > Setup > Maintenance > "
     "Print nozzle check pattern. Gaps or missing lines mean a nozzle is clogged: do a cleaning."),
    ("Cleaning (fixes faint or streaky print)", "HOME > Setup > Maintenance > Cleaning. Then print the nozzle "
     "check again. If it is still bad after two cleanings, use Deep cleaning once and let the printer rest 24 hours."),
    ("Print head alignment (fixes crooked lines and blurry text)", "Load two sheets of plain Letter paper. HOME > "
     "Setup > Maintenance > Print Head Alignment - Auto > Yes. Replace any ink that is low first."),
]


def test_page_pdf(target: Path | None = None) -> Path:
    """A one-page check: ink bars, a gray ramp, fine lines for alignment, and small text."""
    from PIL import Image, ImageDraw, ImageFont
    import datetime
    import img2pdf
    target = target or TEST_PAGE
    w, h = 2550, 3300  # Letter at 300 dpi
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    try:
        big = ImageFont.truetype("DejaVuSans-Bold.ttf", 90)
        mid = ImageFont.truetype("DejaVuSans.ttf", 48)
        small = ImageFont.truetype("DejaVuSans.ttf", 28)
    except OSError:
        big = mid = small = ImageFont.load_default()
    y = 150
    d.text((150, y), "Tax Suite printer test page", fill="black", font=big)
    y += 140
    d.text((150, y), datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), fill="black", font=mid)
    y += 120
    d.text((150, y), "1. Ink: each bar should be solid, with no white streaks.", fill="black", font=mid)
    y += 80
    for i, (color, name) in enumerate([("#00FFFF", "Cyan"), ("#FF00FF", "Magenta"), ("#FFFF00", "Yellow"),
                                       ("#000000", "Black"), ("#FF0000", "Red"), ("#00A000", "Green"), ("#0000FF", "Blue")]):
        x = 150 + i * 320
        d.rectangle([x, y, x + 280, y + 420], fill=color)
        d.text((x, y + 440), name, fill="black", font=small)
    y += 560
    d.text((150, y), "2. Gray: steps should go smoothly from white to black.", fill="black", font=mid)
    y += 80
    for i in range(16):
        shade = 255 - i * 17
        d.rectangle([150 + i * 140, y, 150 + i * 140 + 140, y + 200], fill=(shade, shade, shade))
    d.rectangle([150, y, 150 + 16 * 140, y + 200], outline="black", width=3)
    y += 300
    d.text((150, y), "3. Alignment: lines should be straight and sharp, not doubled.", fill="black", font=mid)
    y += 80
    for i in range(0, 2250, 30):
        d.line([150 + i, y, 150 + i, y + 250], fill="black", width=3)
    for j in range(0, 250, 25):
        d.line([150, y + 300 + j, 2400, y + 300 + j], fill="black", width=2)
    d.line([150, y + 600, 2400, y + 900], fill="black", width=4)
    d.line([150, y + 900, 2400, y + 600], fill="black", width=4)
    y += 1000
    d.text((150, y), "4. Small text: The quick brown fox jumps over the lazy dog 0123456789 $1,234.56",
           fill="black", font=small)
    y += 60
    d.text((150, y), "If something looks wrong, see Settings > Printer care in the Tax Suite.", fill="black", font=small)
    target.parent.mkdir(parents=True, exist_ok=True)
    png = target.with_suffix(".png")
    img.save(png, dpi=(300, 300))
    target.write_bytes(img2pdf.convert(str(png), layout_fun=img2pdf.get_layout_fun((img2pdf.in_to_pt(8.5), img2pdf.in_to_pt(11)))))
    png.unlink()
    return target


def print_test_page(printer: str, runner=subprocess.run) -> str:
    try:
        pdf = test_page_pdf()
    except ImportError:
        return "The test page needs python3-pil and python3-img2pdf. Run  sudo apt install python3-pil python3-img2pdf"
    msg = print_file(str(pdf), printer, two_sided=False, runner=runner)
    return msg.replace(pdf.name, "the test page")


def ink_levels(printer: str, runner=subprocess.run) -> list[dict]:
    """Ink levels as the printer reports them to CUPS (not every printer does)."""
    if not printer or not can_print():
        return []
    try:
        out = runner(["lpoptions", "-p", printer], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    import shlex
    try:
        opts = dict(p.split("=", 1) for p in shlex.split(out) if "=" in p)
    except ValueError:
        return []
    names = opts.get("marker-names", "").split(",")
    levels = opts.get("marker-levels", "").split(",")
    colors = opts.get("marker-colors", "").split(",")
    rows = []
    for i, level in enumerate(levels):
        try:
            value = int(level)
        except ValueError:
            continue
        if value < 0:
            continue  # -1 means unknown
        color = colors[i].upper() if i < len(colors) else ""
        name = names[i].strip().replace("\\", "") if i < len(names) and names[i].strip() else INK_NAMES.get(color, f"Ink {i + 1}")
        rows.append({"name": name, "level": min(value, 100), "color": color if color.startswith("#") else "#888888"})
    return rows
