"""Web dashboard:  python server.py   ->  http://localhost:8000"""
import hmac
import json
import mimetypes
import os
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path

from agent import tools, ui

ROOT = Path(__file__).parent
BASE = tools.WORKSPACE


class WebUI:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.logs, self.stage_no, self.status = [], 0, "idle"
        self.pending, self._ans = None, ""
        self._ev = threading.Event()

    def say(self, msg):
        with self.lock:
            self.logs.append(str(msg))

    def stage(self, title):
        with self.lock:
            self.stage_no = int(title[0])
            self.logs.append(f"== {title} ==")

    def ask(self, prompt, kind="text"):
        self._ev.clear()
        with self.lock:
            self.pending = {"prompt": prompt, "kind": kind}
        self._ev.wait()
        with self.lock:
            self.pending = None
        return self._ans

    def answer(self, text):
        if self.pending:
            self._ans = text
            self._ev.set()


web = WebUI()
ui.set_ui(web)

# ---------- login / sessions ----------
PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
SESSIONS = set()
FAILS = {}  # ip -> (count, first_fail_time)

LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="Login">
<title>Login - Web Agency Agent</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;font:15px system-ui,sans-serif;background:#f6f7f9;color:#1c2230}
form{background:#fff;border:1px solid #e3e6ec;border-radius:12px;padding:24px;width:min(340px,90vw)}
h1{font-size:18px;margin:0 0 16px}input{width:100%;padding:10px;border:1px solid #e3e6ec;border-radius:8px;font:inherit;box-sizing:border-box}
button{width:100%;margin-top:12px;padding:10px;border:0;border-radius:8px;background:#4f46e5;color:#fff;font:inherit;cursor:pointer}
.e{color:#dc2626;font-size:13px;margin-top:10px}
@media(prefers-color-scheme:dark){body{background:#0f1218;color:#e8ebf2}form{background:#171b24;border-color:#262c39}input{background:#0f1218;color:#e8ebf2;border-color:#262c39}}
</style></head><body><form method="post" action="/login"><h1>Web Agency Agent</h1>
<input type="password" name="password" placeholder="Password" autofocus required aria-label="Password">
<button type="submit">Sign in</button>__ERR__</form></body></html>"""


def run_job(job):
    try:
        from agent.orchestrator import run_project
        run_project(**job)
        web.status = "done"
    except Exception as e:  # surface any failure in the dashboard
        web.say(f"ERROR: {e}")
        web.status = "error"


def files():
    return sorted(str(f.relative_to(tools.WORKSPACE)) for f in tools.WORKSPACE.rglob("*") if f.is_file())


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
