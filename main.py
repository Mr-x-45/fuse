import argparse
import os
import sys

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="AI agent team for building and testing websites")
    ap.add_argument("brief", help="client brief text, or path to a .txt file")
    ap.add_argument("--client-email", default="")
    ap.add_argument("--client-phone", default="")
    ap.add_argument("--team-email", default="")
    a = ap.parse_args()
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY first (see README).")
    brief = open(a.brief, encoding="utf-8").read() if os.path.isfile(a.brief) else a.brief
    from agent.orchestrator import run_project
    run_project(brief, a.client_email, a.client_phone, a.team_email)
