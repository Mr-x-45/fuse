"""Tools the agents can call. Everything touching the outside world is gated:
DRY_RUN=1 (default) only prints what would happen; otherwise a human must
approve each email / Slack message / phone call unless AUTO_APPROVE=1."""
import base64
import json
import os
import re
import smtplib
import subprocess
import urllib.parse
import urllib.request
from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path

from . import ui

WORKSPACE = Path(os.getenv("WORKSPACE", "workspace")).resolve()
WORKSPACE.mkdir(parents=True, exist_ok=True)
DRY_RUN = os.getenv("DRY_RUN", "1") == "1"
AUTO_APPROVE = os.getenv("AUTO_APPROVE", "0") == "1"
ALLOWED_CMDS = {"python", "python3", "pytest", "node", "npm", "npx"}


def _safe(path):
    p = (WORKSPACE / path).resolve()
    if WORKSPACE not in p.parents and p != WORKSPACE:
        raise ValueError("path escapes workspace")
    return p


def _approve(action, detail):
    ui.say(f"[APPROVAL] {action}\n{detail}")
    if DRY_RUN:
        return False, "DRY_RUN: not sent. Switch to live mode to send for real."
    if AUTO_APPROVE:
        return True, ""
    ok = ui.ask(f"{action}\n\n{detail}\n\nSend this?", "approve").strip().lower() == "y"
    return ok, "" if ok else "Human declined."


# ---------- file / build tools ----------
def write_file(path, content):
    p = _safe(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"wrote {path} ({len(content)} chars)"


def read_file(path):
    return _safe(path).read_text(encoding="utf-8")


def list_files(path="."):
    base = _safe(path)
    return "\n".join(str(f.relative_to(WORKSPACE)) for f in sorted(base.rglob("*")) if f.is_file()) or "(empty)"


def run_command(command, timeout=120):
    parts = command.split()
    if not parts or parts[0] not in ALLOWED_CMDS:
        return f"Command not allowed. Allowed: {sorted(ALLOWED_CMDS)}"
    r = subprocess.run(parts, cwd=WORKSPACE, capture_output=True, text=True, timeout=timeout)
    return f"exit={r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}"


# ---------- testing tools (stdlib only) ----------
class _Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.issues, self.links, self.has = [], [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.has.add(tag)
        if tag == "meta" and a.get("name") == "viewport":
            self.has.add("viewport")
        if tag == "meta" and a.get("name") == "description":
            self.has.add("description")
        if tag == "img" and not a.get("alt"):
            self.issues.append(f"<img src={a.get('src')}> missing alt text")
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "html" and not a.get("lang"):
            self.issues.append("<html> missing lang attribute")


def audit_html(path):
    """Static checks: title, viewport, description, alt text, h1, broken local links."""
    p = _safe(path)
    parser = _Audit()
    parser.feed(p.read_text(encoding="utf-8"))
    issues = list(parser.issues)
    for need in ("title", "viewport", "description", "h1"):
        if need not in parser.has:
            issues.append(f"missing {need}")
    for href in parser.links:
        if re.match(r"^(https?:|mailto:|tel:|#)", href):
            continue
        if not (p.parent / href.split("#")[0]).exists():
            issues.append(f"broken local link: {href}")
    return "PASS" if not issues else "ISSUES:\n- " + "\n- ".join(issues)


def http_check(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return f"{r.status} {r.headers.get('content-type')} {len(r.read())} bytes"
    except Exception as e:
        return f"FAILED: {e}"


# ---------- communication tools (gated) ----------
def send_email(to, subject, body):
    ok, msg = _approve("EMAIL", f"To: {to}\nSubject: {subject}\n\n{body}")
    if not ok:
        return msg
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = os.environ["SMTP_USER"], to, subject
    m.set_content(body)
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "465"))) as s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(m)
    return "email sent"


def send_team_message(message):
    """Post to the team Slack channel (incoming webhook) to request opinions / reviews."""
    ok, msg = _approve("TEAM MESSAGE (Slack)", message)
    if not ok:
        return msg
    req = urllib.request.Request(os.environ["SLACK_WEBHOOK_URL"],
                                 data=json.dumps({"text": message}).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15)
    return "posted to team channel"


def call_client(phone, script):
    """Place a call via Twilio that reads `script` aloud (text-to-speech)."""
    ok, msg = _approve("PHONE CALL (Twilio)", f"To: {phone}\nScript: {script}")
    if not ok:
        return msg
    sid, tok = os.environ["TWILIO_SID"], os.environ["TWILIO_TOKEN"]
    twiml = f"<Response><Say>{script}</Say></Response>"
    data = urllib.parse.urlencode({"To": phone, "From": os.environ["TWILIO_FROM"], "Twiml": twiml}).encode()
    req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json", data=data)
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{tok}".encode()).decode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return f"call queued: {json.loads(r.read()).get('sid')}"


def ask_human(question):
    return ui.ask(question)


# ---------- schemas ----------
def _t(name, desc, props, req):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": {k: {"type": "string"} for k in props}, "required": req}}


SCHEMAS = {
    "write_file": _t("write_file", "Create/overwrite a file in the project workspace.", ["path", "content"], ["path", "content"]),
    "read_file": _t("read_file", "Read a workspace file.", ["path"], ["path"]),
    "list_files": _t("list_files", "List workspace files.", ["path"], []),
    "run_command": _t("run_command", "Run an allowed command (python, pytest, node, npm, npx) in the workspace.", ["command"], ["command"]),
    "audit_html": _t("audit_html", "Static quality audit of an HTML file.", ["path"], ["path"]),
    "http_check": _t("http_check", "GET a URL and report status.", ["url"], ["url"]),
    "send_email": _t("send_email", "Email a client or teammate (needs human approval).", ["to", "subject", "body"], ["to", "subject", "body"]),
    "send_team_message": _t("send_team_message", "Message the team channel asking for opinions/reviews (needs approval).", ["message"], ["message"]),
    "call_client": _t("call_client", "Phone a client with a spoken script (needs approval).", ["phone", "script"], ["phone", "script"]),
    "ask_human": _t("ask_human", "Ask the owner a question and wait for the answer.", ["question"], ["question"]),
}
HANDLERS = {n: globals()[n] for n in SCHEMAS}


def toolset(*names):
    return [SCHEMAS[n] for n in names], {n: HANDLERS[n] for n in names}
