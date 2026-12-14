"""Extract definitions.

Every extract follows the same contract:

    fetch(client, settings) -> ExtractResult(rows, source, window)

and declares where it lands (raw table), its natural key and its load mode:

- ``upsert``          metadata: insert new rows, update changed ones.
- ``replace_window``  facts: delete the periods in the window, then insert,
                      so corrections and deletions in DHIS2 are reflected.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from etl.dhis2_client import Dhis2Client
from etl.settings import Settings

REPORTING_METRICS = ["REPORTING_RATE", "REPORTING_RATE_ON_TIME", "ACTUAL_REPORTS", "EXPECTED_REPORTS"]


@dataclass
class ExtractResult:
    rows: list[dict]
    source: str
    window: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Extract:
    name: str
    table: str
    key: tuple[str, ...]
    mode: str  # "upsert" | "replace_window"
    fetch: Callable[[Dhis2Client, Settings], ExtractResult]
    window_column: str | None = None


# ---------------------------------------------------------------- helpers

def last_n_months(n: int, today: date | None = None) -> list[str]:
    """The n complete months before `today`, oldest first, as DHIS2 periods (YYYYMM).

    Matches DHIS2's relative period LAST_12_MONTHS when n == 12.
    """
    today = today or date.today()
    year, month = today.year, today.month
    out = []
    for _ in range(n):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        out.append(f"{year}{month:02d}")
    return list(reversed(out))


def window_months(settings: Settings) -> list[str]:
    if settings.relative_period != "LAST_12_MONTHS":
        raise ValueError("Only LAST_12_MONTHS is supported as the rolling window")
    return last_n_months(12)


def parse_analytics(body: dict) -> list[dict]:
    """Turn an analytics response (headers + rows) into a list of dicts."""
    names = [h["name"] for h in body.get("headers", [])]
    return [dict(zip(names, row, strict=True)) for row in body.get("rows", [])]


def to_float(value) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


def ou_levels_param(levels: list[int]) -> str:
    return "ou:" + ";".join(f"LEVEL-{lvl}" for lvl in levels)


# ---------------------------------------------------------------- metadata

def fetch_org_units(client: Dhis2Client, s: Settings) -> ExtractResult:
    rows = []
    for level in s.org_unit_levels:
        for ou in client.get_paged(
            "organisationUnits",
            "organisationUnits",
            {"filter": f"level:eq:{level}",
             "fields": "id,name,shortName,code,level,path,parent[id],openingDate,closedDate,lastUpdated"},
        ):
            rows.append({
                "id": ou["id"],
                "name": ou["name"],
                "short_name": ou.get("shortName"),
                "code": ou.get("code"),
                "level": ou["level"],
                "path": ou["path"],
                "parent_id": (ou.get("parent") or {}).get("id"),
                "opening_date": ou.get("openingDate"),
                "closed_date": ou.get("closedDate"),
                "source_last_updated": ou.get("lastUpdated"),
            })
    return ExtractResult(rows, "organisationUnits")


def fetch_indicators(client: Dhis2Client, s: Settings) -> ExtractResult:
    by_id = {i["id"]: i for i in s.indicators}
    body = client.get("indicators", {
        "filter": f"id:in:[{','.join(by_id)}]",
        "fields": "id,name,shortName,description,numeratorDescription,denominatorDescription,"
                  "indicatorType[name,factor],lastUpdated",
        "paging": "false",
    })
    rows = []
    for ind in body["indicators"]:
        conf = by_id[ind["id"]]
        rows.append({
            "id": ind["id"],
            "code": conf["code"],
            "indicator_group": conf["group"],
            "name": ind["name"],
            "short_name": ind.get("shortName"),
            "description": ind.get("description"),
            "numerator_description": ind.get("numeratorDescription"),
            "denominator_description": ind.get("denominatorDescription"),
            "indicator_type": (ind.get("indicatorType") or {}).get("name"),
            "factor": (ind.get("indicatorType") or {}).get("factor"),
            "source_last_updated": ind.get("lastUpdated"),
        })
    missing = set(by_id) - {r["id"] for r in rows}
    if missing:
        raise ValueError(f"Indicators in config not found in DHIS2: {sorted(missing)}")
    return ExtractResult(rows, "indicators")


def fetch_data_sets(client: Dhis2Client, s: Settings) -> ExtractResult:
    by_id = {d["id"]: d for d in s.data_sets}
    body = client.get("dataSets", {
        "filter": f"id:in:[{','.join(by_id)}]",
        "fields": "id,name,periodType,timelyDays,lastUpdated",
        "paging": "false",
    })
    rows = [{
        "id": d["id"],
        "code": by_id[d["id"]]["code"],
        "name": d["name"],
        "period_type": d.get("periodType"),
        "timely_days": d.get("timelyDays"),
        "source_last_updated": d.get("lastUpdated"),
    } for d in body["dataSets"]]
    return ExtractResult(rows, "dataSets")


# ---------------------------------------------------------------- facts

def fetch_indicator_values(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Monthly indicator values for every org unit at the analytics levels."""
    months = window_months(s)
    body = client.get("analytics", [
        ("dimension", "dx:" + ";".join(s.indicator_ids)),
        ("dimension", ou_levels_param(s.analytics_levels)),
        ("dimension", "pe:" + ";".join(months)),
        ("skipMeta", "true"),
    ])
    rows = [{
        "indicator_id": r["dx"],
        "org_unit_id": r["ou"],
        "period": r["pe"],
        "value": to_float(r["value"]),
    } for r in parse_analytics(body)]
    return ExtractResult(rows, "analytics", window=months)


