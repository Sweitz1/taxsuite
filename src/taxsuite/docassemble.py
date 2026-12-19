"""The checklist interview as a Docassemble interview (optional; the panel has its own).

`taxsuite docassemble-install` uploads it to the Docassemble Playground with the
API key created at setup. The questions come from interview.QUESTIONS, so both
versions always ask the same thing.
"""

import json
import secrets
import urllib.error
import urllib.request

from . import config, interview, vault

BASE = "http://127.0.0.1:8080"
FILENAME = "tax-checklist.yml"


def _q(text: str) -> str:
    return json.dumps(text)  # a JSON string is a valid YAML string


def build_yaml() -> str:
    year = vault.current_tax_year()
    fields = "\n".join(
        f"  - label: {_q(question)}\n    field: {key}\n    datatype: yesnoradio"
        for key, question, _ in interview.QUESTIONS)
    code = ["docs = []"]
    for key, _, docs in interview.QUESTIONS:
        code.append(f"if {key}:")
        code += [f"  docs.append({_q(d)})" for d in docs]
    code += [f"docs.append({_q(d)})" for d in interview.ALWAYS]
    code_block = "\n".join("  " + line for line in code)
    return f"""metadata:
  title: Tax document checklist
  short title: Checklist
---
mandatory: True
code: |
  tax_year
  answers_done
  docs
  final_screen
---
question: Which tax year?
fields:
  - label: Tax year
    field: tax_year
    datatype: integer
    default: {year}
---
question: About your ${{ tax_year }}
subquestion: Each yes adds the documents you will need.
fields:
{fields}
continue button field: answers_done
---
code: |
{code_block}
---
event: final_screen
question: Documents to gather for ${{ tax_year }}
subquestion: |
  % for d in docs:
  * ${{ d }}
  % endfor

  The Tax Suite panel has the same questions under Checklist, and keeps your checklist there.
attachment:
  name: Tax document checklist ${{ tax_year }}
  filename: tax-checklist-${{ tax_year }}
  content: |
    # Documents to gather for ${{ tax_year }}

    % for d in docs:
    * [ ] ${{ d }}
    % endfor
"""


def ensure_api_key() -> str:
    """Docassemble reads DA_ADMIN_API_KEY only the first time it creates its database."""
    env = config.read_env(config.DOCASSEMBLE_SECRETS)
    if env.get("DA_ADMIN_API_KEY"):
        return env["DA_ADMIN_API_KEY"]
    key = secrets.token_urlsafe(24)
    text = config.DOCASSEMBLE_SECRETS.read_text() if config.DOCASSEMBLE_SECRETS.exists() else ""
    config._private_write(config.DOCASSEMBLE_SECRETS, text + f"DA_ADMIN_API_KEY={key}\n")
    return key


def install() -> str:
    """Upload the interview to the owner's Playground. Returns the interview's address."""
    copy = config.DATA_DIR / FILENAME  # for uploading by hand in the Playground if needed
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(build_yaml())
    key = config.read_env(config.DOCASSEMBLE_SECRETS).get("DA_ADMIN_API_KEY")
    if not key:
        raise RuntimeError("No Docassemble API key. Run  taxsuite setup  first.")
    boundary = "taxsuite" + secrets.token_hex(8)
    parts = []
    for name, value in (("key", key), ("folder", "questions"), ("project", "default")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{FILENAME}"\r\n'
                 "Content-Type: text/yaml\r\n\r\n".encode() + build_yaml().encode() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(BASE + "/api/playground", data=b"".join(parts), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=120):
            pass
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError("Docassemble refused the API key. Its database is older than the key; "
                               "upload the file by hand in the Playground instead.") from exc
        raise RuntimeError(f"Docassemble answered {exc.code}.") from exc
    except OSError as exc:
        raise RuntimeError("Docassemble is not reachable. Turn it on in Settings and press Start everything.") from exc
    return f"http://localhost:8080/interview?i=docassemble.playground1:{FILENAME}"
