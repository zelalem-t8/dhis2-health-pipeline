"""Score indicator search against the hand-written test set."""

from __future__ import annotations

from dataclasses import dataclass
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
