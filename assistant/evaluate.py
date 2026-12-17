"""Score indicator search against the hand-written test set."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from pathlib import Path

import yaml

from assistant.search import IndicatorSearch

CASES = Path(__file__).parent / "eval" / "search_cases.yml"


@dataclass(frozen=True)
class CaseResult:
    question: str
    expect: list[str]
    got: list[str]
    rank: int | None  # position of the first acceptable answer, 1-based


def load_cases(path: Path = CASES) -> list[dict]:
    return yaml.safe_load(path.read_text())


def evaluate(search: IndicatorSearch, cases: list[dict], k: int = 5) -> list[CaseResult]:
    results = []
    for case in cases:
        got = [m.indicator_name for m in search.find(case["question"], k=k)]
        rank = next((i for i, name in enumerate(got, start=1) if name in case["expect"]), None)
        results.append(CaseResult(case["question"], case["expect"], got, rank))
    return results


def summary(results: list[CaseResult]) -> dict[str, float]:
    n = len(results)
    return {
        "cases": n,
        "hit@1": sum(r.rank == 1 for r in results) / n,
        "hit@3": sum(r.rank is not None and r.rank <= 3 for r in results) / n,
        "hit@5": sum(r.rank is not None for r in results) / n,
    }


# -- answer accuracy ---------------------------------------------------------------

ANSWER_CASES = Path(__file__).parent / "eval" / "answer_cases.yml"
RESULTS_DIR = Path(__file__).parent / "eval" / "results"


def evaluate_answers(client, config, tools, pause_seconds: float = 0.0, only: list[str] | None = None) -> dict:
    """Ask every test question, grade the answers, and save the full record as JSON."""
    import json
    import time
    from datetime import datetime

    from assistant.agent import ask
    from assistant.grading import grade

    cases = [c for c in yaml.safe_load(ANSWER_CASES.read_text()) if not only or c["id"] in only]
    areas = [r[0] for r in tools.conn.execute("SELECT org_unit_name FROM marts.dim_org_unit WHERE level > 1")]
    records = []
    for i, case in enumerate(cases):
        if i and pause_seconds:
            time.sleep(pause_seconds)  # stay inside free-tier requests-per-minute limits
        started = time.monotonic()
        try:
            answer = ask(client, config, tools, case["question"])
            text, steps = answer.text, answer.steps
        except Exception as e:  # a provider error is a failed case, not a crashed run
            text, steps = f"ERROR {type(e).__name__}: {e}", []
        expected = [tuple(r) for r in tools.conn.execute(case["sql"])] if case.get("sql") else []
        passed, reason = grade(case, text, expected, areas)
        used = sorted({json.loads(s["arguments"] or "{}").get("indicator_id") for s in steps
                       if s["tool"] in ("get_values", "compare_periods")} - {None})
        records.append({
            "id": case["id"], "question": case["question"], "passed": passed, "reason": reason,
            "right_indicator": None if not case.get("indicator") else bool(set(used) & set(case["indicator"])),
            "seconds": round(time.monotonic() - started, 1), "tool_calls": len(steps), "answer": text,
            "expected": [[float(v) if isinstance(v, (int, float)) or hasattr(v, "as_tuple") else v for v in r]
                         for r in expected],
            "steps": [{"tool": s["tool"], "arguments": s["arguments"]} for s in steps],
        })

    run = {
        "model": f"{config.provider}/{config.model}",
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "passed": sum(r["passed"] for r in records), "cases": len(records), "results": records,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"answers-{config.provider}.json").write_text(json.dumps(run, indent=2, default=str) + "\n")
    return run
