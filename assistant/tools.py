"""The three tools the model can call. Each returns plain data plus a `source` line.

The model never writes SQL: it picks a tool and arguments, these functions run fixed,
parameterised queries as the read-only role, and every result says where it came from
so the answer can cite it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row

from assistant.search import IndicatorSearch

MAX_AREAS = 6
LEVELS = {"national": 1, "district": 2, "chiefdom": 3}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "find_indicator",
            "description": (
                "Search the 76 DHIS2 indicators by meaning and return the best matches with their IDs, "
                "units and definitions. Always call this first to get an indicator_id; never guess one."
            ),
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string", "description": "What the user wants to measure."}},
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_values",
            "description": (
                "Monthly values of one indicator for up to 6 areas (country, districts or chiefdoms), "
                "with the same month a year earlier. Use for month-by-month trends and for a specific month. "
                "For a figure over the last 12 months use compare_periods instead: never average these "
                "monthly values yourself."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "indicator_id": {"type": "string"},
                    "areas": {
                        "type": "array", "items": {"type": "string"},
                        "description": "Area names, e.g. ['Sierra Leone', 'Bo']. Defaults to the country.",
                    },
                    "start_month": {"type": "string", "description": "First month, YYYY-MM (or YYYY). Optional."},
                    "end_month": {"type": "string", "description": "Last month, YYYY-MM (or YYYY). Optional."},
                },
                "required": ["indicator_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_periods",
            "description": (
                "Official 12-month values (computed by DHIS2) for the last 12 months and the previous 12, for "
                "one indicator: national, every district, or the chiefdoms of one district. Use for any "
                "'over the last 12 months' or 'this year' figure, for rankings (highest, lowest, best, worst) "
                "and for 'did it go up or down'. To get one district's 12-month value, use level 'district' "
                "and read that district's row."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "indicator_id": {"type": "string"},
                    "level": {"type": "string", "enum": list(LEVELS)},
                    "district": {"type": "string", "description": "Required when level is 'chiefdom'."},
                },
                "required": ["indicator_id", "level"],
            },
        },
    },
]


class ToolError(Exception):
    """A problem the model can fix by calling again with different arguments."""


def month_bound(value: str | None, end: bool = False) -> str:
    """Accept YYYY, YYYY-MM or YYYY-MM-DD and return the first day of the month (Dec/Jan for a bare year)."""
    if not value:
        return "2999-12-01" if end else "1900-01-01"
    m = re.fullmatch(r"\s*(\d{4})(?:-(\d{1,2}))?(?:-\d{1,2})?\s*", value)
    if not m or not 1 <= int(m.group(2) or 1) <= 12:
        raise ToolError(f"Month '{value}' is not valid. Use YYYY-MM, e.g. 2025-06.")
    month = int(m.group(2)) if m.group(2) else (12 if end else 1)
    return f"{m.group(1)}-{month:02d}-01"


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()[:7]  # months only
    return value


def _rows(cur) -> list[dict]:
    return [{k: _plain(v) for k, v in row.items()} for row in cur]


@dataclass
class Tools:
    conn: psycopg.Connection
    search: IndicatorSearch

    def call(self, name: str, arguments: str | dict) -> dict:
        """Run one tool call from the model. Errors come back as data so the model can recover."""
        handlers = {"find_indicator": self.find_indicator, "get_values": self.get_values,
                    "compare_periods": self.compare_periods}
        if name not in handlers:
            return {"error": f"Unknown tool '{name}'. Available tools: {', '.join(handlers)}."}
        try:
            args = json.loads(arguments) if isinstance(arguments, str) else dict(arguments or {})
            return handlers[name](**args)
        except (json.JSONDecodeError, TypeError) as e:
            return {"error": f"Invalid arguments for {name}: {e}"}
        except ToolError as e:
            return {"error": str(e)}
        except psycopg.Error as e:  # never let a query problem end the conversation
            return {"error": f"The query failed ({type(e).__name__}). Try different arguments."}

    # -- helpers -------------------------------------------------------------

    def _indicator(self, indicator_id: str) -> dict:
        with self.conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(
                "SELECT indicator_id, indicator_name, unit, higher_is_better FROM marts.dim_indicator "
                "WHERE indicator_id = %s", (indicator_id,)).fetchone()
        if not row:
            raise ToolError(f"No indicator with id '{indicator_id}'. Call find_indicator to get a valid id.")
        return row

    def _windows(self) -> dict[str, str]:
        rows = self.conn.execute(
            "SELECT window_label, min(month), max(month) FROM marts.fct_indicator_monthly "
            "WHERE window_label IS NOT NULL GROUP BY 1").fetchall()
        return {label: f"{start:%b %Y} to {end:%b %Y}" for label, start, end in rows}

    def _resolve_areas(self, names: list[str]) -> list[tuple[str, str]]:
        resolved, unknown = [], []
        for name in names:
            row = self.conn.execute(
                "SELECT org_unit_id, org_unit_name FROM marts.dim_org_unit "
                "WHERE lower(org_unit_name) = lower(%s) OR lower(org_unit_name) = lower(%s) || ' district' "
                "ORDER BY level LIMIT 1", (name.strip(), name.strip().removesuffix(" district"))).fetchone()
            (resolved if row else unknown).append(row or name)
        if unknown:
            raise ToolError(
                f"Unknown area(s): {', '.join(unknown)}. Use 'Sierra Leone', a district or a chiefdom name.")
        return resolved

    # -- tools ---------------------------------------------------------------

    def find_indicator(self, question: str) -> dict:
        matches = self.search.find(question, k=5)
        with self.conn.cursor(row_factory=dict_row) as cur:
            details = {r["indicator_id"]: r for r in cur.execute(
                "SELECT indicator_id, program_area, unit, higher_is_better, description, "
                "numerator_description, denominator_description FROM marts.dim_indicator "
                "WHERE indicator_id = ANY(%s)", ([m.indicator_id for m in matches],))}
        return {
            "matches": [
                {"indicator_id": m.indicator_id, "name": m.indicator_name, **{
                    k: v for k, v in details[m.indicator_id].items() if k != "indicator_id" and v not in (None, "")}}
                for m in matches
            ],
            "note": "Ranked best first. Pick the one that matches the question; say so if none does.",
            "source": "assistant.indicator_docs (search over DHIS2 indicator metadata)",
        }

    def get_values(self, indicator_id: str, areas: list[str] | None = None,
                   start_month: str | None = None, end_month: str | None = None) -> dict:
        indicator = self._indicator(indicator_id)
        areas = areas or ["Sierra Leone"]
        if len(areas) > MAX_AREAS:
            raise ToolError(f"At most {MAX_AREAS} areas per call; use compare_periods for rankings.")
        resolved = self._resolve_areas(areas)
        start, end = month_bound(start_month), month_bound(end_month, end=True)
        with self.conn.cursor(row_factory=dict_row) as cur:
            rows = _rows(cur.execute(
                "SELECT org_unit_name AS area, month, value, value_last_year FROM marts.fct_indicator_monthly "
                "WHERE indicator_id = %s AND org_unit_id = ANY(%s) AND month BETWEEN %s AND %s "
                "ORDER BY org_unit_name, month",
                (indicator_id, [r[0] for r in resolved], start, end)))
        return {
            "indicator": indicator["indicator_name"], "unit": indicator["unit"],
            "higher_is_better": indicator["higher_is_better"], "rows": rows,
            "note": "No rows means DHIS2 has no data for that area and period." if not rows else None,
            "source": (f"marts.fct_indicator_monthly, indicator {indicator_id}, "
                       f"areas {', '.join(r[1] for r in resolved)} (DHIS2 analytics API, monthly)"),
        }

    def compare_periods(self, indicator_id: str, level: str, district: str | None = None) -> dict:
        indicator = self._indicator(indicator_id)
        if level not in LEVELS:
            raise ToolError(f"level must be one of {', '.join(LEVELS)}")
        where, params = "indicator_id = %s AND level = %s", [indicator_id, LEVELS[level]]
        if level == "chiefdom":
            if not district:
                raise ToolError("Give a district when level is 'chiefdom'.")
            where += " AND lower(district_name) = lower(%s)"
            params.append(district.strip().removesuffix(" district"))
        with self.conn.cursor(row_factory=dict_row) as cur:
            rows = _rows(cur.execute(
                f"SELECT org_unit_name AS area, current_value AS last_12_months, previous_value AS previous_12_months, "
                f"change AS change_in_points, change_pct AS relative_change_pct FROM marts.fct_indicator_12m "
                f"WHERE {where} "
                f"ORDER BY current_value DESC NULLS LAST, org_unit_name", params))
            national = cur.execute(
                "SELECT current_value FROM marts.fct_indicator_12m WHERE indicator_id = %s AND level = 1",
                (indicator_id,)).fetchone()
        windows = self._windows()
        return {
            "indicator": indicator["indicator_name"], "unit": indicator["unit"],
            "higher_is_better": indicator["higher_is_better"],
            "last_12_months": windows.get("current_12m"), "previous_12_months": windows.get("previous_12m"),
            "national_last_12_months": _plain(national["current_value"]) if national else None,
            "rows": rows,
            "note": ("Rows are sorted from the HIGHEST value to the lowest, which is not necessarily best to worst: "
                     "use higher_is_better (null means unknown: then say highest/lowest, not best/worst). "
                     "change_in_points is the difference in the indicator's own unit (percentage points for %); "
                     "relative_change_pct is the change relative to the previous value. Never call a relative "
                     "change 'points', and say 'relative' when you use it."),
            "source": (f"marts.fct_indicator_12m, indicator {indicator_id}, level {level} "
                       "(DHIS2 analytics API, 12 months)"),
        }
