"""Minimal tool-use loop around the Claude API."""
import os

import anthropic

MODEL = os.getenv("AGENT_MODEL", "claude-sonnet-5-5")


def run_agent(system, task, tools, handlers, max_turns=25, log=None):
    from . import ui
    log = log or ui.say
    """Run one agent until it stops calling tools. Returns its final text."""
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": task}]
    for _ in range(max_turns):
        resp = client.messages.create(
            model=MODEL, max_tokens=4096, system=system,
            tools=tools, messages=messages,
        )
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text")
        results = []
        for b in resp.content:
            if b.type != "tool_use":
                continue
            log(f"  -> {b.name}({str(b.input)[:90]})")
            try:
                out = handlers[b.name](**b.input)
            except Exception as e:  # report errors to the model so it can recover
                out = f"ERROR: {e}"
            results.append({"type": "tool_result", "tool_use_id": b.id,
                            "content": str(out)[:8000]})
        messages.append({"role": "user", "content": results})
    return "Stopped: max turns reached."
