"""Answer a question: the model calls tools until it has the numbers, then writes a sourced answer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from assistant.llm import LLMConfig
from assistant.tools import TOOL_SPECS, Tools

MAX_STEPS = 6  # tool rounds before a forced answer; real questions need 2-3
MAX_SEARCHES = 2  # find_indicator calls; more means the indicator isn't there
SEARCH_LIMIT = {"error": "Search limit reached. Do not search again. Answer now: the database has no matching "
                         "indicator; name the closest indicators from the earlier search results."}

SYSTEM_PROMPT = """\
You answer questions about health program data from Sierra Leone's DHIS2 database (the public demo).
Today is {today}. Data covers {first_month} to {last_month}, monthly, for the country, 13 districts \
({districts}) and their chiefdoms.

How to work:
- Call find_indicator first to get the indicator_id. Pick the match that fits the question. If no \
match fits, search at most once more with different words; if still nothing fits, say the database \
has no such indicator and name the closest ones it does have.
- Then call compare_periods for 12-month figures, rankings and up/down questions, or get_values for \
month-by-month trends and a specific month.
- Use only numbers that a tool returned, exactly as returned. Never estimate, extrapolate, average, sum \
or use outside knowledge for figures: 12-month figures come from compare_periods.
- If a tool returns an error, fix the arguments and try again. If data is missing, say "I don't know" \
and what is missing.
- If the period asked about has no data (for example a year before {first_month}), say so, then give the \
nearest period the data does cover, clearly labelled with its dates.

How to answer:
- Lead with the direct answer in one or two sentences, with the numbers and their unit.
- Say which period the numbers cover.
- For best/worst, use higher_is_better from the tool result (for dropout or mortality, lower is better).
- Keep it short: at most about 120 words, plain text, a short list only when comparing several areas.
- End with a line "Source:" naming the indicator, the period and the area(s) used.
- This is demo data; some values are unrealistic (e.g. coverage above 100%). Report them as they are \
and note it when it matters.
"""


@dataclass
class Answer:
    question: str
    text: str
    steps: list[dict] = field(default_factory=list)  # every tool call with its arguments and result
    model: str = ""
    complete: bool = True


def _context(tools: Tools) -> dict[str, str]:
    first, last = tools.conn.execute("SELECT min(month), max(month) FROM marts.fct_indicator_monthly").fetchone()
    districts = [r[0] for r in tools.conn.execute(
        "SELECT org_unit_name FROM marts.dim_org_unit WHERE level = 2 ORDER BY 1")]
    return {"today": date.today().isoformat(), "first_month": f"{first:%b %Y}", "last_month": f"{last:%b %Y}",
            "districts": ", ".join(districts)}


def ask(client, config: LLMConfig, tools: Tools, question: str) -> Answer:
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT.format(**_context(tools))},
        {"role": "user", "content": question},
    ]
    answer = Answer(question=question, text="", model=f"{config.provider}/{config.model}")

    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=config.model, messages=messages, tools=TOOL_SPECS)
        message = response.choices[0].message
        if not message.tool_calls:
            answer.text = (message.content or "").strip()
            return answer

        # Send each tool call back exactly as received: Gemini attaches a thought signature
        # (extra_content) that it requires on the next turn, and rejects the request without it.
        messages.append({
            "role": "assistant", "content": message.content or "",
            "tool_calls": [c.to_dict() for c in message.tool_calls],
        })
        for call in message.tool_calls:
            searches = sum(s["tool"] == "find_indicator" for s in answer.steps)
            if call.function.name == "find_indicator" and searches >= MAX_SEARCHES:
                result = SEARCH_LIMIT
            else:
                result = tools.call(call.function.name, call.function.arguments)
            answer.steps.append({"tool": call.function.name, "arguments": call.function.arguments, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, default=str)})

    # Out of steps: one last request with tools disabled, so the model answers from what it has.
    messages.append({"role": "user", "content": "Stop calling tools. Answer now from the results you already "
                                                "have, or say what is missing."})
    response = client.chat.completions.create(model=config.model, messages=messages, tools=TOOL_SPECS,
                                              tool_choice="none")
    answer.text = (response.choices[0].message.content or "").strip() or (
        "I couldn't finish looking this up. Please try a more specific question.")
    answer.complete = False
    return answer
