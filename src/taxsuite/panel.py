"""Tax Suite Control Panel: one web page for the whole suite, on port 8800.

Python standard library only. Runs as the owner (systemd unit taxsuite-panel@<user>).
"""

import datetime
import email.parser
import email.policy
import html
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import NOTICE, __version__, ai, backup, config, notify, restic, trips, devices, docassemble, extract, family, filing, highlights, preparer, receipts, hermes, insights, ifta, interview, perdiem, records, tls, ledger, paperless, stack, summary, vault

SESSION_HOURS = 12
MAX_UPLOAD = 60 * 1024 * 1024
SESSIONS: dict[str, dict] = {}
FAILED: dict[str, list[float]] = {}
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()

NAV = [("/", "Home"), ("/documents", "Documents"), ("/checklist", "Checklist"), ("/review", "Review queue"),
       ("/income", "Income"), ("/deductions", "Deductions"), ("/ledger", "Ledger"), ("/summary", "Summary")]
NAV2 = [("/mileage", "Travel"), ("/ifta", "IFTA / IRP"), ("/trucks", "Form 2290"), ("/equipment", "Equipment"),
        ("/farm", "Farm"), ("/renewals", "Renewals"), ("/keep", "Keep or shred"), ("/ready", "Ready to file"),
        ("/signing", "Signing"), ("/backups", "Backups"), ("/settings", "Settings")]

NAV_SIMPLE = [("/", "Home"), ("/documents", "Add papers"), ("/review", "Check numbers"), ("/income", "My totals"),
              ("/ready", "Ready to file"), ("/more", "More")]
MORE = [
    ("Papers and numbers", [("/documents", "Documents", "Add papers and see them by category"),
                            ("/capture", "Phone camera", "Snap a receipt with your phone"),
                            ("/receipts", "Receipts", "Sorted automatically by date and type, with highlights"),
                            ("/checklist", "Checklist", "Which papers you still need this year"),
                            ("/review", "Check numbers", "Amounts read from your forms, waiting for you"),
                            ("/deductions", "Deductions", "Receipts and amounts you typed in"),
                            ("/ledger", "Ledger", "Totals from GnuCash"),
                            ("/summary", "Summary", "One page of everything you approved")]),
    ("Trucking", [("/mileage", "Travel", "Mileage, days away and per diem"),
                  ("/ifta", "IFTA / IRP", "Miles and fuel by state"),
                  ("/trucks", "Form 2290", "Heavy truck tax, per truck"),
                  ("/equipment", "Equipment", "Trucks, trailers and repairs")]),
    ("Farm", [("/farm", "Farm", "Animals, crops and the farm log"),
              ("/equipment", "Equipment", "Tractors and repairs")]),
    ("Family and records", [("/renewals", "Renewals", "CDL, plates, insurance and other due dates"),
                            ("/signing", "Signing", "Sign papers on this computer"),
                            ("/keep", "Keep or shred", "How long to keep each year")]),
    ("This computer", [("/backups", "Backups", "Copies of everything, and USB copies"),
                       ("/settings", "Settings", "Family names, switches and the AI")]),
]
FOUND_SCANNERS: list[dict] = []
SCAN_SOURCES: dict[str, list[str]] = {}
MORE_PATHS = {href for _, items in MORE for href, _, _ in items} - {h for h, _ in NAV_SIMPLE}

