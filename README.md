# Web Agency Agent

A team of AI agents that takes a client brief and handles the whole flow:

1. **Planner** writes `PLAN.md`
2. **Team coordinator** messages your team (Slack/email) asking for opinions, then you paste their replies
3. **Developer** builds the site into `workspace/`
4. **Tester** audits it (alt text, viewport, title, links, tests) and the dev fixes issues, up to 3 rounds
5. **Client liaison** emails (or calls) the client with an update and asks for approval

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env      # fill in keys, then:  export $(grep -v '^#' .env | xargs)
python main.py "Portfolio site for a wedding photographer, 4 pages, contact form" \
   --client-email client@example.com --client-phone +919999999999
```

## Web dashboard
```bash
python server.py          # then open http://localhost:8000
```
Fill in the brief, press **Start project**, and watch the five stages. When an email, call or team message
needs approval, or the agent needs your input, a yellow card appears with Approve / Reject or a text box.
Generated files appear at the bottom with a live preview. Each run gets its own `workspace/run-<time>/` folder.
(`python main.py ...` still works if you prefer the terminal.)

## Deploying online
Never expose the dashboard without a password: it can spend your API key and send email/calls.
The server refuses to listen on a public address unless `DASHBOARD_PASSWORD` is set.

**Docker (any host: Render, Railway, Fly.io, a VPS)**
```bash
docker build -t webagent .
docker run -p 8000:8000 \
  -e ANTHROPIC_API_KEY=sk-ant-... -e DASHBOARD_PASSWORD='long-random-password' \
  -e COOKIE_SECURE=0 \            # only for local http tests; leave the default (1) behind https
  -v webagent-data:/data webagent
```
- On Render/Railway/Fly: create a web service from this repo (it detects the Dockerfile), add the environment
  variables from `.env.example` plus `DASHBOARD_PASSWORD` in the host's settings, and attach a disk/volume at `/data`
  so generated sites survive restarts. The platform provides https.
- Keep `DRY_RUN` as is; the "Live mode" checkbox in the dashboard turns real sending on per run.
- Without Docker: `HOST=0.0.0.0 PORT=8000 DASHBOARD_PASSWORD=... COOKIE_SECURE=1 python server.py` behind an https proxy.
- Login is a single shared password with a rate limit. For a team, put it behind your host's access control as well.

**Deploying the websites it builds:** each run's folder in `workspace/` is static. Drag it onto
app.netlify.com/drop, or push it to GitHub Pages / Cloudflare Pages / Vercel.

## Safety
- `DRY_RUN=1` (default): emails, Slack posts and calls are only printed. Set `DRY_RUN=0` to send for real.
- Even when live, every outbound message/call asks `Send this? [y/N]` unless `AUTO_APPROVE=1`.
- File writes are confined to `workspace/`; shell commands are limited to python, pytest, node, npm, npx.
- Always tell clients when they are talking to an automated caller, and only call people who agreed to be contacted.

## Extend it
- Add tools in `agent/tools.py` (schema + function), then give them to a role in `agent/orchestrator.py`.
- Add Playwright for browser tests: write tests into `workspace/` and have the tester run `pytest`.
- Add a deploy step (Netlify/Vercel CLI) and a `git` tool when you're ready.
