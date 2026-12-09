
"""Gemini tool-use loop for the Web Agency Agent."""
import os
from google import genai
from google.genai import types

MODEL = os.getenv("AGENT_MODEL", "gemini-3.5-flash-lite")


def run_agent(system, task, tools, handlers, max_turns=25, log=None):
    from . import ui

    log = log or ui.say
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    declarations = [
        types.FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=t["input_schema"],
        )
        for t in tools
    ]

    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(function_declarations=declarations)],
    )

    history = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=task)],
        )
    ]

    for _ in range(max_turns):
        response = client.models.generate_content(
            model=MODEL,
            contents=history,
            config=config,
        )

        candidate = response.candidates[0]
        history.append(candidate.content)

        calls = response.function_calls or []

        if not calls:
            return response.text or ""

        results = []

        for call in calls:
            log(f"  -> {call.name}({str(call.args)[:90]})")

            try:
                output = handlers[call.name](**dict(call.args or {}))
            except Exception as e:
                output = f"ERROR: {e}"

            results.append(
                types.Part.from_function_response(
                    name=call.name,
                    response={"result": str(output)[:8000]},
                )
            )

        history.append(
            types.Content(role="user", parts=results)
        )

    return "Stopped: max turns reached."