DEMO_BANNER = ('<div class="flash"><b>Demo.</b> Every name, company and amount here is made up. '
               'Your real Tax Suite is not touched.</div>')

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--mute:#5b6476;--line:#dfe3ea;--accent:#1f5fbf;
--ok:#1d7a46;--warn:#a26200;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--card:#1d2129;--ink:#e8ebf0;--mute:#a1a9b8;
--line:#30363f;--accent:#7aa7ff;--ok:#5cc58a;--warn:#e0a84a;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--card);border-bottom:1px solid var(--line);padding:.6rem 1rem;display:flex;
flex-wrap:wrap;gap:.4rem 1rem;align-items:center}header b{margin-right:auto}
nav a{color:var(--mute);text-decoration:none;padding:.3rem .5rem;border-radius:6px;white-space:nowrap;display:inline-block}
input[type=file]{max-width:100%}label.btn{max-width:100%}
nav a.on{color:var(--accent);background:color-mix(in srgb,var(--accent) 12%,transparent)}
main{max-width:980px;margin:1rem auto;padding:0 1rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:1rem 1.2rem;margin-bottom:1rem}
h1{font-size:1.4rem;margin:.2rem 0 1rem}h2{font-size:1.1rem;margin:0 0 .6rem}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:.4rem .3rem;border-bottom:1px solid var(--line)}
th{color:var(--mute);font-weight:600;font-size:.9rem}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}.mute{color:var(--mute)}
button,.btn{font:inherit;background:var(--accent);color:#fff;border:0;border-radius:7px;padding:.45rem .9rem;
cursor:pointer;text-decoration:none;display:inline-block}button.plain{background:transparent;color:var(--accent);
border:1px solid var(--line)}input,select{font:inherit;padding:.35rem .5rem;border:1px solid var(--line);
border-radius:6px;background:var(--bg);color:var(--ink)}form.inline{display:inline}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem}
.flash{padding:.6rem 1rem;border-radius:8px;margin-bottom:1rem;border:1px solid var(--line);background:var(--card)}
details summary{cursor:pointer}code{font-size:.9em}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem;margin-bottom:1rem}
.step{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.2rem;
text-decoration:none;color:var(--ink);display:block}.step:hover{border-color:var(--accent)}
.step .n{display:inline-block;width:1.8rem;height:1.8rem;border-radius:50%;background:var(--accent);color:#fff;
text-align:center;line-height:1.8rem;font-weight:700;margin-right:.4rem}.step b{font-size:1.15rem}
.step p{margin:.5rem 0 0;color:var(--mute)}.step .big{font-size:1.6rem;color:var(--ink);font-weight:700}
.more a{font-weight:600}
"""


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def run_job(name: str, func, *args) -> None:
    """Long work (backups, Paperless setup) runs in the background; the page shows its result."""
    def target():
        try:
            JOBS[name] = {"state": "done", "result": func(*args), "at": time.time()}
        except Exception as exc:  # shown to the owner on the page
            JOBS[name] = {"state": "failed", "result": str(exc), "at": time.time()}
    with LOCK:
        if JOBS.get(name, {}).get("state") == "running":
            return
        JOBS[name] = {"state": "running", "at": time.time()}
    threading.Thread(target=target, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server_version = "TaxSuite/" + __version__
    secure_cookie = False

    # ---------- plumbing ----------
    def log_message(self, fmt, *args):  # keep systemd logs short, never log form bodies
        print(f"{self.address_string()} {self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}")

    def session(self) -> dict | None:
        jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        sid = jar["ts_session"].value if "ts_session" in jar else ""
        sess = SESSIONS.get(sid)
        if sess and sess["expires"] > time.time():
            return sess
        SESSIONS.pop(sid, None)
        return None

    def send(self, body: str, status: int = 200, headers: dict | None = None) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'")
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, where: str, flash: str | None = None) -> None:
        sess = self.session()
        if sess is not None and flash:
            sess["flash"] = flash
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def query(self) -> dict:
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))

    def year(self) -> int:
        q = self.query().get("year", "")
        year = int(q) if q.isdigit() and 1990 < int(q) < 2100 else vault.current_tax_year()
        if year in vault.recent_years() and not (config.vault_path() / str(year)).exists():
            vault.init_year(year)  # folders for an older year appear the first time it is picked
        return year

    def page(self, title: str, body: str, sess: dict) -> None:
        path = urllib.parse.urlsplit(self.path).path
        year = self.year()
        if config.load_settings().get("all_menus"):
            nav = "".join(f'<a href="{href}?year={year}" class="{"on" if href == path else ""}">{label}</a>'
                          for href, label in NAV)
            nav2 = "".join(f'<a href="{href}?year={year}" class="{"on" if href == path else ""}">{label}</a>'
                           for href, label in NAV2)
        else:
            on = "/more" if path in MORE_PATHS else path
            nav = "".join(f'<a href="{href}?year={year}" class="{"on" if href == on else ""}">{label}</a>'
                          for href, label in NAV_SIMPLE)
            nav2 = ""
        years = sorted(set(vault.years()) | set(vault.recent_years()) | {year}, reverse=True)
        picker = (f'<form method="get" action="{esc(path)}" class="inline"><select name="year">'
                  + "".join(f'<option {"selected" if y == year else ""}>{y}</option>' for y in years)
                  + '</select> <button class="plain">Show year</button></form>')
        flash = sess.pop("flash", None)
        flash_html = f'<div class="flash">{esc(flash)}</div>' if flash else ""
        self.send(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} · Tax Suite</title>
<style>{CSS}</style></head><body><header><b>Tax Suite</b><nav>{nav}</nav>{picker}
<form method="post" action="/logout" class="inline"><input type="hidden" name="csrf" value="{sess['csrf']}">
<button class="plain">Sign out</button></form><nav style="width:100%;font-size:.92rem">{nav2}</nav></header><main>{DEMO_BANNER if config.DEMO else ""}{flash_html}<h1>{esc(title)} · {year}</h1>{body}
<p class="mute">Tax Suite {__version__}. The AI only sorts and reads documents; every number waits for your approval.<br>{esc(NOTICE)}</p>
</main></body></html>""")

    def form(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_UPLOAD:
            raise ValueError("That upload is larger than 60 MB.")
        raw = self.rfile.read(length)
        ctype = self.headers.get("Content-Type", "")
        if ctype.startswith("multipart/form-data"):
            msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
                b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw)
            out = {"_files": []}
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                filename = part.get_filename()
                if filename:
                    out["_files"].append((filename, part.get_payload(decode=True)))
                elif name:
                    out[name] = part.get_content().strip()
            return out
        return dict(urllib.parse.parse_qsl(raw.decode(), keep_blank_values=True))

    # ---------- routing ----------
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login":
            return self.login_page()
        if path.startswith("/drop/"):
            return self.drop_page(path[6:])
        sess = self.session()
        if sess is None:
            return self.redirect("/login")
        routes = {"/": self.home, "/documents": self.documents, "/checklist": self.checklist, "/interview": self.interview,
                  "/review": self.review, "/income": self.income, "/deductions": self.deductions,
                  "/ledger": self.ledger, "/mileage": self.mileage, "/ifta": self.ifta_page, "/trucks": self.trucks_page, "/farm": self.farm_page, "/renewals": self.renewals_page,
                  "/keep": self.keep_page,
                  "/equipment": self.equipment_page, "/receipts": self.receipts_page, "/more": self.more_page, "/capture": self.capture_page, "/ready": self.ready_page, "/signing": self.signing_page, "/summary": self.summary, "/summary.pdf": self.summary_pdf, "/backups": self.backups, "/settings": self.settings}
        if path in routes:
            return routes[path](sess)
        self.send("<h1>Not found</h1>", 404)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        try:
            form = self.form()
        except ValueError as exc:
            return self.send(f"<p>{esc(exc)}</p>", 413)
        if path == "/login":
            return self.login(form)
        if path.startswith("/drop/"):
            return self.act_drop(path[6:], form)
        sess = self.session()
        if sess is None:
            return self.redirect("/login")
        if not secrets.compare_digest(form.get("csrf", ""), sess["csrf"]):
            return self.send("<p>This form expired. Go back and reload the page.</p>", 403)
        actions = {"/logout": self.logout, "/stack": self.act_stack, "/upload": self.act_upload,
                   "/sync": self.act_sync, "/checklist": self.act_checklist, "/review": self.act_review,
                   "/backup": self.act_backup, "/settings": self.act_settings,
                   "/paperless-setup": self.act_paperless_setup, "/read-numbers": self.act_read,
                   "/by-hand": self.act_by_hand, "/interview": self.act_interview,
                   "/ai-suggest": self.act_ai_suggest, "/admin": self.act_admin, "/da-install": self.act_da_install, "/ai-review": self.act_ai_review, "/mileage": self.act_mileage, "/perdiem": self.act_perdiem, "/ifta": self.act_ifta, "/trucks": self.act_trucks, "/farm": self.act_farm, "/renewals": self.act_renewals,
                   "/people": self.act_people, "/ready": self.act_ready, "/packet": self.act_packet, "/receipts": self.act_receipts, "/highlight": self.act_highlight, "/scan": self.act_scan, "/devices": self.act_devices, "/print": self.act_print, "/family-link": self.act_family_link, "/alerts": self.act_alerts, "/pull-model": self.act_pull_model, "/https": self.act_https,
                   "/equipment": self.act_equipment, "/estimated": self.act_estimated, "/capture": self.act_capture, "/ledger": self.act_ledger, "/summary": self.act_summary}
        if path in actions:
            return actions[path](form, sess)
        self.send("<h1>Not found</h1>", 404)

    # ---------- login ----------
    def login_page(self, error: str = ""):
        msg = f'<p class="bad">{esc(error)}</p>' if error else ""
        self.send(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in · Tax Suite</title>
<style>{CSS}</style></head><body><main style="max-width:380px"><div class="card"><h1>Tax Suite</h1>{msg}
<form method="post" action="/login"><p><label>Password<br><input type="password" name="password"
autocomplete="current-password" autofocus required style="width:100%"></label></p>
<button>Sign in</button></form><p class="mute">The password is in <code>~/.config/taxsuite/LOGINS.txt</code>
on the Pi. Run <code>taxsuite logins</code> to see it.</p><p class="mute">{esc(NOTICE)}</p></div></main></body></html>""")

    def login(self, form):
        ip = self.client_address[0]
        recent = [t for t in FAILED.get(ip, []) if t > time.time() - 600]
        if len(recent) >= 8:
            return self.login_page("Too many tries. Wait ten minutes and try again.")
        if not config.check_password(form.get("password", "")):
            FAILED[ip] = recent + [time.time()]
            time.sleep(1)
            return self.login_page("That password is not right.")
        FAILED.pop(ip, None)
        sid = secrets.token_urlsafe(32)
        SESSIONS[sid] = {"expires": time.time() + SESSION_HOURS * 3600, "csrf": secrets.token_urlsafe(24)}
        self.send_response(303)
        self.send_header("Set-Cookie", f"ts_session={sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_HOURS * 3600}"
                         + ("; Secure" if self.secure_cookie else ""))
        self.send_header("Location", "/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def logout(self, form, sess):
        jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        if "ts_session" in jar:
            SESSIONS.pop(jar["ts_session"].value, None)
        self.redirect("/login")

    def csrf(self, sess) -> str:
        return f'<input type="hidden" name="csrf" value="{sess["csrf"]}">'

    def button(self, sess, action: str, label: str, extra: dict | None = None, plain: bool = False) -> str:
        hidden = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in (extra or {}).items())
        cls = ' class="plain"' if plain else ""
        return (f'<form method="post" action="{action}?year={self.year()}" class="inline">'
                f'{self.csrf(sess)}{hidden}<button{cls}>{esc(label)}</button></form>')

    def job_note(self, name: str) -> str:
        job = JOBS.get(name)
        if not job:
            return ""
        if job["state"] == "running":
            return '<p class="warn">Working on it. Reload this page in a minute.</p>'
        cls = "ok" if job["state"] == "done" else "bad"
        return f'<p class="{cls}">Last run: {esc(job["result"])}</p>'

    # ---------- pages ----------
    def home(self, sess):
        settings = config.load_settings()
        rows = stack.status()
        by_service = {r["service"]: r for r in rows}
        host = (self.headers.get("Host") or "localhost").split(":")[0]

        def svc(name, label, port):
            r = by_service.get(name)
            if config.DEMO:
                state = '<span class="mute">not used in the demo</span>'
            elif not r:
                state = ('<span class="bad">not created: press Start everything</span>'
                         if name not in ("docassemble", "docuseal") or settings[name]
                         else '<span class="mute">off (optional, turn on in Settings)</span>')
            else:
                ok = r["state"] == "running" and r["health"] in ("", "healthy")
                cls = "ok" if ok else ("warn" if r["state"] == "running" else "bad")
                state = f'<span class="{cls}">{esc(r["status"] or r["state"])}</span>'
                if r["state"] == "running" and r["health"] == "starting" or (name == "docassemble" and not ok):
                    state += ' <span class="mute">(the first start can take 15 minutes)</span>'
            running = bool(r) and r["state"] == "running"
            link = (f'<a href="http://{esc(host)}:{port}/" target="_blank" rel="noopener">open</a>'
                    if port and running and not config.DEMO else "")
            return f"<tr><td>{label}</td><td>{state}</td><td>{link}</td></tr>"

        ai = stack.ollama_status(settings)
        if not ai["running"]:
            ai_html = '<span class="bad">Ollama is not running</span>'
        elif not ai["has_model"]:
            ai_html = f'<span class="warn">Running, but {esc(settings["ollama_model"])} is not downloaded</span>'
        else:
            ai_html = f'<span class="ok">Ready with {esc(settings["ollama_model"])}</span>'
        free = stack.disk_free_gb(str(Path.home()))
        free_cls = "ok" if free > 8 else ("warn" if free > 3 else "bad")
        year = self.year()
        counts = vault.summary(year) if (config.vault_path() / str(year)).exists() else []
        total = sum(r["count"] for r in counts)
        notes = self.backup_warning() + highlights.reminders(year) + filing.deadline_reminders() + family.renewal_reminders() + records.reminders() + insights.missing_documents(year)
        season = insights.season_reminder()
        alerts = ""
        if season or notes:
            items = "".join(f"<li>{esc(n)}</li>" for n in notes[:12])
            alerts = (f'<div class="card"><h2>Reminders</h2>{f"<p>{esc(season)}</p>" if season else ""}'
                      f'{f"<ul>{items}</ul>" if items else ""}</div>')
        pending = len([i for i in self.queue(year) if i.get("status") == "pending"])
        problems = []
        for name, label in (("paperless", "The document reader (Paperless)"), ("broker", "Paperless's helper")):
            r = by_service.get(name)
            if not config.DEMO and (not r or r["state"] != "running"):
                problems.append(f"{label} is not running.")
        if free <= 3:
            problems.append(f"The disk is almost full ({free} GB free).")
        if config.DEMO:
            health_line = '<p class="mute">This is the demo, so nothing is running in the background.</p>'
        elif problems:
            health_line = ('<p class="bad"><b>Needs attention:</b> ' + " ".join(esc(p) for p in problems) + "</p>"
                           f'<p>{self.button(sess, "/stack", "Start everything", {"do": "up"})}</p>{self.job_note("stack")}'
                           '<p class="mute">If it is still not running after 5 minutes, run <code>taxsuite doctor</code>.</p>')
        else:
            health_line = '<p class="ok"><b>&#10003; Everything is running.</b></p>'
        steps = f"""<div class="steps">
<a class="step" href="/documents?year={year}"><span class="n">1</span><b>Add papers</b>
<p><span class="big">{total}</span> papers for {year}</p><p>Scan, upload or snap a photo. Receipts sort themselves.</p></a>
<a class="step" href="/review?year={year}"><span class="n">2</span><b>Check numbers</b>
<p><span class="big {"warn" if pending else ""}">{pending}</span> waiting for you</p><p>Compare each amount with the paper.</p></a>
<a class="step" href="/income?year={year}"><span class="n">3</span><b>See my totals</b>
<p>Checklist: {self.checklist_progress(year)}</p><p>Income, deductions and last year side by side.</p></a>
<a class="step" href="/ready?year={year}"><span class="n">4</span><b>Get ready to file</b>
<p>One packet for your tax preparer.</p><p>Plus links and due dates.</p></a></div>"""
        body = steps + alerts + f"""<div class="card"><h2>Is everything working?</h2>{health_line}
<details><summary>Details</summary><table><tr><th>Part</th><th>State</th><th></th></tr>
{svc("paperless", "Paperless (documents)", 8000)}{svc("broker", "Paperless broker", None)}
{svc("docassemble", "Docassemble (interviews)", 8080)}
{svc("docuseal", "DocuSeal (signing)", 3000)}
<tr><td>Local AI (Ollama)</td><td>{ai_html}</td><td></td></tr>
<tr><td>Free disk space</td><td class="{free_cls}">{free} GB</td><td></td></tr></table>
<p>{self.button(sess, "/stack", "Start everything", {"do": "up"})}
{self.button(sess, "/stack", "Stop containers", {"do": "down"}, plain=True)}</p>{self.job_note("stack")}</details></div>"""
        self.page("Home", body, sess)

    def backup_warning(self) -> list[str]:
        st = backup.auto_status()
        if st is None:
            return ["No nightly backup has run yet. Run  taxsuite setup  once more to turn them on."]
        if not st.get("ok"):
            return [f"The nightly backup on {st['when'][:10]} failed: {st.get('error', '')}"]
        usb = st.get("usb")
        if usb and not usb.get("ok"):
            return [f"The USB backup on {usb['when'][:10]} failed: {usb.get('error', '')}"]
        when = datetime.datetime.fromisoformat(st["when"])
        if datetime.datetime.now() - when > datetime.timedelta(days=2):
            return [f"The last nightly backup was on {st['when'][:10]}. Is the Pi turned off at night?"]
        return []

    def person_select(self, name: str = "person", current: str = "", blank: str = "Whose?") -> str:
        names = family.people()
        if not names:
            return ""
        opts = f'<option value="">{esc(blank)}</option>' + "".join(
            f'<option {"selected" if n == current else ""}>{esc(n)}</option>' for n in names)
        return f'<select name="{name}">{opts}</select>'

    def person_filter(self, path: str, year: int) -> tuple[str, str]:
        names = family.people()
        current = self.query().get("person", "")
        if current not in names:
            current = ""
        if not names:
            return "", ""
        links = " ".join(
            f'<a href="{path}?year={year}{"&person=" + urllib.parse.quote(n) if n else ""}" '
            f'class="{"btn" if n == current else ""}">{esc(n or "Everyone")}</a>' for n in ["", *names])
        return current, f"<p>Show: {links}</p>"

    def checklist_progress(self, year: int) -> str:
        path = config.vault_path() / str(year) / "08-Workpapers" / "checklist.json"
        if not path.exists():
            return "Not started"
        items = json.loads(path.read_text())
        return f"{sum(1 for i in items if i.get('done'))} of {len(items)} done"

    def documents(self, sess):
        year = self.year()
        root = config.vault_path() / str(year)
        if not root.exists():
            body = (f'<div class="card"><p>There is no {year} folder yet.</p>'
                    f'{self.button(sess, "/sync", f"Create the {year} folders", {"do": "init"})}</div>')
            return self.page("Documents", body, sess)
        rows = ""
        for r in vault.summary(year):
            files = "".join(f"<li>{esc(f)}</li>" for f in r["files"]) or "<li class='mute'>empty</li>"
            rows += (f"<tr><td><details><summary>{esc(r['category'])}</summary><ul>{files}</ul></details></td>"
                     f"<td>{r['count']}</td></tr>")
        try:
            recent = paperless.recent_documents()
            recent_html = "".join(f"<tr><td>{esc(d['title'])}</td><td>{esc(d['type'])}</td><td>{esc(d['created'])}</td></tr>"
                                  for d in recent) or "<tr><td colspan=3 class='mute'>No documents yet</td></tr>"
            recent_html = f"<table><tr><th>Title</th><th>Type</th><th>Date</th></tr>{recent_html}</table>"
        except paperless.PaperlessError as exc:
            recent_html = f'<p class="warn">{esc(exc)}</p>'
        body = self.scan_card(sess) + f"""<div class="card"><h2>Add documents</h2>
<form method="post" action="/upload?year={year}" enctype="multipart/form-data">{self.csrf(sess)}
<input type="file" name="files" multiple accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff"> <button>Send to Paperless</button></form>
<p>On your phone, use <a href="/capture">Capture a receipt</a> to take a photo straight into the inbox.</p>
<p class="mute">Files go to <code>{esc(config.vault_path() / vault.INBOX)}</code>. Paperless reads them within a
minute or two. In Paperless, set each document's <b>Document type</b> and <b>Tax Year</b>; it then files the
document under that year and category.</p></div>
<div class="card"><h2>Recently added in Paperless</h2>{recent_html}</div>
<div class="card"><h2>TaxVault folders</h2><p class="mute"><code>{esc(root)}</code></p>
<table><tr><th>Category</th><th>Files</th></tr>{rows}</table>
<p>{self.button(sess, "/sync", "Copy filed documents from Paperless into TaxVault", {"do": "sync"})}</p>
{self.job_note("sync")}<p class="mute">Copies are checked after copying. Nothing is moved or deleted.</p></div>"""
        self.page("Documents", body, sess)

    def checklist(self, sess):
        year = self.year()
        items = vault.load_checklist(year)
        rows = "".join(
            f'<tr><td><input type="checkbox" name="done_{i}" {"checked" if it.get("done") else ""}></td>'
            f'<td>{esc(it["item"])}</td><td><input name="note_{i}" value="{esc(it.get("note", ""))}" '
            f'style="width:100%"></td></tr>' for i, it in enumerate(items))
        body = f"""<div class="card"><form method="post" action="/checklist?year={year}">{self.csrf(sess)}
<table><tr><th>Got it</th><th>Document</th><th>Note</th></tr>{rows}
<tr><td></td><td colspan=2><input name="new_item" placeholder="Add another item" style="width:100%"></td></tr>
</table><p><button>Save</button></p></form></div>
<div class="card"><p>Not sure what you need? <a href="/interview?year={year}">Answer a few questions</a> and the
documents that apply to you are added here.</p></div>"""
        self.page("Checklist", body, sess)

    def interview(self, sess):
        year = self.year()
        saved = interview.load_answers(year)
        rows = ""
        for key, question, _ in interview.QUESTIONS:
            def radio(v, label):
                checked = "checked" if saved.get(key) == v else ""
                return f'<label><input type="radio" name="{key}" value="{v}" {checked}> {label}</label>'
            rows += f"<tr><td>{esc(question)}</td><td style='white-space:nowrap'>{radio('yes', 'Yes')} {radio('no', 'No')}</td></tr>"
        body = f"""<div class="card"><p>Questions about {year}. Each yes adds the documents you will need to your
checklist. Nothing is removed from the checklist if you change an answer later.</p>
<form method="post" action="/interview?year={year}">{self.csrf(sess)}<table>{rows}</table>
<p><button>Save and update the checklist</button></p></form></div>"""
        self.page("Checklist questions", body, sess)

    def queue(self, year: int) -> list[dict]:
        return extract.load_queue(year)

    def review(self, sess):
        year = self.year()
        items = self.queue(year)
        pending = [i for i in items if i.get("status") == "pending" and i.get("form") != ai.FORM]
        suggestions = [i for i in items if i.get("status") == "pending" and i.get("form") == ai.FORM]
        host = (self.headers.get("Host") or "localhost").split(":")[0]
        marks = highlights.load(year)
        rows = ""
        for i in pending:
            doc = esc(i.get("document", ""))
            if i.get("doc_id"):
                doc = (f'<a href="http://{esc(host)}:8000/documents/{int(i["doc_id"])}/details" '
                       f'target="_blank" rel="noopener">{doc}</a>')
            note = f'<br><span class="warn">{esc(i["note"])}</span>' if i.get("note") else ""
            hl = marks.get("item:" + i["id"])
            rows += (f"<tr{self.hl_style(hl)}><td>{doc}<br><span class='mute'>{esc(i.get('form', ''))}</span></td>"
                     f"<td>{esc(i.get('field', ''))}{note}</td><td>"
                     f'<form method="post" action="/review?year={year}" class="inline">{self.csrf(sess)}'
                     f'<input type="hidden" name="id" value="{esc(i["id"])}">'
                     f'<input name="value" value="{esc(i.get("value", ""))}" size="11" inputmode="decimal"> '
                     f'{self.person_select(current=i.get("person", ""))} '
                     f'<button name="do" value="approve">Approve</button> '
                     f'<button name="do" value="reject" class="plain">Reject</button></form>'
                     f'{self.hl_widget(sess, "item:" + i["id"], i.get("document", "") + ", " + i.get("field", ""), hl, "/review")}</td></tr>')
        done = len(items) - len(pending)
        body = f"""<div class="card"><p>Amounts read from your W-2, 1099 and SSA-1099 documents wait here.
Compare each one with the paper form, fix it if needed, then approve it. Only approved amounts appear on the
Income page.</p>
<p>{self.button(sess, "/read-numbers", "Read amounts from documents in Paperless")}</p>{self.job_note("read")}
<table><tr><th>Document</th><th>Box</th><th>Amount</th></tr>
{rows or "<tr><td colspan=3 class='mute'>Nothing waiting.</td></tr>"}
</table><p class="mute">{done} already reviewed. Reading uses fixed rules, not AI, and can miss boxes or misread
blurry scans. Check every amount.</p></div>{self.ai_section(sess, year, suggestions, host)}"""
        self.page("Review queue", body, sess)

    def ai_section(self, sess, year: int, suggestions: list[dict], host: str) -> str:
        rows = ""
        for i in suggestions:
            options = "".join(f'<option {"selected" if t == i.get("box") else ""}>{esc(t)}</option>'
                              for t in ai.RECEIPT_TYPES)
            doc = (f'<a href="http://{esc(host)}:8000/documents/{int(i["doc_id"])}/details" target="_blank" '
                   f'rel="noopener">{esc(i.get("document", ""))}</a>')
            rows += (f'<tr><td>{doc}<br><span class="mute">{esc(i.get("field", ""))}</span></td><td><form method="post" action="/ai-review?year={year}" class="inline">'
                     f'{self.csrf(sess)}<input type="hidden" name="id" value="{esc(i["id"])}">'
                     f'<select name="category">{options}</select> <input name="value" value="{esc(i.get("value", ""))}" '
                     f'size="10" placeholder="total" inputmode="decimal"> <button name="do" value="approve">Approve</button> '
                     f'<button name="do" value="reject" class="plain">Reject</button></form></td></tr>')
        return f"""<div class="card"><h2>Receipt totals to approve</h2>
<p>New receipts are sorted by themselves: their type, date and tax year are set in Paperless (see
<a href="/receipts?year={year}">Receipts</a>). Their totals wait here. Approving adds the total to Deductions.</p>
<p>{self.button(sess, "/receipts", "Sort new receipts now", {"do": "sort", "back": "review"})}</p>{self.job_note("sort")}
<table><tr><th>Document</th><th>Type and total</th></tr>
{rows or "<tr><td colspan=2 class='mute'>No receipt totals waiting.</td></tr>"}</table>
<p class="mute">It looks at up to {ai.MAX_PER_RUN} documents each time. On the Pi each one takes about 10 to 60 seconds.</p></div>"""

    def totals_table(self, sess, groups: list[dict]) -> str:
        rows = ""
        for g in groups:
            docs = ""
            for d in g["documents"]:
                remove = (" " + self.button(sess, "/by-hand", "Remove", {"id": d["id"], "do": "remove"}, plain=True)
                          if d.get("by_hand") else "")
                docs += f"<li>{esc(d['document'])}: {esc(d['value'])}{remove}</li>"
            rows += (f"<tr><td>{esc(g['form'])}</td><td><details><summary>{esc(g['field'])}</summary>"
                     f"<ul>{docs}</ul></details></td><td style='text-align:right'><b>{g['total']:,.2f}</b></td></tr>")
        return (f'<table><tr><th>Form</th><th>Box</th><th style="text-align:right">Total</th></tr>'
                f'{rows or "<tr><td colspan=3 class=mute>No approved amounts yet.</td></tr>"}</table>')

    def compare_table(self, year: int, kind: str) -> str:
        rows = insights.compare(year, kind)
        if not rows:
            return ""
        def cell(v):
            return f"{v:,.2f}" if v is not None else "<span class=mute>none</span>"
        def change(r):
            if r["change"] is None:
                return "<td></td>"
            cls = "warn" if abs(r["change"]) >= 25 else "mute"
            return f"<td style='text-align:right' class='{cls}'>{r['change']:+d}%</td>"
        body = "".join(
            f"<tr><td>{esc(r['form'])}</td><td>{esc(r['field'])}</td>"
            f"<td style='text-align:right'>{cell(r['last'])}</td><td style='text-align:right'>{cell(r['this'])}</td>"
            f"{change(r)}</tr>" for r in rows)
        return (f'<div class="card"><h2>Compared with {year - 1}</h2><table><tr><th>Form</th><th>Box</th>'
                f'<th style="text-align:right">{year - 1}</th><th style="text-align:right">{year}</th>'
                f'<th style="text-align:right">Change</th></tr>{body}</table><p class="mute">Changes of 25% or more'
                ' are marked. They are often fine, but worth a second look.</p></div>')

    def pending_note(self, year: int) -> str:
        pending = sum(1 for i in self.queue(year) if i.get("status") == "pending")
        return (f'<p class="warn">{pending} amounts still wait in the <a href="/review?year={year}">review queue</a>'
                " and are not counted here.</p>") if pending else ""

    def deductions(self, sess):
        year = self.year()
        options = "".join(f"<option>{esc(c)}</option>" for c in extract.HAND_CATEGORIES)
        person, filter_html = self.person_filter("/deductions", year)
        body = f"""<div class="card">{filter_html}{self.pending_note(year)}{self.totals_table(sess, extract.income_summary(year, "deduction", person))}
<p class="mute">1098 and 1098-T amounts come from the review queue. Add receipts and gifts below.</p></div>
{self.compare_table(year, "deduction")}
<div class="card"><h2>Add an amount by hand</h2><form method="post" action="/by-hand?year={year}">{self.csrf(sess)}
<p><select name="category">{options}</select> <input name="description" placeholder="What it was, e.g. Red Cross gift"
size="28"> <input name="amount" placeholder="0.00" size="10" inputmode="decimal"> {self.person_select()}
<button>Add</button></p></form>
<p class="mute">Keep the receipt in TaxVault under 03-Receipts or 02-Deductions.</p></div>"""
        self.page("Deductions", body, sess)

    def ledger(self, sess):
        year = self.year()
        led = ledger.summary(year)
        def rows(items):
            return "".join(f"<tr><td>{esc(r['account'])}</td><td style='text-align:right'>{r['total']:,.2f}</td></tr>"
                           for r in items)
        problems = "".join(f'<p class="bad">{esc(p)}</p>' for p in led["problems"])
        table = (f"<table><tr><th>Account</th><th style='text-align:right'>Total</th></tr>{rows(led['income'])}"
                 f"{rows(led['expenses'])}</table><p class='mute'>From {esc(', '.join(led['files']))}."
                 f" {led['skipped']} lines from other years or without an amount were left out.</p>"
                 if led["files"] else "<p class='mute'>No GnuCash export for this year yet.</p>")
        body = f"""<div class="card">{problems}{table}</div>
<div class="card"><h2>Add a GnuCash export</h2><p>In GnuCash choose <b>File &gt; Export &gt; Export Transactions
to CSV</b>, pick all accounts and the dates of {year}, then add the file here.</p>
<form method="post" action="/ledger?year={year}" enctype="multipart/form-data">{self.csrf(sess)}
<input type="file" name="files" accept=".csv"> <button>Add</button></form>
<p class="mute">Saved in <code>{esc(ledger.ledger_dir(year))}</code>. Totals are also written there as
<code>{ledger.OUTPUT_PREFIX}{year}.csv</code> for LibreOffice Calc.</p></div>"""
        self.page("Ledger", body, sess)

    def summary(self, sess):
        year = self.year()
        pdf = config.vault_path() / str(year) / "08-Workpapers" / f"summary-{year}.pdf"
        link = (f' <a class="btn" href="/summary.pdf?year={year}">Download the PDF</a>' if pdf.exists() else "")
        preview = summary.build_html(year)
        inner = preview[preview.index("<body>") + 6:preview.index("</body>")]
        printer = config.load_settings().get("printer")
        print_btn = (" " + self.button(sess, "/print", f"Print it on {printer}", {"what": "summary"}, plain=True)
                     if pdf.exists() and printer else "")
        body = f"""<div class="card"><p>{self.button(sess, "/summary", "Make the summary PDF")}{link}{print_btn}</p>{self.job_note("print")}
{self.job_note("summary")}<p class="mute">Saved in 08-Workpapers. Print it or keep it with your return.</p></div>
<div class="card">{inner}</div>"""
        self.page("Summary", body, sess)

    def summary_pdf(self, sess):
        year = self.year()
        pdf = config.vault_path() / str(year) / "08-Workpapers" / f"summary-{year}.pdf"
        if not pdf.exists():
            return self.send("<p>No PDF yet.</p>", 404)
        data = pdf.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Disposition", f'attachment; filename="tax-summary-{year}.pdf"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def income(self, sess):
        year = self.year()
        person, filter_html = self.person_filter("/income", year)
        groups = extract.income_summary(year, "income", person)
        rows = ""
        for g in groups:
            docs = "".join(f"<li>{esc(d['document'])}: {esc(d['value'])}</li>" for d in g["documents"])
            rows += (f"<tr><td>{esc(g['form'])}</td><td><details><summary>{esc(g['field'])}</summary>"
                     f"<ul>{docs}</ul></details></td><td style='text-align:right'><b>{g['total']:,.2f}</b></td></tr>")
        pending = sum(1 for i in self.queue(year) if i.get("status") == "pending")
        wait = (f'<p class="warn">{pending} amounts still wait in the <a href="/review?year={year}">review queue</a>'
                " and are not counted here.</p>") if pending else ""
        body = f"""<div class="card">{filter_html}{wait}<table><tr><th>Form</th><th>Box</th><th style="text-align:right">
Total</th></tr>{rows or "<tr><td colspan=3 class='mute'>No approved amounts yet.</td></tr>"}</table>
<p class="mute">Totals of the amounts you approved, added up across documents. This is a worksheet for
entering your return, not a tax calculation.</p></div>{self.compare_table(year, "income")}
{self.estimated_section(sess, year)}"""
        self.page("Income", body, sess)

    def mileage(self, sess):
        year = self.year()
        trips = [t for t in insights.load_mileage(year) if not t.get("removed")]
        rows = "".join(
            f"<tr><td>{esc(t['date'])}</td><td>{esc(t['purpose'])}</td><td>{esc(t['trip'])}</td>"
            f"<td style='text-align:right'>{esc(t['miles'])}</td><td>"
            f"{self.button(sess, '/mileage', 'Remove', {'do': 'remove', 'id': t['id']}, plain=True)}</td></tr>"
            for t in reversed(trips))
        totals = "".join(f"<tr><td>{esc(k)}</td><td style='text-align:right'><b>{v:,.1f}</b></td></tr>"
                         for k, v in insights.mileage_totals(year).items() if v)
        options = "".join(f"<option>{esc(p)}</option>" for p in insights.MILEAGE_PURPOSES)
        default_day = datetime.date.today().isoformat() if datetime.date.today().year == year else f"{year}-01-01"
        body = f"""<div class="card"><h2>Add a trip</h2><form method="post" action="/mileage?year={year}">
{self.csrf(sess)}<p><input type="date" name="date" value="{default_day}"> <select name="purpose">{options}</select>
<input name="trip" placeholder="Where and why, e.g. Client visit, Albany" size="30">
<input name="miles" placeholder="Miles" size="7" inputmode="decimal"> <button>Add</button></p></form>
<p class="mute">Saved as a spreadsheet file: <code>{esc(insights.mileage_path(year))}</code></p></div>
<div class="card"><h2>Total miles</h2><table>{totals or "<tr><td class=mute>No trips yet.</td></tr>"}</table>
<p class="mute">Miles only. Look up the IRS rate for {year} when you file.</p></div>
<div class="card"><h2>Trips</h2><table><tr><th>Date</th><th>Purpose</th><th>Trip</th><th style="text-align:right">
Miles</th><th></th></tr>{rows or "<tr><td colspan=5 class=mute>None yet.</td></tr>"}</table></div>
{self.perdiem_section(sess, year)}"""
        self.page("Travel", body, sess)

    def ifta_page(self, sess):
        year = self.year()
        q = self.query()
        quarter = int(q["q"]) if q.get("q", "") in ("1", "2", "3", "4") else (datetime.date.today().month - 1) // 3 + 1
        truck = q.get("truck", "")
        trucks = ifta.trucks(year)
        if truck not in trucks:
            truck = ""
        default_start, default_end = ifta.default_irp_period(year)
        try:
            irp_start = datetime.date.fromisoformat(q.get("irp_start", "")) if q.get("irp_start") else default_start
            irp_end = datetime.date.fromisoformat(q.get("irp_end", "")) if q.get("irp_end") else default_end
        except ValueError:
            irp_start, irp_end = default_start, default_end
        rep = ifta.ifta_report(year, quarter, truck)
        irp = ifta.irp_report(irp_start, irp_end, truck)
        states = "".join(f"<option>{c}</option>" for c in ifta.ALL)
        today = datetime.date.today().isoformat()
        truck_opts = "".join(f'<option {"selected" if t == truck else ""}>{esc(t)}</option>' for t in trucks)

        def num(v, digits=1):
            return "" if v is None else f"{v:,.{digits}f}"
        ifta_rows = "".join(
            f"<tr><td>{r['jurisdiction']}{'' if r['member'] else ' <span class=mute>(not IFTA)</span>'}</td>"
            f"<td style='text-align:right'>{num(r['miles'])}</td><td style='text-align:right'>{num(r['taxable_miles'])}</td>"
            f"<td style='text-align:right'>{num(r['taxable_gallons'], 3)}</td><td style='text-align:right'>{num(r['paid_gallons'], 3)}</td>"
            f"<td style='text-align:right'><b>{num(r['net_gallons'], 3)}</b></td></tr>" for r in rep["rows"])
        irp_rows = "".join(
            f"<tr><td>{r['jurisdiction']}{'' if r['member'] else ' <span class=mute>(not IRP)</span>'}</td>"
            f"<td style='text-align:right'>{num(r['miles'])}</td><td style='text-align:right'>{r['percent']:.2f}%</td></tr>"
            for r in irp["rows"])
        recent = sorted(
            [("miles", r) for r in ifta.load(year, "miles") if not r.get("removed")]
            + [("fuel", r) for r in ifta.load(year, "fuel") if not r.get("removed")],
            key=lambda x: x[1]["date"], reverse=True)[:30]
        recent_rows = "".join(
            f"<tr><td>{esc(r['date'])}</td><td>{esc(r['truck'])}</td><td>{esc(r['jurisdiction'])}</td><td>"
            + (f"{esc(r['miles'])} miles" if kind == "miles" else f"{esc(r['gallons'])} gal")
            + f"</td><td>{esc(r.get('trip') or r.get('vendor') or '')}</td><td>"
            + self.button(sess, "/ifta", "Remove", {"do": "remove", "kind": kind, "id": r["id"]}, plain=True)
            + "</td></tr>" for kind, r in recent)
        quarters = "".join(f'<option value="{n}" {"selected" if n == quarter else ""}>Q{n}</option>' for n in (1, 2, 3, 4))
        default_truck = truck or (trucks[0] if trucks else "Truck 1")
        body = f"""{self.fuel_suggestions_card(sess, year, default_truck)}{self.trip_import_card(sess, year, default_truck)}
<div class="card"><h2>Add miles</h2><form method="post" action="/ifta?year={year}">{self.csrf(sess)}
<input type="hidden" name="do" value="miles"><p><input type="date" name="date" value="{today}">
<input name="truck" placeholder="Truck" size="8" value="{esc(truck or (trucks[0] if trucks else 'Truck 1'))}">
<select name="jurisdiction">{states}</select> <input name="miles" placeholder="Miles" size="7" inputmode="decimal">
<input name="taxable" placeholder="Taxable (if less)" size="10" inputmode="decimal">
<input name="trip" placeholder="Trip" size="16"> <button>Add</button></p></form>
<h2>Add fuel bought</h2><form method="post" action="/ifta?year={year}">{self.csrf(sess)}
<input type="hidden" name="do" value="fuel"><p><input type="date" name="date" value="{today}">
<input name="truck" placeholder="Truck" size="8" value="{esc(truck or (trucks[0] if trucks else 'Truck 1'))}">
<select name="jurisdiction">{states}</select> <input name="gallons" placeholder="Gallons" size="7" inputmode="decimal">
<input name="cost" placeholder="Cost" size="8" inputmode="decimal"> <input name="vendor" placeholder="Where" size="14">
<button>Add</button></p></form><p class="mute">Enter miles per state from your trip sheets or ELD, and every fuel
receipt. Keep the receipts in 10-Trucking/Fuel.</p></div>
<div class="card"><form method="get" action="/ifta"><input type="hidden" name="year" value="{year}">
<select name="q">{quarters}</select> <select name="truck"><option value="">All trucks</option>{truck_opts}</select>
<button class="plain">Show</button></form>
<h2>IFTA {year} Q{quarter} ({rep["start"]} to {rep["end"]}, due {rep["due"]})</h2>
<p>Total miles <b>{num(rep["total_miles"])}</b>, total gallons <b>{num(rep["total_gallons"], 3)}</b>,
fleet MPG <b>{rep["mpg"] if rep["mpg"] else "n/a"}</b></p>
<table><tr><th>State</th><th style="text-align:right">Miles</th><th style="text-align:right">Taxable miles</th>
<th style="text-align:right">Taxable gal</th><th style="text-align:right">Tax-paid gal</th>
<th style="text-align:right">Net taxable gal</th></tr>{ifta_rows or "<tr><td colspan=6 class=mute>No entries this quarter.</td></tr>"}</table>
<p class="mute">Net taxable gallons times each state's rate for this quarter (IFTA tax rate matrix at iftach.org)
gives the tax or credit. A negative number is a credit. This page does not use tax rates.</p></div>
<div class="card"><h2>IRP miles by state</h2><form method="get" action="/ifta"><input type="hidden" name="year" value="{year}">
<input type="hidden" name="q" value="{quarter}"><input type="hidden" name="truck" value="{esc(truck)}">
From <input type="date" name="irp_start" value="{irp_start}"> to <input type="date" name="irp_end" value="{irp_end}">
<button class="plain">Show</button></form><p>Total <b>{num(irp["total_miles"])}</b> miles.</p>
<table><tr><th>State</th><th style="text-align:right">Miles</th><th style="text-align:right">Share</th></tr>
{irp_rows or "<tr><td colspan=3 class=mute>No miles in this period.</td></tr>"}</table>
<p class="mute">IRP renewals usually use July 1 to June 30 of the year before. Check the period on your renewal notice.</p>
<p>{self.button(sess, "/ifta", "Save these reports as spreadsheet files", {"do": "save", "truck": truck})}</p></div>
<div class="card"><h2>Latest entries</h2><table><tr><th>Date</th><th>Truck</th><th>State</th><th>Amount</th><th></th><th></th></tr>
{recent_rows or "<tr><td colspan=6 class=mute>None yet.</td></tr>"}</table></div>"""
        self.page("IFTA / IRP", body, sess)

    def fuel_suggestions_card(self, sess, year: int, truck: str) -> str:
        waiting = ifta.pending_fuel(year)
        if not waiting:
            return ""
        host = (self.headers.get("Host") or "localhost").split(":")[0]
        rows = ""
        for r in waiting:
            states = "".join(f'<option {"selected" if c == r.get("jurisdiction") else ""}>{c}</option>' for c in ifta.ALL)
            pick = "" if r.get("jurisdiction") else '<option value="" selected>State?</option>'
            doc = (f'<a href="http://{esc(host)}:8000/documents/{int(r["doc_id"])}/details" target="_blank" '
                   f'rel="noopener">{esc(r["title"])}</a>')
            rows += (f'<tr><td>{doc}</td><td><form method="post" action="/ifta?year={year}" class="inline">{self.csrf(sess)}'
                     f'<input type="hidden" name="id" value="{esc(r["id"])}">'
                     f'<input type="date" name="date" value="{esc(r.get("date") or "")}" required> '
                     f'<input name="truck" value="{esc(truck)}" size="8"> <select name="jurisdiction">{pick}{states}</select> '
                     f'<input name="gallons" value="{esc(r.get("gallons") or "")}" placeholder="Gallons" size="7" inputmode="decimal"> '
                     f'<input name="cost" value="{esc(r.get("cost") or "")}" placeholder="Cost" size="8" inputmode="decimal"> '
                     f'<button name="do" value="fuel-accept">Add to fuel log</button> '
                     f'<button name="do" value="fuel-skip" class="plain">Skip</button></form></td></tr>')
        return f"""<div class="card"><h2>Fuel from your receipts ({len(waiting)})</h2>
<p>These truck fuel receipts were sorted by themselves. The state and gallons were read from the receipt: check
them against the paper, fix anything wrong, then press Add to fuel log. Nothing is counted before you do.</p>
<table><tr><th>Receipt</th><th>Date, truck, state, gallons, cost</th></tr>{rows}</table></div>"""

    def trip_import_card(self, sess, year: int, truck: str) -> str:
        preview = trips.load_preview()
        if preview:
            rows = "".join(f"<tr><td>{esc(r['date'])}</td><td>{esc(r['jurisdiction'])}</td>"
                           f"<td style='text-align:right'>{r['miles']:,.1f}</td></tr>" for r in preview["rows"])
            outside = sum(r["miles"] for r in preview.get("outside", []))
            notes = []
            if outside:
                notes.append(f"{outside:,.1f} miles were outside the U.S. state map (Canada, Mexico or water). "
                             "Add those by hand below.")
            if preview.get("gaps"):
                notes.append(f"The GPS track has {preview['gaps']} gap(s) longer than {trips.MAX_GAP_MILES} miles. "
                             "Those miles are not counted: compare the total with your odometer.")
            if preview.get("skipped"):
                notes.append(f"{len(preview['skipped'])} line(s) could not be read (lines "
                             + ", ".join(map(str, preview["skipped"][:10])) + ").")
            note_html = "".join(f"<p class='warn'>{esc(n)}</p>" for n in notes)
            return f"""<div class="card"><h2>Check the imported miles</h2>
<p>From <b>{esc(preview.get("file", ""))}</b>: <b>{preview["total"]:,.1f}</b> miles. Compare them with your trip
sheet or odometer. Nothing is added until you press Add these miles.</p>{note_html}
<table><tr><th>Date</th><th>State</th><th style="text-align:right">Miles</th></tr>
{rows or "<tr><td colspan=3 class=mute>No miles found.</td></tr>"}</table>
<form method="post" action="/ifta?year={year}">{self.csrf(sess)}<p>Truck <input name="truck" value="{esc(truck)}" size="8">
<button name="do" value="import-add">Add these miles</button>
<button name="do" value="import-cancel" class="plain">Cancel</button></p></form></div>"""
        map_line = ("" if trips.have_map() else
                    f"<p class='mute'>For GPS files the free U.S. state map is needed once (about 1 MB, from the "
                    f"Census Bureau): {self.button(sess, '/ifta', 'Get the state map', {'do': 'get-map'}, plain=True)}</p>"
                    f"{self.job_note('maps')}")
        return f"""<div class="card"><h2>Import trip miles</h2>
<form method="post" action="/ifta?year={year}" enctype="multipart/form-data">{self.csrf(sess)}
<input type="hidden" name="do" value="import"><p><input type="file" name="file" accept=".gpx,.csv,.txt">
Day (for GPS files without times) <input type="date" name="day" value="{datetime.date.today().isoformat()}">
<button>Read the file</button></p></form>
<p class="mute">A CSV with miles per state from your trip app or ELD, or a GPX track from a GPS app. You check
the miles before they are added.</p>{map_line}</div>"""

    def perdiem_estimate(self, year: int) -> str:
        e = perdiem.estimate(year)
        if not e["amount"] and not e["unknown_days"]:
            return ""
        unknown = (f' <span class="warn">{e["unknown_days"]} days fall after the newest rate the suite knows; '
                   "add the new IRS rate in a suite update.</span>") if e["unknown_days"] else ""
        return (f"<p>At the IRS special transportation rate ({esc(', '.join(e['notices']))}): about "
                f"<b>{e['amount']:,.2f}</b> for meals and incidentals.{unknown}</p><p class='warn'>Check the rate every year: "
                f"it was last checked on {e['checked']}. Drivers under DOT hours-of-service rules may deduct 80% of it "
                "if they are self-employed; ask whoever prepares the return.</p>")

    def model_options(self, current: str) -> str:
        names = dict(hermes.MODELS)
        if current not in names:
            names[current] = {"label": current}
        return "".join(f'<option value="{esc(k)}" {"selected" if k == current else ""}>{esc(v["label"])}</option>'
                       for k, v in names.items())

    def ai_status_html(self, s: dict) -> str:
        ai = stack.ollama_status(s)
        if not ai["running"]:
            return '<p class="bad">The local AI (Ollama) is not running or not installed.</p>'
        have = set(ai["models"])
        rows = "".join(
            f"<li>{esc(m)}: {'downloaded' if m in have else '<span class=warn>not downloaded</span>'}</li>"
            for m in dict.fromkeys([s["ollama_model"], s["assistant_model"]]))
        herm = "Hermes is installed." if hermes.installed() else "Hermes is not installed yet."
        return f"<ul>{rows}</ul><p>{herm}</p>"

    def renewals_page(self, sess):
        rows = ""
        for r in family.renewals():
            cls = {"expired": "bad", "soon": "warn"}.get(r["state"], "")
            when = (f"expired {-r['days']} days ago" if r["days"] < 0 else f"in {r['days']} days")
            rows += (f"<tr><td>{esc(r['kind'])}<br><span class=mute>{esc(r['name'])}</span></td><td>{esc(r['person'])}</td>"
                     f"<td class='{cls}'>{esc(r['expires'])}<br>{when}</td><td>"
                     f'<form method="post" action="/renewals?year={self.year()}" class="inline">{self.csrf(sess)}'
                     f'<input type="hidden" name="do" value="renew"><input type="hidden" name="id" value="{esc(r["id"])}">'
                     '<input type="date" name="expires" required> <button class="plain">Renewed</button></form> '
                     + self.button(sess, "/renewals", "Remove", {"do": "remove", "id": r["id"]}, plain=True)
                     + f"</td><td class=mute>{esc(r['note'])}</td></tr>")
        kinds = "".join(f"<option>{esc(k)}</option>" for k in family.RENEWAL_KINDS)
        body = f"""<div class="card"><h2>Add something that expires</h2>
<form method="post" action="/renewals?year={self.year()}">{self.csrf(sess)}<input type="hidden" name="do" value="add">
<p><select name="kind">{kinds}</select> <input name="name" placeholder="Which one, e.g. Truck 1 or policy number"
size="24"> {self.person_select(blank="Who (if a person)")} Expires <input type="date" name="expires">
<input name="note" placeholder="Note" size="16"> <button>Save</button></p></form>
<p class="mute">Home shows a reminder 30 days before each date.</p></div>
<div class="card"><table><tr><th>What</th><th>Who</th><th>Expires</th><th></th><th>Note</th></tr>
{rows or "<tr><td colspan=5 class=mute>Nothing yet.</td></tr>"}</table></div>"""
        self.page("Renewals", body, sess)

    def farm_page(self, sess):
        year = self.year()
        inv = family.farm_inventory(year)
        inv_rows = "".join(
            f"<tr><td>{esc(i['kind'])}</td><td>{esc(i['item'])}</td><td style='text-align:right'>{i['count']:g} {esc(i['unit'])}</td>"
            f"<td style='text-align:right'>{i['sold']:g}</td><td style='text-align:right'>{i['sales']:,.2f}</td>"
            f"<td style='text-align:right'>{i['bought']:,.2f}</td></tr>" for i in inv)
        log_rows = "".join(
            f"<tr><td>{esc(r['date'])}</td><td>{esc(r['item'])}</td><td>{esc(r['change'])}</td>"
            f"<td>{esc(r['quantity'])} {esc(r['unit'])}</td><td>{esc(r['amount'])}</td><td>{esc(r['note'])}</td><td>"
            + self.button(sess, "/farm", "Remove", {"do": "remove", "id": r["id"]}, plain=True) + "</td></tr>"
            for r in reversed(family.farm_entries(year)[-40:]))
        changes = "".join(f"<option>{c}</option>" for c in family.FARM_CHANGES)
        units = "".join(f"<option>{u}</option>" for u in family.FARM_UNITS)
        rec = family.hobby_record().get(str(year), {})

        def box(key, label):
            return f'<label><input type="checkbox" name="{key}" {"checked" if rec.get(key) else ""}> {label}</label><br>'
        pyears = family.profit_years(year)
        today = datetime.date.today().isoformat() if datetime.date.today().year == year else f"{year}-01-01"
        body = f"""<div class="card"><h2>Add to the farm log</h2><form method="post" action="/farm?year={year}">{self.csrf(sess)}
<input type="hidden" name="do" value="add"><p><input type="date" name="date" value="{today}">
<select name="kind"><option>Livestock</option><option>Crop</option></select>
<input name="item" placeholder="e.g. Angus cattle, Corn, Eggs" size="20"> <select name="change">{changes}</select>
<input name="quantity" placeholder="How many" size="7" inputmode="decimal"> <select name="unit">{units}</select>
<input name="amount" placeholder="Price (if sold or bought)" size="16" inputmode="decimal">
<input name="note" placeholder="Note" size="12"> <button>Add</button></p></form></div>
<div class="card"><h2>{year} totals</h2><table><tr><th>Kind</th><th>Item</th><th style="text-align:right">On hand</th>
<th style="text-align:right">Sold</th><th style="text-align:right">Sales</th><th style="text-align:right">Bought for</th></tr>
{inv_rows or "<tr><td colspan=6 class=mute>Nothing logged.</td></tr>"}</table>
<p class="mute">On hand counts only this year's log. Start each year with a Count correction for each herd or bin.</p></div>
<div class="card"><h2>Hobby or business record for {year}</h2><form method="post" action="/farm?year={year}">{self.csrf(sess)}
<input type="hidden" name="do" value="hobby"><p>Hours worked <input name="hours" value="{esc(rec.get('hours', ''))}" size="6">
Farm income <input name="income" value="{esc(rec.get('income', ''))}" size="9"> Farm expenses
<input name="expenses" value="{esc(rec.get('expenses', ''))}" size="9"></p><p>{box("separate_account", "Separate bank account for the farm")}
{box("business_plan", "Written plan to make a profit")}{box("records_kept", "Complete records kept, like a business")}
{box("advice_sought", "Got advice from experts (extension office, vet, accountant)")}</p>
<p><input name="note" value="{esc(rec.get('note', ''))}" placeholder="What changed this year to improve profit" size="50"></p>
<p><button>Save</button></p></form>
<p>Profit in {len(pyears["profit"])} of the {len(pyears["years"])} recorded years out of the last five.</p>
<p class="mute">The IRS looks at how the farm is run, not just profit. Making a profit in 3 of 5 years is one of the
things it considers. Whether this farm is a hobby or a business is a question for whoever prepares the return.</p></div>
<div class="card"><h2>Log</h2><table><tr><th>Date</th><th>Item</th><th>What</th><th>How many</th><th>Price</th><th>Note</th><th></th></tr>
{log_rows or "<tr><td colspan=7 class=mute>Nothing yet.</td></tr>"}</table></div>"""
        self.page("Farm", body, sess)

    def keep_page(self, sess):
        rows = "".join(
            f"<tr><td>{r['year']}</td><td>{esc(r['filed'] or 'not in 06-Filed-Return yet')}</td>"
            f"<td class='{'ok' if r['past_three'] else 'mute'}'>{r['three']}</td>"
            f"<td class='{'ok' if r['past_seven'] else 'mute'}'>{r['seven']}</td></tr>" for r in family.retention())
        body = f"""<div class="card"><p>When a year's papers may usually be shredded. The suite never deletes anything;
this is only a guide.</p><table><tr><th>Tax year</th><th>Return filed</th><th>Usually OK after</th>
<th>Safest after</th></tr>{rows or "<tr><td colspan=4 class=mute>No years yet.</td></tr>"}</table>
<ul class="mute"><li>Usually 3 years after filing; 6 years if income was left off by more than 25%; 7 years for a
bad debt or worthless securities.</li><li>Keep filed returns themselves for good.</li><li>Keep records for trucks,
equipment, land and buildings until 3 years after you sell them.</li><li>Keep payroll records for farm help at least
4 years.</li></ul></div>"""
        self.page("Keep or shred", body, sess)

    def trucks_page(self, sess):
        rows = ""
        for r in records.f2290_status():
            miles = (f"{r['miles']:,.0f} of {r['limit']:,}" if r["limit"] else f"{r['miles']:,.0f}")
            sched = esc(r["schedule1"]) if r["schedule1"] else (
                f'<form method="post" action="/trucks?year={self.year()}" class="inline">{self.csrf(sess)}'
                f'<input type="hidden" name="do" value="schedule1"><input type="hidden" name="id" value="{esc(r["id"])}">'
                '<input type="date" name="date" required> <button class="plain">Got it</button></form>')
            cls = "bad" if "Overdue" in r["note"] or "Went over" in r["note"] else "warn"
            rows += (f"<tr><td>{esc(r['truck'])}<br><span class=mute>{esc(r['vin'])}</span></td>"
                     f"<td>{esc(r['start'])} to {esc(r['end'])}</td><td>{esc(r['first_used'])}<br>due {esc(r['due'])}</td>"
                     f"<td>{esc(r['weight'])}</td><td>{esc(r['suspended'])}<br>{miles} mi</td><td>{sched}</td>"
                     f"<td class='{cls}'>{esc(r['note'])}</td><td>"
                     + self.button(sess, "/trucks", "Remove", {"do": "remove", "id": r["id"]}, plain=True) + "</td></tr>")
        body = f"""<div class="card"><h2>Add a truck's Form 2290</h2>
<form method="post" action="/trucks?year={self.year()}">{self.csrf(sess)}<input type="hidden" name="do" value="add">
<p><input name="truck" placeholder="Truck" size="8"> <input name="vin" placeholder="VIN" size="18">
First used <input type="month" name="first_used"> <input name="weight" placeholder="Weight category, e.g. V" size="14">
<select name="suspended"><option value="no">Taxed</option><option value="yes">Suspended (5,000 mi)</option>
<option value="agricultural">Suspended, farm (7,500 mi)</option></select>
Schedule 1 received <input type="date" name="schedule1"> <button>Save</button></p></form>
<p class="mute">The 2290 year runs July 1 to June 30. A truck first used in July is due August 31; later, by the
end of the next month. Keep the stamped Schedule 1 in 10-Trucking/Form-2290-HVUT. Suspended-truck miles come
from the IFTA / IRP log.</p></div>
<div class="card"><table><tr><th>Truck</th><th>Period</th><th>First used</th><th>Weight</th><th>Suspended</th>
<th>Schedule 1</th><th>Note</th><th></th></tr>{rows or "<tr><td colspan=8 class=mute>No trucks yet.</td></tr>"}</table></div>"""
        self.page("Form 2290", body, sess)

    def equipment_page(self, sess):
        items = records.assets()
        kinds = "".join(f"<option>{k}</option>" for k in records.ASSET_KINDS)
        names = "".join(f'<option value="{esc(a["id"])}">{esc(a["name"])}</option>' for a in items if not a["sold"])
        rows = ""
        for a in items:
            sold = (f"sold {esc(a['sold'])} for {float(a['sold_for']):,.2f}" if a["sold"] else
                    f'<form method="post" action="/equipment?year={self.year()}" class="inline">{self.csrf(sess)}'
                    f'<input type="hidden" name="do" value="sell"><input type="hidden" name="id" value="{esc(a["id"])}">'
                    '<input type="date" name="sold" required> <input name="sold_for" placeholder="Price" size="8" required>'
                    ' <button class="plain">Sold</button></form>')
            rows += (f"<tr><td>{esc(a['name'])}<br><span class=mute>{esc(a['kind'])}</span></td><td>{esc(a['bought'])}</td>"
                     f"<td style='text-align:right'>{float(a['cost']):,.2f}</td><td style='text-align:right'>{a['service_total']:,.2f}</td>"
                     f"<td>{sold}</td><td>" + self.button(sess, "/equipment", "Remove", {"do": "remove", "id": a["id"]}, plain=True)
                     + "</td></tr>")
        names_by_id = {a["id"]: a["name"] for a in items}
        srows = "".join(
            f"<tr><td>{esc(s['date'])}</td><td>{esc(names_by_id.get(s['asset'], '?'))}</td><td>{esc(s['meter'])}</td>"
            f"<td>{esc(s['work'])}</td><td style='text-align:right'>{float(s['cost'] or 0):,.2f}</td><td>"
            + self.button(sess, "/equipment", "Remove", {"do": "remove-service", "id": s["id"]}, plain=True) + "</td></tr>"
            for s in records.services()[:60])
        body = f"""<div class="card"><h2>Add a truck, trailer, tractor or machine</h2>
<form method="post" action="/equipment?year={self.year()}">{self.csrf(sess)}<input type="hidden" name="do" value="add">
<p><input name="name" placeholder="Name, e.g. Peterbilt 579" size="22"> <select name="kind">{kinds}</select>
Bought <input type="date" name="bought"> <input name="cost" placeholder="Cost" size="9" inputmode="decimal">
<input name="note" placeholder="Note (serial, VIN)" size="18"> <button>Save</button></p></form>
<p class="mute">Purchase dates and costs are what the return needs for depreciation. Keep the bills of sale in
09-Farm/Equipment-Purchases or 10-Trucking/Truck-Purchase-Lease.</p></div>
<div class="card"><table><tr><th>Item</th><th>Bought</th><th style="text-align:right">Cost</th>
<th style="text-align:right">Upkeep so far</th><th>Sold</th><th></th></tr>
{rows or "<tr><td colspan=6 class=mute>Nothing yet.</td></tr>"}</table></div>
<div class="card"><h2>Maintenance</h2><form method="post" action="/equipment?year={self.year()}">{self.csrf(sess)}
<input type="hidden" name="do" value="service"><p><select name="asset">{names}</select>
<input type="date" name="date"> <input name="meter" placeholder="Miles or hours" size="11">
<input name="work" placeholder="Work done, e.g. oil and filters" size="24"> <input name="cost" placeholder="Cost" size="8"
inputmode="decimal"> <button>Add</button></p></form>
<table><tr><th>Date</th><th>Item</th><th>Meter</th><th>Work</th><th style="text-align:right">Cost</th><th></th></tr>
{srows or "<tr><td colspan=6 class=mute>None yet.</td></tr>"}</table></div>"""
        self.page("Equipment", body, sess)

    def estimated_section(self, sess, year: int) -> str:
        paid = records.payments(year)
        totals = records.payment_totals(year)
        dates = "".join(f"<li>Payment {q}: {d}</li>" for q, d in records.estimated_due_dates(year))
        rows = "".join(
            f"<tr><td>{esc(p['date'])}</td><td>{esc(p['who'])}</td><td>Q{esc(p['quarter'])}</td>"
            f"<td style='text-align:right'>{float(p['amount']):,.2f}</td><td>{esc(p['confirmation'])}</td><td>"
            + self.button(sess, "/estimated", "Remove", {"do": "remove", "id": p["id"]}, plain=True) + "</td></tr>"
            for p in paid)
        return f"""<div class="card"><h2>Estimated tax payments for {year}</h2><ul>{dates}</ul>
<p class="mute">Federal due dates, moved off weekends; a holiday can move one by a day. If at least two-thirds of
income is from farming, there is a single January payment instead. Check state dates separately.</p>
<form method="post" action="/estimated?year={year}">{self.csrf(sess)}<p><input type="date" name="date">
<select name="quarter"><option value="1">Q1</option><option value="2">Q2</option><option value="3">Q3</option>
<option value="4">Q4</option></select> <select name="who"><option>Federal</option><option>State</option></select>
<input name="amount" placeholder="Amount" size="9" inputmode="decimal">
<input name="confirmation" placeholder="Confirmation number" size="18"> <button>Record payment</button></p></form>
<p>Paid so far: federal <b>{totals["Federal"]:,.2f}</b>, state <b>{totals["State"]:,.2f}</b></p>
<table><tr><th>Date</th><th>To</th><th>Quarter</th><th style="text-align:right">Amount</th><th>Confirmation</th><th></th></tr>
{rows or "<tr><td colspan=6 class=mute>None recorded.</td></tr>"}</table></div>"""

    def hl_style(self, hl: dict | None) -> str:
        return f' style="background:{highlights.CSS[hl["color"]]};color:#1d2330"' if hl else ""

    def hl_widget(self, sess, key: str, title: str, hl: dict | None, back: str) -> str:
        options = '<option value="">No highlight</option>' + "".join(
            f'<option value="{c}" {"selected" if hl and hl["color"] == c else ""}>{esc(label)}</option>'
            for c, label in highlights.COLORS.items())
        label = esc(highlights.COLORS[hl["color"]]) + (f": {esc(hl['note'])}" if hl.get("note") else "") if hl else "Highlight"
        return (f'<details><summary class="mute">{label}</summary>'
                f'<form method="post" action="/highlight?year={self.year()}">{self.csrf(sess)}'
                f'<input type="hidden" name="key" value="{esc(key)}"><input type="hidden" name="title" value="{esc(title[:200])}">'
                f'<input type="hidden" name="back" value="{esc(back)}"><select name="color">{options}</select> '
                f'<input name="note" value="{esc(hl.get("note", "") if hl else "")}" placeholder="Note (optional)" size="22"> '
                f'<button class="plain">Save</button></form></details>')

    def receipts_page(self, sess):
        year = self.year()
        kind = self.query().get("type", "")
        if kind not in ai.RECEIPT_TYPES:
            kind = ""
        marks = highlights.load(year)
        host = (self.headers.get("Host") or "localhost").split(":")[0]
        rows = ""
        for e in receipts.receipts(year, kind):
            key = f"doc:{e['doc_id']}"
            hl = marks.get(key)
            snip = e.get("snippet") or {}
            text = highlights.marked(snip.get("text", ""), snip.get("marks", []))
            doc = (f'<a href="http://{esc(host)}:8000/documents/{int(e["doc_id"])}/details" target="_blank" '
                   f'rel="noopener">{esc(e["title"])}</a>')
            rows += (f'<tr{self.hl_style(hl)}><td>{esc(e.get("date") or "no date")}</td><td>{esc(e["type"])}'
                     f'{(" <span class=mute>(" + esc(e["state"]) + ")</span>") if e.get("state") else ""}</td>'
                     f'<td style="text-align:right">{esc(e.get("total") or "")}</td><td>{doc}'
                     f'<details><summary class="mute">What was read (by {esc(e.get("how", ""))})</summary>'
                     f'<pre style="white-space:pre-wrap;font-size:.85rem">{text}</pre></details>'
                     f'{self.hl_widget(sess, key, e["title"], hl, "/receipts")}</td><td>'
                     f'{self.button(sess, "/receipts", "Undo", {"do": "undo", "doc": e["doc_id"]}, plain=True)}</td></tr>')
        types = '<option value="">All types</option>' + "".join(
            f'<option {"selected" if t == kind else ""}>{esc(t)}</option>' for t in ai.RECEIPT_TYPES)
        on = config.load_settings().get("auto_sort", True)
        body = f"""<div class="card"><p>New receipts sort themselves {"every 15 minutes" if on else "(turned off in Settings)"}:
the date, the type and the tax year are read and set in Paperless, so each receipt lands in the right year and
folder. The <mark>highlighted</mark> words show what was read. Totals are not counted until you approve them on
<a href="/review?year={year}">Check numbers</a>. Undo puts a receipt back the way it was.</p>
<p>{self.button(sess, "/receipts", "Sort new receipts now", {"do": "sort"})}</p>{self.job_note("sort")}
<form method="get" action="/receipts"><input type="hidden" name="year" value="{year}"><select name="type">{types}</select>
<button class="plain">Show</button></form>
<table><tr><th>Date</th><th>Type</th><th style="text-align:right">Total</th><th>Receipt</th><th></th></tr>
{rows or "<tr><td colspan=5 class='mute'>No receipts sorted for this year yet.</td></tr>"}</table>
<p class="mute">Highlight: yellow = check this, red = ask my preparer (listed on the packet cover), green = checked.</p></div>"""
        self.page("Receipts", body, sess)

    def act_receipts(self, form, sess):
        year = self.year()
        back = "/review" if form.get("back") == "review" else "/receipts"
        if form.get("do") == "undo" and form.get("doc", "").isdigit():
            try:
                msg = receipts.undo(year, int(form["doc"]))
            except paperless.PaperlessError as exc:
                msg = str(exc)
            return self.redirect(f"/receipts?year={year}", msg)

        def sort():
            r = receipts.auto_sort()
            return (f"Looked at {r['looked_at']} new document(s): sorted {r['sorted']}, "
                    f"{r['unsure']} unsure (sort those in Paperless), {r['not_receipts']} not receipts.")
        run_job("sort", sort)
        self.redirect(f"{back}?year={year}", "Sorting new receipts.")

    def act_highlight(self, form, sess):
        year = self.year()
        msg = highlights.set_highlight(year, form.get("key", ""), form.get("color", ""), form.get("note", ""),
                                       form.get("title", ""))
        back = form.get("back", "/receipts")
        if back not in ("/receipts", "/review"):
            back = "/receipts"
        self.redirect(f"{back}?year={year}", msg)

    def scan_card(self, sess) -> str:
        if not devices.can_scan():
            return ""
        s = config.load_settings()
        if not s.get("scanner_device"):
            return (f'<div class="card"><h2>Scan from the printer</h2><p>Pick your scanner in '
                    f'<a href="/settings?year={self.year()}">Settings</a> (Printer and scanner) first.</p></div>')
        srcs = s.get("scan_sources") or SCAN_SOURCES.get(s["scanner_device"]) or ["ADF", "ADF Duplex", "Flatbed"]
        opts = "".join(f'<option {"selected" if x == s.get("scan_source") else ""}>{esc(x)}</option>' for x in srcs)
        return f"""<div class="card"><h2>Scan from the printer</h2>
<form method="post" action="/scan?year={self.year()}">{self.csrf(sess)}
<p><label>Paper from <select name="source">{opts}</select></label>
<label><input type="checkbox" name="separate" checked> Each page is its own document (a stack of receipts)</label></p>
<p><button style="font-size:1.15rem;padding:.6rem 1.2rem">Scan</button></p></form>{self.job_note("scan")}
<p class="mute">Put the papers face up in the feeder (or one on the glass for Flatbed). Scans go straight into the
inbox; receipts then sort themselves.</p></div>"""

    def devices_card(self, sess, s: dict) -> str:
        if not devices.can_scan() and not devices.can_print():
            return ('<div class="card"><h2>Printer and scanner</h2><p>Scanning and printing tools are not installed. '
                    'Run <code>sudo apt install sane-utils sane-airscan cups</code>.</p></div>')
        found = FOUND_SCANNERS or ([{"device": s["scanner_device"], "label": s["scanner_device"]}] if s.get("scanner_device") else [])
        sc = "".join(f'<option value="{esc(d["device"])}" {"selected" if d["device"] == s.get("scanner_device") else ""}>'
                     f'{esc(d["label"][:80])}</option>' for d in found)
        prs = "".join(f'<option {"selected" if p == s.get("printer") else ""}>{esc(p)}</option>' for p in devices.printers())
        res = "".join(f'<option {"selected" if r == s.get("scan_resolution") else ""}>{r}</option>' for r in devices.RESOLUTIONS)
        modes = "".join(f'<option value="{m}" {"selected" if m == s.get("scan_mode") else ""}>'
                        f'{"Black and white (smaller)" if m == "Gray" else "Colour"}</option>' for m in devices.MODES)
        return f"""<div class="card"><h2>Printer and scanner</h2>
<p>{self.button(sess, "/devices", "Look for scanners", {"do": "find"}, plain=True)}</p>{self.job_note("find")}
<form method="post" action="/devices?year={self.year()}">{self.csrf(sess)}<input type="hidden" name="do" value="save">
<p><label>Scanner<br><select name="scanner"><option value="">None</option>{sc}</select></label></p>
<p><label>Scan quality <select name="resolution">{res}</select> dpi</label>
<label><select name="mode">{modes}</select></label></p>
<p><label>Printer<br><select name="printer"><option value="">None</option>{prs}</select></label></p>
<p><button>Save</button></p></form>
<p class="mute">Printers and scanners with AirPrint or Mopria work without drivers. If yours is not listed, check it is
on the same Wi-Fi, then press Look for scanners again. Printers appear by themselves after a minute.</p></div>"""

    def printer_care_card(self, sess, s: dict) -> str:
        if not devices.can_print():
            return ""
        printer = s.get("printer", "")
        inks = devices.ink_levels(printer) if printer and not config.DEMO else []
        if config.DEMO:
            inks = [{"name": n, "level": v, "color": c} for n, v, c in
                    (("Black", 70, "#000000"), ("Cyan", 45, "#00FFFF"), ("Magenta", 18, "#FF00FF"), ("Yellow", 60, "#FFFF00"))]
        bars = "".join(
            f'<tr><td>{esc(i["name"])}</td><td style="width:60%"><div style="border:1px solid #ccc;height:14px">'
            f'<div style="width:{int(i["level"])}%;height:14px;background:{esc(i["color"])}"></div></div></td>'
            f'<td class="{"bad" if i["level"] <= 15 else ""}">{int(i["level"])}%{" low" if i["level"] <= 15 else ""}</td></tr>'
            for i in inks)
        ink_html = (f"<table>{bars}</table>" if bars else
                    "<p class='mute'>The printer has not reported its ink levels. Check them on its screen.</p>")
        steps = "".join(f"<li><b>{esc(name)}</b><br>{esc(how)}</li>" for name, how in devices.MAINTENANCE)
        test = (self.button(sess, "/print", "Print a test page", {"what": "test"}) if printer
                else "<span class='mute'>Pick a printer above first.</span>")
        return f"""<div class="card"><h2>Printer care</h2>{ink_html}
<p>{test}</p>{self.job_note("print")}
<p class="mute">The test page shows each ink, a gray scale, fine lines for alignment and small text, so you can see
if anything is faint, streaky or crooked.</p>
<p>The printer does its own upkeep from its screen:</p><ol>{steps}</ol>
<p class="mute">These steps are for the Canon PIXMA TR8600 series. Other printers have the same jobs under
Setup or Maintenance on their screen.</p></div>"""

    def act_scan(self, form, sess):
        s = config.load_settings()
        source = form.get("source", "ADF")
        if source in (s.get("scan_sources") or SCAN_SOURCES.get(s.get("scanner_device")) or ["ADF", "ADF Duplex", "Flatbed"]):
            s["scan_source"] = source
            config.save_settings(s)
        separate = form.get("separate") == "on"
        run_job("scan", lambda: devices.scan(s.get("scanner_device", ""), s["scan_source"], int(s.get("scan_resolution", 300)),
                                             s.get("scan_mode", "Gray"), separate)["message"])
        self.redirect(f"/documents?year={self.year()}", "Scanning. Reload in a minute to see the result.")

    def act_devices(self, form, sess):
        if form.get("do") == "find":
            def find():
                found = devices.find_scanners()
                FOUND_SCANNERS[:] = found
                for d in found:
                    SCAN_SOURCES[d["device"]] = devices.sources(d["device"])
                return f"Found {len(found)} scanner(s)." + ("" if found else " Is it turned on and on the same Wi-Fi?")
            run_job("find", find)
            return self.redirect(f"/settings?year={self.year()}", "Looking for scanners. This takes up to a minute.")
        s = config.load_settings()
        known = {d["device"] for d in FOUND_SCANNERS} | {s.get("scanner_device", "")}
        if form.get("scanner", "") in known | {""}:
            if form.get("scanner", "") != s.get("scanner_device"):
                srcs = SCAN_SOURCES.get(form.get("scanner", "")) or []
                s["scan_sources"] = srcs
                s["scan_source"] = devices.default_source(srcs) if srcs else "ADF"
            s["scanner_device"] = form.get("scanner", "")
        if form.get("printer", "") in set(devices.printers()) | {""}:
            s["printer"] = form.get("printer", "")
        if form.get("resolution", "").isdigit() and int(form["resolution"]) in devices.RESOLUTIONS:
            s["scan_resolution"] = int(form["resolution"])
        if form.get("mode") in devices.MODES:
            s["scan_mode"] = form["mode"]
        config.save_settings(s)
        self.redirect(f"/settings?year={self.year()}", "Saved the printer and scanner.")

    def act_print(self, form, sess):
        year = self.year()
        printer = config.load_settings().get("printer", "")
        if form.get("what") == "test":
            run_job("print", lambda: devices.print_test_page(printer))
            return self.redirect(f"/settings?year={year}", "Sending the test page.")
        if form.get("what") == "packet":
            match = [p for p in preparer.packets(year) if p.name == form.get("file")]
            if not match:
                return self.redirect(f"/ready?year={year}", "That packet was not found.")

            def job():
                pdf = devices.packet_pdf(str(match[0]))
                try:
                    return devices.print_file(str(pdf), printer)
                finally:
                    shutil.rmtree(pdf.parent, ignore_errors=True)  # the temporary copy only
            run_job("print", job)
            return self.redirect(f"/ready?year={year}", "Sending to the printer.")
        pdf = config.vault_path() / str(year) / "08-Workpapers" / f"summary-{year}.pdf"
        run_job("print", lambda: devices.print_file(str(pdf), printer))
        self.redirect(f"/summary?year={year}", "Sending to the printer.")

    def more_page(self, sess):
        year = self.year()
        cards = "".join(
            f'<div class="card more"><h2>{esc(group)}</h2>'
            + "".join(f'<p><a href="{href}?year={year}">{esc(name)}</a><br><span class="mute">{esc(desc)}</span></p>'
                      for href, name, desc in items) + "</div>"
            for group, items in MORE)
        self.page("More", f'<div class="grid">{cards}</div>', sess)

    def capture_page(self, sess):
        body = f"""<div class="card" style="text-align:center"><form method="post" action="/capture?year={self.year()}"
enctype="multipart/form-data">{self.csrf(sess)}<p><label class="btn" style="font-size:1.3rem;padding:1rem 1.5rem;display:block">
Take a photo of a receipt<input type="file" name="files" accept="image/*,.pdf" capture="environment" multiple
style="display:block;margin:1rem auto"></label></p><p><button style="font-size:1.2rem">Send to Paperless</button></p></form>
<p class="mute">Works on your phone on the home Wi-Fi. Open this page at http://&lt;the Pi's name&gt;:8800/capture and
add it to your home screen. Nothing is sent over the internet.</p></div>"""
        self.page("Capture a receipt", body, sess)

    def host_url(self) -> str:
        host = self.headers.get("Host") or "localhost:8800"
        return ("https://" if tls.enabled() else "http://") + host

    def family_link_card(self, sess) -> str:
        token = filing.family_token()
        if token:
            link = f"{self.host_url()}/drop/{token}"
            state = (f'<p>The link is on. Send it to family members on your home Wi-Fi:</p><p><code>{esc(link)}</code></p>'
                     f'<p>{self.button(sess, "/family-link", "Make a new link (the old one stops working)", {"do": "new"}, plain=True)}'
                     f' {self.button(sess, "/family-link", "Turn the link off", {"do": "off"}, plain=True)}</p>')
        else:
            state = f'<p>The link is off.</p><p>{self.button(sess, "/family-link", "Turn on a family upload link", {"do": "new"})}</p>'
        return f"""<div class="card"><h2>Family upload link</h2>
<p>A page where family members can send photos and PDFs straight into the Paperless inbox, without the Control
Panel password. They can only upload; they can't see anything. It works only on your home Wi-Fi.</p>{state}</div>"""

    def drop_form(self, token: str, note: str = "") -> str:
        note_html = f'<p class="ok">{esc(note)}</p>' if note else ""
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Send papers · Tax Suite</title>
<style>{CSS}</style></head><body><main><h1>Send papers</h1>{note_html}<div class="card">
<form method="post" action="/drop/{esc(token)}" enctype="multipart/form-data">
<p><label>Your name<br><input name="who" maxlength="40"></label></p>
<p><label class="btn" style="font-size:1.2rem;padding:.8rem 1.2rem;display:block">Choose photos or PDFs
<input type="file" name="files" accept="image/*,.pdf" multiple style="display:block;margin:1rem auto"></label></p>
<p><button style="font-size:1.2rem">Send</button></p></form>
<p class="mute">Photos and PDFs only. They go to the family's document inbox on this computer.</p></div></main></body></html>"""

    def drop_page(self, token: str):
        if not filing.token_ok(token):
            return self.send("<h1>Not found</h1>", 404)
        self.send(self.drop_form(token))

    def act_drop(self, token: str, form):
        if not filing.token_ok(token):
            return self.send("<h1>Not found</h1>", 404)
        who = filing.clean_name(form.get("who", ""))
        saved = filing.save_to_inbox(form.get("_files", []), prefix=f"from {who}" if who else "family",
                                     check_content=True)
        self.send(self.drop_form(token, f"Thank you. {saved} file(s) sent." if saved else
                                 "Nothing was sent. Choose a photo or a PDF."))

    def act_family_link(self, form, sess):
        if form.get("do") == "off":
            filing.family_link_off()
            msg = "The family upload link is off."
        else:
            filing.new_family_token()
            msg = "A new family upload link is ready."
        self.redirect(f"/settings?year={self.year()}", msg)

    def ready_page(self, sess):
        year = self.year()
        folder = filing.ready_folder(year)
        links = "".join(f'<li><a href="{esc(u)}" target="_blank" rel="noopener">{esc(n)}</a>: {esc(d)}</li>'
                        for n, u, d in filing.LINKS)
        dates = "".join(f"<tr><td>{d['due']}</td><td>{esc(d['what'])}</td><td>{esc(d['who'])}</td></tr>"
                        for d in filing.upcoming(days=366))
        pending = len([i for i in self.queue(year) if i.get("status") == "pending"])
        warn = (f'<p class="warn">{pending} numbers are still waiting in the <a href="/review?year={year}">review queue</a>. '
                'Approve or fix them first.</p>') if pending else ""
        body = f"""<div class="card"><h2>1. Gather everything in one folder</h2>{warn}
<p>Makes the {year} summary packet and copies your income and deduction forms into
<code>{esc(folder)}</code>. Nothing is moved or deleted.</p>
<p>{self.button(sess, "/ready", "Make the Ready to file folder")}</p>{self.job_note("ready")}</div>
{self.packet_card(sess, year)}
<div class="card"><h2>3. File with approved software</h2>
<p>The Tax Suite does not send returns to the IRS. Only IRS-approved software can e-file. Open the folder
above next to your filing software, or give it to your tax preparer. IRS Direct File is not offered in 2026.</p>
<ul>{links}</ul><p class="mute">Links checked {filing.DEADLINES_CHECKED}. Check them again each year.</p></div>
<div class="card"><h2>Coming due in the next year</h2>
<table><tr><th>Date</th><th>What</th><th>For</th></tr>{dates}</table>
<p class="mute">Moved off weekends; a holiday can move a date one more day. Estimated tax dates are on the
Income page. Checked {filing.DEADLINES_CHECKED}; check them again each year.</p></div>"""
        self.page("Ready to file", body, sess)

    def packet_card(self, sess, year: int) -> str:
        made = preparer.packets(year)
        drives = backup.usb_drives()
        rows = ""
        for p in made[:5]:
            usb = "".join(self.button(sess, "/packet", f"Copy to {Path(d).name}", {"do": "usb", "file": p.name, "drive": d},
                                      plain=True) for d in drives)
            if config.load_settings().get("printer"):
                usb += " " + self.button(sess, "/print", "Print the PDF", {"what": "packet", "file": p.name}, plain=True)
            rows += f"<tr><td>{esc(p.name)}</td><td>{round(p.stat().st_size / 1e6, 1)} MB</td><td>{usb}</td></tr>"
        table = (f"<table><tr><th>Packet</th><th>Size</th><th></th></tr>{rows}</table>"
                 + ("" if drives else '<p class="mute">Plug in a USB drive and reload to copy a packet to it.</p>')) if made else ""
        return f"""<div class="card"><h2>2. Packet for your tax preparer</h2>
<p>One ZIP file to hand to a tax preparer before anything is filed: a single PDF with a cover page, the summary
and every form in order (with bookmarks), spreadsheet files of the approved amounts and logs, and the original
files. Their software reads PDFs and spreadsheets; no tax program can import another program's own file.</p>
<p>{self.button(sess, "/packet", "Make the packet", {"do": "make"})}</p>{self.job_note("packet")}{self.job_note("print")}{table}
<p class="mute">Saved in <code>{esc(filing.ready_folder(year))}</code>. Give it to your preparer on a USB drive or
through their secure upload page. Don't send it by plain email: it holds your tax papers.</p></div>"""

    def act_packet(self, form, sess):
        year = self.year()
        if form.get("do") == "usb":
            match = [p for p in preparer.packets(year) if p.name == form.get("file")]
            drive = form.get("drive", "")
            if not match or drive not in backup.usb_drives():
                return self.redirect(f"/ready?year={year}", "That packet or drive was not found.")
            run_job("packet", lambda: "Copied to " + preparer.copy_to_usb(str(match[0]), drive))
            return self.redirect(f"/ready?year={year}", "Copying to the USB drive.")

        def make():
            r = preparer.build(year)
            extra = f" {len(r['skipped'])} file(s) are only in the ZIP, not the PDF." if r["skipped"] else ""
            notes = (" " + " ".join(r["notes"])) if r["notes"] else ""
            return f"Made {Path(r['file']).name} ({r['size_mb']} MB, {r['in_pdf']} documents in the PDF).{extra}{notes}"
        run_job("packet", make)
        self.redirect(f"/ready?year={year}", "Making the packet. This can take a few minutes.")

    def act_ready(self, form, sess):
        year = self.year()

        def make():
            r = filing.prepare(year)
            note = f" {r['pdf_error']}" if r["pdf_error"] else ""
            return f"Copied {r['copied']} new file(s) to {r['folder']}.{note}"
        run_job("ready", make)
        self.redirect(f"/ready?year={year}", "Gathering the files.")

    def signing_page(self, sess):
        s = config.load_settings()
        host = (self.headers.get("Host") or "localhost").split(":")[0]
        folder = filing.to_sign_folder()
        if s["docuseal"]:
            state = (f'<p>DocuSeal is on. <a href="http://{esc(host)}:3000/" target="_blank" rel="noopener">Open DocuSeal</a></p>')
        else:
            state = (f'<p class="warn">DocuSeal is off. Turn it on in <a href="/settings?year={self.year()}">Settings</a>, '
                     'then press Start everything on Home.</p>')
        body = f"""<div class="card"><h2>Sign documents on the Pi</h2>{state}
<p>DocuSeal is a free signing tool that runs on this Pi, so your papers stay at home.</p>
<ol><li>The first time you open it, DocuSeal asks you to make its own login. Save it in KeePassXC.</li>
<li>Put the PDF to sign in <code>{esc(folder)}</code>, then upload it in DocuSeal and place the signature boxes.</li>
<li>Sign it yourself, or copy the signing link for a family member on your home Wi-Fi.</li>
<li>Download the signed PDF and upload it on the <a href="/documents?year={self.year()}">Documents</a> page so
Paperless files it.</li></ol>
<p class="mute">DocuSeal can't reach people outside your home network, because the Pi is not open to the internet.
For IRS e-file signatures (Form 8879), use the signing step in your filing software instead.</p></div>"""
        self.page("Signing", body, sess)

    def perdiem_section(self, sess, year: int) -> str:
        t = perdiem.totals(year)
        trips = [r for r in perdiem.load(year) if not r.get("removed")]
        rows = "".join(
            f"<tr><td>{esc(r['leave'])}</td><td>{esc(r['back'])}</td><td>{esc(r['trip'])}</td><td>"
            f"{self.button(sess, '/perdiem', 'Remove', {'do': 'remove', 'id': r['id']}, plain=True)}</td></tr>"
            for r in reversed(trips))
        return f"""<div class="card"><h2>Days away from home (truck driving)</h2>
<form method="post" action="/perdiem?year={year}">{self.csrf(sess)}<p>Left <input type="date" name="leave">
Back <input type="date" name="back"> <input name="trip" placeholder="Run or load, e.g. Chicago and back"
size="26"> <button>Add</button></p></form>
<p><b>{t["full"]}</b> full days and <b>{t["partial"]}</b> partial days (leaving and return days) in {year},
from {t["trips"]} trips.</p>{self.perdiem_estimate(year)}<p class="mute">Partial days count at 75%. Company drivers on a W-2 usually cannot deduct this on the
federal return. Saved in <code>{esc(perdiem.log_path(year))}</code>.</p>
<table><tr><th>Left</th><th>Back</th><th>Trip</th><th></th></tr>
{rows or "<tr><td colspan=4 class=mute>None yet.</td></tr>"}</table></div>"""

    def backups(self, sess):
        settings = config.load_settings()
        rows = "".join(f"<tr><td>{esc(b['name'])}</td><td>{b['size_mb']} MB</td><td>{esc(b['when'])}</td></tr>"
                       for b in backup.list_backups()) or "<tr><td colspan=3 class='mute'>No backups yet</td></tr>"
        st = backup.auto_status()
        nightly = ("<p class='warn'>Nightly backups have not run yet.</p>" if st is None else
                   f"<p class='{'ok' if st.get('ok') else 'bad'}'>Last nightly backup: {esc(st['when'])}"
                   f"{'' if st.get('ok') else ' failed: ' + esc(st.get('error', ''))}</p>")
        body = f"""<div class="card">{nightly}<p class="mute">Nightly backups run at 2:30 AM and keep the newest
{backup.keep_auto()}. Backups you make with the button are never removed.</p></div>
<div class="card"><p>A backup holds TaxVault, the suite's settings and logins, and a full
Paperless export, in one file in <code>{esc(settings["backup_dir"])}</code>. Copy that file to a USB drive.</p>
<p>{self.button(sess, "/backup", "Make a backup now")}</p>{self.job_note("backup")}
<table><tr><th>File</th><th>Size</th><th>Made</th></tr>{rows}</table></div>
{self.usb_backup_card()}
<div class="card"><h2>One-time encrypted copy on a USB drive</h2><p>Plug in the drive, then in the Terminal run:</p>
<pre>taxsuite backup-usb</pre><p>It makes a backup and asks you for a passphrase to lock the USB copy. Save that
passphrase in KeePassXC. Drives found now: {esc(", ".join(backup.usb_drives()) or "none")}</p></div>"""
        self.page("Backups", body, sess)

    def usb_backup_card(self) -> str:
        if not restic.installed():
            return ("<div class='card'><h2>Nightly USB backup</h2><p>Needs restic. In the Terminal run:</p>"
                    "<pre>sudo apt install restic</pre></div>")
        if not restic.configured():
            return ("<div class='card'><h2>Nightly USB backup</h2><p>Keeps encrypted backups on a USB drive that "
                    "save only what changed, so a whole year fits in little more room than one backup. Leave the "
                    "drive plugged in. To start, plug it in and run in the Terminal:</p><pre>taxsuite restic-setup</pre>"
                    "<p>It shows a password to write down. Without it the USB backup cannot be opened.</p></div>")
        st = restic.last_status()
        if st is None:
            line = "<p class='warn'>No USB backup yet. The first one runs tonight at 2:30 AM.</p>"
        elif st.get("ok"):
            line = (f"<p class='ok'>Last USB backup: {esc(st['when'][:16].replace('T', ' '))}, "
                    f"{st.get('added_mb', 0)} MB new.</p>")
        else:
            line = f"<p class='bad'>The USB backup on {esc(st['when'][:10])} failed: {esc(st.get('error', ''))}</p>"
        try:
            snaps = restic.snapshots()[:15]
        except (restic.ResticError, OSError, ValueError):
            snaps = []
        rows = "".join(f"<tr><td><code>{esc(x['id'])}</code></td><td>{esc(x['when'])}</td></tr>" for x in snaps)
        here = restic.drive_present(restic.repo())
        return f"""<div class="card"><h2>Nightly USB backup</h2>{line}
<p>Drive: <code>{esc(restic.repo())}</code> {"" if here else "<span class='bad'>(not plugged in)</span>"}.
The last 7 days, 4 weeks and 12 months are kept. With it on, the SD card keeps only its newest
{backup.KEEP_AUTO_WITH_USB} backup files.</p>
<table><tr><th>Snapshot</th><th>Made</th></tr>{rows or "<tr><td colspan=2 class=mute>None to show (is the drive plugged in?)</td></tr>"}</table>
<p class="mute">To get files back, run <code>taxsuite restic-restore ID</code>. They are copied into a new folder in
TaxSuite-Restore and your current files are not touched.</p></div>"""

    def settings(self, sess):
        s = config.load_settings()
        ed = s.get("edition", "light")
        other = "full" if ed == "light" else "light"
        body = f"""<div class="card"><h2>Edition: {esc(config.EDITIONS[ed]["label"])}</h2>
<p>{esc(config.EDITIONS[ed]["about"])}</p><p class="mute">To switch to {esc(config.EDITIONS[other]["label"])},
run <code>taxsuite edition {other}</code> in the Terminal. It changes the AI models, downloads them and sets the
memory caps. Your documents and numbers stay the same.</p></div>
<div class="card"><form method="post" action="/settings?year={self.year()}">{self.csrf(sess)}
<p><label><input type="checkbox" name="docassemble" {"checked" if s["docassemble"] else ""}> Run Docassemble
(uses about 2 GB of memory)</label></p>
<p><label><input type="checkbox" name="auto_sort" {"checked" if s.get("auto_sort", True) else ""}> Sort new receipts
by themselves (type, date and tax year; totals still wait for you)</label></p>
<p><label><input type="checkbox" name="all_menus" {"checked" if s.get("all_menus") else ""}> Show every page in the
menu (instead of the short menu with More)</label></p>
<p><label><input type="checkbox" name="docuseal" {"checked" if s["docuseal"] else ""}> Run DocuSeal for signing
documents (uses about 300 MB of memory)</label></p>
<p><label>Time zone<br><input name="timezone" value="{esc(s["timezone"])}"></label></p>
<p><label>AI model for sorting receipts<br><input name="ollama_model" value="{esc(s["ollama_model"])}"></label></p>
<p><label>AI model for the assistant (Hermes)<br><select name="assistant_model">{self.model_options(s["assistant_model"])}</select></label></p>
<p><label>Backup folder<br><input name="backup_dir" value="{esc(s["backup_dir"])}" style="width:100%"></label></p>
<p><button>Save</button> <span class="mute">Docassemble and time zone changes apply the next time you press
Start everything.</span></p></form></div>
<div class="card"><h2>Family members</h2><form method="post" action="/people?year={self.year()}">{self.csrf(sess)}
<p><input name="people" value="{esc(", ".join(family.people()))}" placeholder="Names, separated by commas" size="40">
<button>Save</button></p></form><p class="mute">Each name gets a Paperless tag ("Person - Name") after you press
Set up Paperless document types below. Tag a document with it and its amounts are marked as that person's.</p></div>
<div class="card"><h2>Secure connection (HTTPS)</h2><p>{"HTTPS is on." if tls.enabled() else "HTTPS is off."}
To turn it {"off, run <code>taxsuite https-setup --off</code>" if tls.enabled() else "on, run <code>taxsuite https-setup</code>"}
in the Terminal. With it on, logins and phone photos travel encrypted on your Wi-Fi.</p></div>
<div class="card"><h2>Paperless setup</h2><p>Creates the tax document types (W-2, 1099-INT, Receipt - Medical
and so on) and the Tax Year field. Safe to run again.</p>
{self.button(sess, "/paperless-setup", "Set up Paperless document types")}{self.job_note("paperless")}</div>
<div class="card"><h2>Docassemble interview</h2><p>The checklist questions are also available as a
Docassemble interview. {"Docassemble is on." if s["docassemble"] else "Turn Docassemble on above and press Start everything first."}</p>
{self.button(sess, "/da-install", "Put the interview into Docassemble") if s["docassemble"] else ""}{self.job_note("da")}</div>
{self.family_link_card(sess)}
{self.devices_card(sess, s)}
{self.printer_care_card(sess, s)}
{self.alerts_card(sess, s)}
<div class="card"><h2>AI assistant (Hermes Desktop)</h2>{self.ai_status_html(s)}
<p>To install everything in one step, run <code>taxsuite assistant-setup</code> in the Terminal, then open
<b>Tax Suite Assistant</b> from the Desktop. The assistant gets no terminal, web or file tools, so it cannot run
commands, go online or read your documents.</p>
<p>{self.button(sess, "/pull-model", "Download the chosen models now", plain=True) if stack.ollama_status(s)["running"]
     else "<b>The AI program is not installed yet.</b> Run <code>taxsuite assistant-setup</code> in the Terminal first."}</p>{self.job_note("pull")}</div>
<div class="card"><h2>Pi</h2><p>{self.button(sess, "/admin", "Restart the local AI", {"do": "restart-ollama"}, plain=True)}
{self.button(sess, "/admin", "Restart Docker", {"do": "restart-docker"}, plain=True)}</p>
<form method="post" action="/admin?year={self.year()}">{self.csrf(sess)}<p><label><input type="checkbox" name="sure"
required> I'm sure</label> <button name="do" value="reboot" class="plain">Restart the Pi</button>
<button name="do" value="poweroff" class="plain">Shut down the Pi</button></p></form>{self.job_note("admin")}</div>
<div class="card"><h2>Logins</h2><p>Generated logins are in <code>{esc(config.LOGINS_FILE)}</code>. On the Pi,
run <code>taxsuite logins</code> to see them, then save them in KeePassXC.</p></div>"""
        self.page("Settings", body, sess)

    def alerts_card(self, sess, s: dict) -> str:
        on = notify.enabled(s)
        topic = s.get("ntfy_topic", "")
        how = (f"""<p>On your phone: install the free <b>ntfy</b> app (Play Store or App Store), press +, and
subscribe to this topic{"" if s.get("ntfy_server", "").rstrip("/") == "https://ntfy.sh" else " on server " + esc(s["ntfy_server"])}:</p>
<pre>{esc(topic)}</pre><p>Treat the topic like a password: anyone who knows it can read these alerts.</p>
<p>{self.button(sess, "/alerts", "Send a test alert", {"do": "test"}, plain=True)}</p>""" if topic else "")
        return f"""<div class="card"><h2>Phone alerts</h2><p>{"Alerts are on." if on else "Alerts are off."}
They tell you when a backup fails, when a due date is 14 or 3 days away, and (once a day) when receipts or
amounts wait for you. They never hold amounts, names or document titles.</p>
<form method="post" action="/alerts?year={self.year()}">{self.csrf(sess)}
<p><label><input type="checkbox" name="on" {"checked" if s.get("ntfy_on") else ""}> Send phone alerts</label></p>
<p><label>ntfy server<br><input name="server" value="{esc(s.get("ntfy_server", "https://ntfy.sh"))}" size="30"></label></p>
<p><button name="do" value="save">Save</button> <button name="do" value="new-topic" class="plain">Make a new topic</button></p></form>
{how}<p class="mute">The alerts pass through the ntfy server (ntfy.sh is run by the ntfy project). That is
the only thing the Tax Suite sends out of your home.</p></div>"""

    def act_alerts(self, form, sess):
        s = config.load_settings()
        do = form.get("do")
        if do == "test":
            ok = notify.send("Tax Suite test", "Phone alerts work.", 3, "white_check_mark", s, force=True)
            return self.redirect(f"/settings?year={self.year()}", "Test alert sent." if ok else
                                 "The alert could not be sent. Is the Pi online? Is the server right?")
        if do == "new-topic" or not s.get("ntfy_topic"):
            s["ntfy_topic"] = notify.new_topic()
        if do == "save":
            s["ntfy_on"] = form.get("on") == "on"
            server = form.get("server", "").strip().rstrip("/")
            if re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._/-]*)?", server):
                s["ntfy_server"] = server
        config.save_settings(s)
        self.redirect(f"/settings?year={self.year()}", "Saved." if do == "save" else "New topic made. Subscribe to it in the app.")

    # ---------- actions ----------
    def act_stack(self, form, sess):
        func = stack.up if form.get("do") == "up" else stack.down
        run_job("stack", lambda: "Started." if func() == 0 else "Docker reported an error. Run 'taxsuite status' on the Pi.")
        self.redirect(f"/?year={self.year()}", "Working on it.")

    def act_upload(self, form, sess, back: str = "/documents"):
        saved = filing.save_to_inbox(form.get("_files", []))
        self.redirect(f"{back}?year={self.year()}", f"{saved} file(s) sent to Paperless.")

    def act_sync(self, form, sess):
        year = self.year()
        if form.get("do") == "init":
            vault.init_year(year)
            return self.redirect(f"/documents?year={year}", f"Created the {year} folders.")

        def sync():
            r = vault.sync_from_paperless()
            text = f"{len(r['copied'])} copied, {r['skipped']} already there"
            if r["failed"]:
                text += f", {len(r['failed'])} failed the check: " + ", ".join(r["failed"][:5])
            if r["not_filed"]:
                text += f", {r['not_filed']} not filed by year yet"
            return text
        run_job("sync", sync)
        self.redirect(f"/documents?year={year}", "Copying.")

    def act_checklist(self, form, sess):
        year = self.year()
        items = vault.load_checklist(year)
        for i, it in enumerate(items):
            it["done"] = f"done_{i}" in form
            it["note"] = form.get(f"note_{i}", "")[:300]
        new = form.get("new_item", "").strip()[:200]
        if new:
            items.append({"item": new, "done": False, "note": ""})
        vault.save_checklist(year, items)
        self.redirect(f"/checklist?year={year}", "Saved.")

    def act_review(self, form, sess):
        year = self.year()
        with LOCK:
            msg = extract.review(year, form.get("id", ""), form.get("do") == "approve", form.get("value"),
                                 form.get("person") if "person" in form else None)
        self.redirect(f"/review?year={year}", msg)

    def act_read(self, form, sess):
        def read():
            r = extract.read_from_paperless()
            text = f"Looked at {r['documents']} documents and added {r['added']} amounts."
            if r["no_numbers"]:
                text += " No amounts found in: " + ", ".join(r["no_numbers"][:5]) + "."
            if r["no_tax_year"]:
                text += f" {r['no_tax_year']} have no Tax Year set, so their date's year was used."
            return text
        run_job("read", read)
        self.redirect(f"/review?year={self.year()}", "Reading documents.")

    def act_by_hand(self, form, sess):
        year = self.year()
        with LOCK:
            if form.get("do") == "remove":
                msg = extract.remove_by_hand(year, form.get("id", ""))
            else:
                msg = extract.add_by_hand(year, form.get("category", ""), form.get("description", "").strip(),
                                          form.get("amount", ""), form.get("person", ""))
        self.redirect(f"/deductions?year={year}", msg)

    def act_mileage(self, form, sess):
        year = self.year()
        with LOCK:
            if form.get("do") == "remove":
                msg = insights.remove_trip(year, form.get("id", ""))
            else:
                msg = insights.add_trip(year, form.get("date", ""), form.get("purpose", ""),
                                        form.get("trip", ""), form.get("miles", ""))
        self.redirect(f"/mileage?year={year}", msg)

    def act_interview(self, form, sess):
        year = self.year()
        added = interview.apply(year, form)
        self.redirect(f"/checklist?year={year}", f"Saved. {added} documents added to the checklist.")

    def act_ai_suggest(self, form, sess):
        def run():
            if not stack.ollama_status()["has_model"]:
                return "The local AI is not ready. Run  taxsuite ai-setup  on the Pi first."
            r = ai.suggest()
            return (f"Looked at {r['looked_at']} documents: {r['suggested']} suggestions, "
                    f"{r['not_receipts']} were not receipts.")
        run_job("ai", run)
        self.redirect(f"/review?year={self.year()}", "The local AI is reading. Reload in a minute.")

    def act_ai_review(self, form, sess):
        year = self.year()
        with LOCK:
            if form.get("do") == "approve":
                try:
                    msg = ai.approve(year, form.get("id", ""), form.get("category", ""), form.get("value", ""))
                except paperless.PaperlessError as exc:
                    msg = str(exc)
            else:
                msg = extract.review(year, form.get("id", ""), False)
        self.redirect(f"/review?year={year}", msg)

    def act_admin(self, form, sess):
        action = form.get("do", "")
        if config.DEMO:
            return self.redirect(f"/settings?year={self.year()}", "The Pi buttons are turned off in the demo.")
        if action not in ("restart-ollama", "restart-docker", "reboot", "poweroff"):
            return self.redirect(f"/settings?year={self.year()}", "Unknown action.")
        if action in ("reboot", "poweroff") and form.get("sure") != "on":
            return self.redirect(f"/settings?year={self.year()}", "Tick I'm sure first.")

        def run():
            time.sleep(1)  # let this page answer before the Pi goes down
            proc = subprocess.run(["sudo", "-n", "/usr/lib/taxsuite/taxsuite-helper", action],
                                  capture_output=True, text=True, timeout=120)
            if proc.returncode != 0:
                return "That did not work. Run  taxsuite setup  again so the panel may use the helper."
            return "Done."
        run_job("admin", run)
        words = {"reboot": "The Pi is restarting. Reload this page in two minutes.",
                 "poweroff": "The Pi is shutting down. Wait for the green light to stop before unplugging it."}
        self.redirect(f"/settings?year={self.year()}", words.get(action, "Working on it."))

    def act_da_install(self, form, sess):
        run_job("da", docassemble.install)
        self.redirect(f"/settings?year={self.year()}", "Putting the interview into Docassemble.")

    def act_perdiem(self, form, sess):
        year = self.year()
        with LOCK:
            if form.get("do") == "remove":
                msg = perdiem.remove_trip(year, form.get("id", ""))
            else:
                msg = perdiem.add_trip(year, form.get("leave", ""), form.get("back", ""), form.get("trip", ""))
        self.redirect(f"/mileage?year={year}", msg)

    def act_ifta(self, form, sess):
        year = self.year()
        do = form.get("do")
        with LOCK:
            if do == "miles":
                msg = ifta.add_miles(form.get("date", ""), form.get("truck", ""), form.get("jurisdiction", ""),
                                     form.get("miles", ""), form.get("taxable", ""), form.get("trip", ""))
            elif do == "fuel":
                msg = ifta.add_fuel(form.get("date", ""), form.get("truck", ""), form.get("jurisdiction", ""),
                                    form.get("gallons", ""), form.get("cost", ""), form.get("vendor", ""))
            elif do == "remove" and form.get("kind") in ("miles", "fuel"):
                msg = ifta.remove(year, form["kind"], form.get("id", ""))
            elif do == "fuel-accept":
                msg = ifta.accept_fuel(year, form.get("id", ""), form.get("date", ""), form.get("truck", ""),
                                       form.get("jurisdiction", ""), form.get("gallons", ""), form.get("cost", ""))
            elif do == "fuel-skip":
                msg = ifta.skip_fuel_suggestion(year, sid=form.get("id", ""))
            elif do == "import":
                files = form.get("_files", [])
                if not files or not files[0][1]:
                    msg = "Choose a file first."
                else:
                    try:
                        trips.save_preview(trips.read_file(files[0][0], files[0][1], form.get("day", "")))
                        msg = "Read. Check the miles below."
                    except trips.TripError as exc:
                        msg = str(exc)
            elif do == "import-add":
                msg = trips.accept_preview(form.get("truck", ""))
            elif do == "import-cancel":
                trips.clear_preview()
                msg = "Import cancelled. Nothing was added."
            elif do == "get-map":
                def get_map():
                    try:
                        trips.download_map()
                        return "The state map is ready."
                    except (OSError, ValueError) as exc:
                        return f"Could not get the map: {exc}"
                run_job("maps", get_map)
                msg = "Downloading the state map."
            elif do == "save":
                files = ifta.save_reports(year, form.get("truck", ""))
                msg = ("Saved " + ", ".join(files) + " in 10-Trucking/IFTA.") if files else "Nothing to save yet."
            else:
                msg = "Unknown action."
        self.redirect(f"/ifta?year={year}", msg)

    def act_renewals(self, form, sess):
        do = form.get("do")
        with LOCK:
            if do == "add":
                msg = family.add_renewal(form.get("kind", ""), form.get("name", ""), form.get("person", ""),
                                         form.get("expires", ""), form.get("note", ""))
            elif do == "renew":
                msg = family.renew(form.get("id", ""), form.get("expires", ""))
            elif do == "remove":
                msg = family.remove_renewal(form.get("id", ""))
            else:
                msg = "Unknown action."
        self.redirect(f"/renewals?year={self.year()}", msg)

    def act_farm(self, form, sess):
        year = self.year()
        do = form.get("do")
        with LOCK:
            if do == "add":
                msg = family.add_farm(form.get("date", ""), form.get("kind", ""), form.get("item", ""),
                                      form.get("change", ""), form.get("quantity", ""), form.get("unit", ""),
                                      form.get("amount", ""), form.get("note", ""))
            elif do == "remove":
                msg = family.remove_farm(year, form.get("id", ""))
            elif do == "hobby":
                msg = family.save_hobby_year(year, form)
            else:
                msg = "Unknown action."
        self.redirect(f"/farm?year={year}", msg)

    def act_pull_model(self, form, sess):
        s = config.load_settings()

        if not stack.ollama_status(s)["running"]:
            return self.redirect(f"/settings?year={self.year()}", "The AI program (Ollama) is not installed or not "
                                 "running yet. In the Terminal run:  taxsuite assistant-setup")

        def pull():
            notes = []
            for m in dict.fromkeys([s["ollama_model"], s["assistant_model"]]):
                try:
                    stack.pull_model(m, s)
                    notes.append(f"{m} downloaded")
                except stack.ModelError as exc:
                    notes.append(f"{m} failed: {exc}")
            return "; ".join(notes) + "."
        run_job("pull", pull)
        self.redirect(f"/settings?year={self.year()}", "Downloading. This can take a while; reload to check.")

    def act_people(self, form, sess):
        names = family.set_people(form.get("people", ""))
        self.redirect(f"/settings?year={self.year()}", "Saved: " + (", ".join(names) or "no names") +
                      ". Press Set up Paperless document types to make their tags.")

    def act_https(self, form, sess):
        self.redirect(f"/settings?year={self.year()}", "Use  taxsuite https-setup  in the Terminal.")

    def act_trucks(self, form, sess):
        do = form.get("do")
        with LOCK:
            if do == "add":
                msg = records.add_2290(form.get("truck", ""), form.get("vin", ""), form.get("first_used", ""),
                                       form.get("weight", ""), form.get("suspended", ""), form.get("schedule1", ""))
            elif do == "schedule1":
                msg = records.set_schedule1(form.get("id", ""), form.get("date", ""))
            elif do == "remove":
                msg = records.remove_2290(form.get("id", ""))
            else:
                msg = "Unknown action."
        self.redirect(f"/trucks?year={self.year()}", msg)

    def act_equipment(self, form, sess):
        do = form.get("do")
        with LOCK:
            if do == "add":
                msg = records.add_asset(form.get("name", ""), form.get("kind", ""), form.get("bought", ""),
                                        form.get("cost", ""), form.get("note", ""))
            elif do == "sell":
                msg = records.sell_asset(form.get("id", ""), form.get("sold", ""), form.get("sold_for", ""))
            elif do == "service":
                msg = records.add_service(form.get("asset", ""), form.get("date", ""), form.get("meter", ""),
                                          form.get("work", ""), form.get("cost", ""))
            elif do == "remove":
                msg = records.remove_asset(form.get("id", ""))
            elif do == "remove-service":
                msg = records.remove_service(form.get("id", ""))
            else:
                msg = "Unknown action."
        self.redirect(f"/equipment?year={self.year()}", msg)

    def act_estimated(self, form, sess):
        year = self.year()
        with LOCK:
            if form.get("do") == "remove":
                msg = records.remove_payment(year, form.get("id", ""))
            else:
                msg = records.add_payment(year, form.get("date", ""), form.get("quarter", ""), form.get("who", ""),
                                          form.get("amount", ""), form.get("confirmation", ""))
        self.redirect(f"/income?year={year}", msg)

    def act_capture(self, form, sess):
        self.act_upload(form, sess, back="/capture")

    def act_ledger(self, form, sess):
        year = self.year()
        msgs = [ledger.save_upload(year, name, data or b"") for name, data in form.get("_files", [])]
        self.redirect(f"/ledger?year={year}", " ".join(msgs) or "No file chosen.")

    def act_summary(self, form, sess):
        year = self.year()

        def make():
            r = summary.make_packet(year)
            return r["error"] or f"PDF saved: {r['pdf']}"
        run_job("summary", make)
        self.redirect(f"/summary?year={year}", "Making the PDF.")

    def act_backup(self, form, sess):
        def make():
            r = backup.create()
            note = "" if r["paperless_export"] else " (Paperless export failed or Paperless is stopped)"
            return f"{r['file']}, {r['files']} files, {r['size_mb']} MB{note}"
        run_job("backup", make)
        self.redirect(f"/backups?year={self.year()}", "Backup started.")

    def act_settings(self, form, sess):
        s = config.load_settings()
        s["docassemble"] = form.get("docassemble") == "on"
        s["docuseal"] = form.get("docuseal") == "on"
        s["all_menus"] = form.get("all_menus") == "on"
        s["auto_sort"] = form.get("auto_sort") == "on"
        tz = form.get("timezone", "").strip()
        if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z_+-]+)*", tz):
            s["timezone"] = tz
        model = form.get("ollama_model", "").strip()
        if re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", model):
            s["ollama_model"] = model
        if form.get("assistant_model") in hermes.MODELS:
            s["assistant_model"] = form["assistant_model"]
            if hermes.installed() and not config.DEMO:
                hermes.write_config(s)  # keeps Hermes Desktop on the chosen model
        dest = form.get("backup_dir", "").strip()
        if dest.startswith(("/", "~")):
            s["backup_dir"] = dest
        config.save_settings(s)
        self.redirect(f"/settings?year={self.year()}", "Saved.")

    def act_paperless_setup(self, form, sess):
        def setup():
            r = paperless.bootstrap()
            return f"Created {len(r['document_types'])} document types and {len(r['custom_fields'])} fields."
        run_job("paperless", setup)
        self.redirect(f"/settings?year={self.year()}", "Setting up Paperless.")


def sort_loop(every: int = 900) -> None:
    """Sort new receipts every 15 minutes while the panel runs (when turned on in Settings)."""
    while True:
        time.sleep(every)
        if config.DEMO:
            continue
        try:
            notify.check()
        except Exception:  # noqa: BLE001  alerts must never stop the panel
            pass
        if not config.load_settings().get("auto_sort", True):
            continue
        try:
            if paperless.ready():
                JOBS["sort"] = {"state": "done", "result": "Sorted by itself: " + str(receipts.auto_sort()),
                                "at": time.time()}
        except Exception:  # noqa: BLE001  never stop the panel because of one bad document
            pass


def serve(port: int | None = None, host: str = "0.0.0.0") -> None:
    settings = config.load_settings()
    port = port or int(settings["panel_port"])
    server = ThreadingHTTPServer((host, port), Handler)
    scheme = "http"
    if tls.enabled():
        server.socket = tls.wrap(server.socket)
        scheme = "https"
        Handler.secure_cookie = True
    print(f"Tax Suite panel on {scheme}://{host}:{port}")
    threading.Thread(target=sort_loop, daemon=True).start()
    server.serve_forever()
