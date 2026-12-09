"""Pipeline: intake -> plan -> team opinions -> build -> test/fix loop -> client update."""
from . import roles, ui
from .llm import run_agent
from .tools import toolset

MAX_FIX_ROUNDS = 3


def run_project(brief, client_email="", client_phone="", team_email=""):
    ctx = f"Client brief:\n{brief}\nClient email: {client_email or 'n/a'}\nClient phone: {client_phone or 'n/a'}\nTeam email: {team_email or 'n/a'}"

    ui.stage("1. Planning")
    t, h = toolset("write_file", "read_file", "ask_human")
    run_agent(roles.PLANNER, ctx, t, h)

    ui.stage("2. Asking the team for opinions on the plan")
    t, h = toolset("read_file", "send_team_message", "send_email")
    run_agent(roles.TEAM_COORDINATOR, ctx + "\nRead PLAN.md and request feedback on it.", t, h)
    feedback = ui.ask("Paste your team's feedback on the plan (leave empty to skip).").strip()
    if feedback:
        t, h = toolset("write_file")
        h["write_file"]("TEAM_FEEDBACK.md", feedback)

    verdict = ""
    for round_no in range(1, MAX_FIX_ROUNDS + 1):
        ui.stage(f"3. Building (round {round_no})")
        t, h = toolset("read_file", "write_file", "list_files", "run_command")
        run_agent(roles.DEVELOPER, "Build/fix the website now.", t, h)

        ui.stage(f"4. Testing (round {round_no})")
        t, h = toolset("read_file", "write_file", "list_files", "run_command", "audit_html", "http_check")
        verdict = run_agent(roles.TESTER, "Test the site.", t, h)
        ui.say(verdict[:500])
        if verdict.strip().startswith("RESULT: PASS"):
            break

    ui.stage("5. Client update")
    t, h = toolset("read_file", "send_email", "call_client", "ask_human")
    status = "passed all tests" if verdict.strip().startswith("RESULT: PASS") else "still has open issues (see TEST_REPORT.md)"
    run_agent(roles.CLIENT_LIAISON,
              ctx + f"\nThe site {status}. Send the client a concise progress update"
                    " and ask for their opinion/approval.", t, h)
    ui.say("Done. Output is in the workspace folder.")
