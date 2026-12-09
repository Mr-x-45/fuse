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
            if not os.getenv("GEMINI_API_KEY"):
                return self.send(400, json.dumps({"error": "Set GEMINI_API_KEY before starting the server."}))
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
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    if host not in ("127.0.0.1", "localhost") and not PASSWORD:
        raise SystemExit("Refusing to listen on a public address without DASHBOARD_PASSWORD set.")
    print(f"Dashboard running at http://{host}:{port}" + ("  (password protected)" if PASSWORD else ""))
    ThreadingHTTPServer((host, port), H).serve_forever()
