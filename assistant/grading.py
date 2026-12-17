"""Deterministic grading of assistant answers: numbers, place names and refusals, no LLM judge."""

from __future__ import annotations

import re
from decimal import Decimal

# No leading minus: in "Penta 1-3" the "-3" is a range, not a negative number.
_NUMBER = re.compile(r"(?<![\w.])\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?(?![\w.])|(?<![\w.])\d+(?:\.\d+)?(?![\w.])")
UP = ("higher", "increase", "increased", "rose", "risen", "went up", "up from", "improved", "improvement")
DOWN = ("lower", "decrease", "decreased", "fell", "fallen", "dropped", "went down", "down from", "declined",
        "decline", "worsened")
REFUSAL = ("does not", "doesn't", "do not", "don't know", "no indicator", "not available", "not contain",
           "not include", "no such", "no data", "isn't", "is not", "not in the", "cannot", "can't", "unable")


def numbers_in(text: str) -> list[tuple[float, int]]:
    """Every number in the text with its count of decimal places ("10 000" and "1,234" are single numbers)."""
    found = []
    for raw in _NUMBER.findall(text):
        clean = re.sub(r"[ ,]", "", raw)
        found.append((float(clean), len(clean.split(".")[1]) if "." in clean else 0))
    return found


def has_number(expected: float, text: str) -> bool:
    """True if the answer states `expected`, allowing it to be rounded to the precision written."""
    return any(abs(value - expected) <= 0.5 * 10 ** -decimals + 1e-9 for value, decimals in numbers_in(text))


def first_area(text: str, areas: list[str], skip: list[str] = ()) -> str | None:
    """The first area name the text mentions, ignoring areas named in the question."""
    skip_lower = {s.lower() for s in skip}
    best = None
    for area in sorted(areas, key=len, reverse=True):
        if area.lower() in skip_lower:
            continue
        m = re.search(rf"(?<![\w-]){re.escape(area)}(?![\w-])", text, flags=re.IGNORECASE)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), area)
    return best[1] if best else None


def says(text: str, phrases: tuple[str, ...]) -> bool:
    lowered = text.lower().replace("’", "'")
    return any(p in lowered for p in phrases)


def grade(case: dict, answer: str, expected_rows: list[tuple], areas: list[str]) -> tuple[bool, str]:
    """Return (passed, reason) for one answer."""
    kind = case["kind"]
    if kind == "refusal":
        return (True, "refused") if says(answer, REFUSAL) else (False, "did not say the data is missing")
    if not expected_rows:
        return False, "expected-answer query returned no rows"

    if kind == "values":
        expected = [float(v) for row in expected_rows for v in row if isinstance(v, (int, float, Decimal))]
        missing = [v for v in expected if not has_number(v, answer)]
        return (not missing, "all values stated" if not missing else f"missing {missing}")

    if kind == "first_area":
        want = expected_rows[0][0]
        question_areas = [a for a in areas if re.search(rf"(?<![\w-]){re.escape(a)}(?![\w-])", case["question"])]
        got = first_area(answer, areas, skip=question_areas)
        return (got == want, f"first area {got!r}, expected {want!r}")

    if kind == "direction":
        want, current, previous = expected_rows[0]
        right_word = says(answer, UP if want == "up" else DOWN)
        both = has_number(float(current), answer) and has_number(float(previous), answer)
        if right_word and both:
            return True, f"said {want} with both values"
        return False, f"expected '{want}' with {float(current)} and {float(previous)}"

    raise ValueError(f"unknown grading kind {kind!r}")