def fetch_indicator_values_rolling(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Indicator values aggregated over the whole rolling window (not an average of months)."""
    body = client.get("analytics", [
        ("dimension", "dx:" + ";".join(s.indicator_ids)),
        ("dimension", ou_levels_param(s.analytics_levels)),
        ("filter", f"pe:{s.relative_period}"),
        ("skipMeta", "true"),
    ])
    rows = [{
        "indicator_id": r["dx"],
        "org_unit_id": r["ou"],
        "window_label": s.relative_period,
        "value": to_float(r["value"]),
    } for r in parse_analytics(body)]
    return ExtractResult(rows, "analytics", window=[s.relative_period])


def _reporting_dx(s: Settings) -> str:
    return "dx:" + ";".join(f"{d['id']}.{m}" for d in s.data_sets for m in REPORTING_METRICS)


def _split_reporting_dx(dx: str) -> tuple[str, str]:
    data_set_id, metric = dx.split(".", 1)
    return data_set_id, metric


def fetch_reporting_rates(client: Dhis2Client, s: Settings) -> ExtractResult:
    months = window_months(s)
    body = client.get("analytics", [
        ("dimension", _reporting_dx(s)),
        ("dimension", ou_levels_param(s.analytics_levels)),
        ("dimension", "pe:" + ";".join(months)),
        ("skipMeta", "true"),
    ])
    rows = []
    for r in parse_analytics(body):
        data_set_id, metric = _split_reporting_dx(r["dx"])
        rows.append({
            "data_set_id": data_set_id,
            "metric": metric,
            "org_unit_id": r["ou"],
            "period": r["pe"],
            "value": to_float(r["value"]),
        })
    return ExtractResult(rows, "analytics", window=months)


def fetch_reporting_rates_rolling(client: Dhis2Client, s: Settings) -> ExtractResult:
    body = client.get("analytics", [
        ("dimension", _reporting_dx(s)),
        ("dimension", ou_levels_param(s.analytics_levels)),
        ("filter", f"pe:{s.relative_period}"),
        ("skipMeta", "true"),
    ])
    rows = []
    for r in parse_analytics(body):
        data_set_id, metric = _split_reporting_dx(r["dx"])
        rows.append({
            "data_set_id": data_set_id,
            "metric": metric,
            "org_unit_id": r["ou"],
            "window_label": s.relative_period,
            "value": to_float(r["value"]),
        })
    return ExtractResult(rows, "analytics", window=[s.relative_period])


def fetch_outliers(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Facility-level outliers, fetched district by district (DHIS2 caps results per call)."""
    conf = s.outliers
    months = window_months(s)
    start = f"{months[0][:4]}-{months[0][4:]}-01"
    end_y, end_m = int(months[-1][:4]), int(months[-1][4:])
    nxt = date(end_y + (end_m == 12), end_m % 12 + 1, 1)
    end = date.fromordinal(nxt.toordinal() - 1).isoformat()

    districts = client.get("organisationUnits", {
        "filter": "level:eq:2", "fields": "id", "paging": "false"})["organisationUnits"]

    rows: dict[tuple, dict] = {}
    for d in districts:
        body = client.get("outlierDetection", {
            "ds": conf["data_set"],
            "ou": d["id"],
            "startDate": start,
            "endDate": end,
            "algorithm": conf["algorithm"],
            "threshold": conf["threshold"],
            "maxResults": conf["max_results_per_request"],
            "orderBy": "Z_SCORE",
        })
        for o in body.get("outlierValues", []):
            key = (o["de"], o["ou"], o["pe"], o["coc"], o["aoc"])
            rows[key] = {
                "data_element_id": o["de"],
                "data_element_name": o.get("deName"),
                "org_unit_id": o["ou"],
                "period": o["pe"],
                "category_option_combo_id": o["coc"],
                "attribute_option_combo_id": o["aoc"],
                "value": to_float(o.get("value")),
                "median": to_float(o.get("median")),
                "z_score": to_float(o.get("zScore")),
                "lower_bound": to_float(o.get("lowerBound")),
                "upper_bound": to_float(o.get("upperBound")),
                "algorithm": conf["algorithm"],
                "capped": len(body.get("outlierValues", [])) >= conf["max_results_per_request"],
            }
    return ExtractResult(list(rows.values()), "outlierDetection", window=months)


# ---------------------------------------------------------------- registry

EXTRACTS: list[Extract] = [
    Extract("org_units", "dhis2_org_units", ("id",), "upsert", fetch_org_units),
    Extract("indicators", "dhis2_indicators", ("id",), "upsert", fetch_indicators),
    Extract("data_sets", "dhis2_data_sets", ("id",), "upsert", fetch_data_sets),
    Extract("indicator_values", "dhis2_indicator_values",
            ("indicator_id", "org_unit_id", "period"), "replace_window",
            fetch_indicator_values, window_column="period"),
    Extract("indicator_values_rolling", "dhis2_indicator_values_rolling",
            ("indicator_id", "org_unit_id", "window_label"), "replace_window",
            fetch_indicator_values_rolling, window_column="window_label"),
    Extract("reporting_rates", "dhis2_reporting_rates",
            ("data_set_id", "metric", "org_unit_id", "period"), "replace_window",
            fetch_reporting_rates, window_column="period"),
    Extract("reporting_rates_rolling", "dhis2_reporting_rates_rolling",
            ("data_set_id", "metric", "org_unit_id", "window_label"), "replace_window",
            fetch_reporting_rates_rolling, window_column="window_label"),
    Extract("outliers", "dhis2_outliers",
            ("data_element_id", "org_unit_id", "period",
             "category_option_combo_id", "attribute_option_combo_id"), "replace_window",
            fetch_outliers, window_column="period"),
]

EXTRACTS_BY_NAME = {e.name: e for e in EXTRACTS}
