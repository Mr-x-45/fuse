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
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def authed(self):
        if not PASSWORD:
            return True  # localhost-only mode, no password configured
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return "sid" in c and c["sid"].value in SESSIONS

    def redirect(self, where, cookie=None):
        self.send_response(303)
        self.send_header("Location", where)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def login(self):
        ip = self.client_address[0]
        n, t0 = FAILS.get(ip, (0, time.time()))
        if time.time() - t0 > 300:
            n, t0 = 0, time.time()
        if n >= 10:
            return self.send(429, LOGIN_PAGE.replace("__ERR__", '<div class="e">Too many attempts. Try again in a few minutes.</div>'), "text/html; charset=utf-8")
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        pw = (urllib.parse.parse_qs(body).get("password") or [""])[0]
        if hmac.compare_digest(pw.encode(), PASSWORD.encode()):
            sid = secrets.token_urlsafe(32)
            SESSIONS.add(sid)
            FAILS.pop(ip, None)
            flags = "HttpOnly; SameSite=Strict; Path=/; Max-Age=86400" + ("; Secure" if COOKIE_SECURE else "")
            return self.redirect("/", f"sid={sid}; {flags}")
        FAILS[ip] = (n + 1, t0)
        time.sleep(1)
        self.send(401, LOGIN_PAGE.replace("__ERR__", '<div class="e">Wrong password.</div>'), "text/html; charset=utf-8")

    def do_GET(self):
        if self.path == "/login":
            return self.send(200, LOGIN_PAGE.replace("__ERR__", ""), "text/html; charset=utf-8")
        if self.path == "/logout":
            return self.redirect("/login", "sid=; Max-Age=0; Path=/")
        if not self.authed():
            return self.redirect("/login") if self.path == "/" else self.send(401, "{}")
        if self.path == "/":
            return self.send(200, (ROOT / "web" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/state":
            with web.lock:
                s = {"status": web.status, "stage": web.stage_no, "logs": web.logs,
                     "pending": web.pending, "files": files(), "dry_run": tools.DRY_RUN}
            return self.send(200, json.dumps(s))
        if self.path.startswith("/preview/"):
            rel = self.path[len("/preview/"):].split("?")[0]
            p = (tools.WORKSPACE / rel).resolve()
            if tools.WORKSPACE in p.parents and p.is_file():
                ctype = mimetypes.guess_type(p.name)[0] or "text/plain"
                if p.suffix in (".md", ".txt"):
                    ctype = "text/plain"
                return self.send(200, p.read_bytes(), ctype + "; charset=utf-8")
        self.send(404, "not found", "text/plain")

    def do_POST(self):
        if self.path == "/login":
            return self.login()
        if not self.authed():
            return self.send(401, "{}")
        n = int(self.headers.get("Content-Length", 0))
        d = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/start":
            if web.status == "running":
                return self.send(409, json.dumps({"error": "A run is already in progress."}))
            if not os.getenv("ANTHROPIC_API_KEY"):
                return self.send(400, json.dumps({"error": "Set ANTHROPIC_API_KEY before starting the server."}))
            if not d.get("brief", "").strip():
                return self.send(400, json.dumps({"error": "Please enter a client brief."}))
            web.reset()
            web.status = "running"
            tools.DRY_RUN = not d.get("live", False)
            tools.WORKSPACE = BASE / time.strftime("run-%Y%m%d-%H%M%S")
            tools.WORKSPACE.mkdir(parents=True, exist_ok=True)
            job = {"brief": d["brief"], "client_email": d.get("client_email", ""),
                   "client_phone": d.get("client_phone", ""), "team_email": d.get("team_email", "")}
            threading.Thread(target=run_job, args=(job,), daemon=True).start()
            return self.send(200, "{}")
        if self.path == "/respond":
            web.answer(d.get("answer", ""))
            return self.send(200, "{}")
        self.send(404, "{}")


if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    if host not in ("127.0.0.1", "localhost") and not PASSWORD:
        raise SystemExit("Refusing to listen on a public address without DASHBOARD_PASSWORD set.")
    print(f"Dashboard running at http://{host}:{port}" + ("  (password protected)" if PASSWORD else ""))
    ThreadingHTTPServer((host, port), H).serve_forever()
