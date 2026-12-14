"""Extract definitions.

Every extract follows the same contract:

    fetch(client, settings) -> ExtractResult(rows, source, window)

and declares where it lands (raw table), its natural key and its load mode:

- ``replace_all``     metadata snapshots: the table is replaced by what DHIS2 returns now,
                      so renamed or deleted items do not linger.
- ``replace_window``  facts: the periods in the window are deleted and reloaded,
                      so late reports, corrections and deletions in DHIS2 are reflected.

Scope (which indicators, data sets and data elements) comes from config/pipeline.yml and is
resolved against DHIS2 metadata once per run by :class:`Catalog`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date

from etl.dhis2_client import Dhis2Client
from etl.settings import Settings

REPORTING_METRICS = ["REPORTING_RATE", "REPORTING_RATE_ON_TIME", "ACTUAL_REPORTS", "EXPECTED_REPORTS"]
# Monthly reporting rates are meaningful only for data sets reported monthly or more often.
SUB_MONTHLY_PERIOD_TYPES = {"Daily", "Weekly", "WeeklyWednesday", "WeeklyThursday", "WeeklySaturday",
                            "WeeklySunday", "BiWeekly", "Monthly"}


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
    mode: str  # "replace_all" | "replace_window"
    fetch: Callable[[Dhis2Client, Settings], ExtractResult]
    window_column: str | None = None


# ---------------------------------------------------------------- helpers

def last_n_months(n: int, today: date | None = None) -> list[str]:
    """The n complete months before `today`, oldest first, as DHIS2 periods (YYYYMM)."""
    today = today or date.today()
    year, month = today.year, today.month
    out = []
    for _ in range(n):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        out.append(f"{year}{month:02d}")
    return list(reversed(out))


def rolling_window_periods(labels: list[str], today: date | None = None) -> dict[str, list[str]]:
    """Map each rolling-window label to its 12 monthly periods."""
    months = last_n_months(24, today)
    known = {"current_12m": months[12:], "previous_12m": months[:12]}
    unknown = set(labels) - set(known)
    if unknown:
        raise ValueError(f"Unknown rolling windows: {sorted(unknown)}")
    return {label: known[label] for label in labels}


def chunks(items: list, size: int) -> Iterator[list]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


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


def analytics(client: Dhis2Client, dx: list[str], levels: list[int], periods: list[str],
              periods_as_filter: bool = False) -> list[dict]:
    pe = ("filter" if periods_as_filter else "dimension", "pe:" + ";".join(periods))
    body = client.get("analytics", [
        ("dimension", "dx:" + ";".join(dx)),
        ("dimension", ou_levels_param(levels)),
        pe,
        ("skipMeta", "true"),
    ])
    return parse_analytics(body)


# ---------------------------------------------------------------- scope

class Catalog:
    """Resolves the configured scope against DHIS2 metadata, once per client (i.e. per run)."""

    _cache: dict[int, Catalog] = {}

    def __init__(self, client: Dhis2Client, s: Settings):
        sc = s.scope
        inds = client.get("indicators", {"fields": "id", "paging": "false"})["indicators"]
        self.indicator_ids = sorted(
            i["id"] for i in inds
            if (sc.indicators == "all" or i["id"] in sc.indicators) and i["id"] not in sc.exclude_indicators)

        dss = client.get("dataSets", {
            "fields": "id,periodType,dataSetElements[dataElement[id,valueType,domainType]]",
            "paging": "false"})["dataSets"]
        dss = [d for d in dss
               if (sc.data_sets == "all" or d["id"] in sc.data_sets) and d["id"] not in sc.exclude_data_sets]
        self.data_set_ids = sorted(d["id"] for d in dss)
        self.monthly_data_set_ids = sorted(d["id"] for d in dss if d["periodType"] in SUB_MONTHLY_PERIOD_TYPES)
        outlier_types = set(s.outliers.get("period_types", ["Monthly"]))
        self.outlier_data_set_ids = sorted(d["id"] for d in dss if d["periodType"] in outlier_types)
        self.data_element_ids = sorted({
            e["dataElement"]["id"] for d in dss for e in d.get("dataSetElements", [])
            if e["dataElement"].get("domainType") == "AGGREGATE"
            and e["dataElement"].get("valueType") in sc.data_element_value_types})

    @classmethod
    def get(cls, client: Dhis2Client, s: Settings) -> Catalog:
        if id(client) not in cls._cache:
            cls._cache[id(client)] = cls(client, s)
        return cls._cache[id(client)]


# ---------------------------------------------------------------- metadata

def fetch_org_units(client: Dhis2Client, s: Settings) -> ExtractResult:
    rows = []
    for level in s.org_unit_levels:
        geometry = {}
        if level in s.geometry_levels:
            body = client.get("organisationUnits", {
                "filter": f"level:eq:{level}", "fields": "id,geometry", "paging": "false"})
            geometry = {o["id"]: json.dumps(o["geometry"]) for o in body["organisationUnits"] if o.get("geometry")}
        for ou in client.get_paged(
            "organisationUnits", "organisationUnits",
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
                "geometry": geometry.get(ou["id"]),
                "source_last_updated": ou.get("lastUpdated"),
            })
    return ExtractResult(rows, "organisationUnits")


def fetch_indicators(client: Dhis2Client, s: Settings) -> ExtractResult:
    cat = Catalog.get(client, s)
    rows = []
    for batch in chunks(cat.indicator_ids, 100):
        body = client.get("indicators", {
            "filter": f"id:in:[{','.join(batch)}]",
            "fields": "id,code,name,shortName,description,numeratorDescription,denominatorDescription,"
                      "indicatorType[name,factor],indicatorGroups[id,name],lastUpdated",
            "paging": "false",
        })
        for ind in body["indicators"]:
            rows.append({
                "id": ind["id"],
                "code": ind.get("code"),
                "name": ind["name"],
                "short_name": ind.get("shortName"),
                "description": ind.get("description"),
                "numerator_description": ind.get("numeratorDescription"),
                "denominator_description": ind.get("denominatorDescription"),
                "indicator_type": (ind.get("indicatorType") or {}).get("name"),
                "factor": (ind.get("indicatorType") or {}).get("factor"),
                "source_last_updated": ind.get("lastUpdated"),
            })
    return ExtractResult(rows, "indicators")


def fetch_indicator_group_members(client: Dhis2Client, s: Settings) -> ExtractResult:
    cat = set(Catalog.get(client, s).indicator_ids)
    body = client.get("indicatorGroups", {"fields": "id,name,indicators[id]", "paging": "false"})
    rows = [{"group_id": g["id"], "group_name": g["name"], "indicator_id": i["id"]}
            for g in body["indicatorGroups"] for i in g.get("indicators", []) if i["id"] in cat]
    return ExtractResult(rows, "indicatorGroups")


def fetch_data_sets(client: Dhis2Client, s: Settings) -> ExtractResult:
    ids = Catalog.get(client, s).data_set_ids
    body = client.get("dataSets", {
        "filter": f"id:in:[{','.join(ids)}]",
        "fields": "id,code,name,shortName,periodType,timelyDays,lastUpdated",
        "paging": "false",
    })
    rows = [{
        "id": d["id"],
        "code": d.get("code"),
        "name": d["name"].strip(),
        "short_name": d.get("shortName"),
        "period_type": d.get("periodType"),
        "timely_days": d.get("timelyDays"),
        "source_last_updated": d.get("lastUpdated"),
    } for d in body["dataSets"]]
    return ExtractResult(rows, "dataSets")


def fetch_data_elements(client: Dhis2Client, s: Settings) -> ExtractResult:
    cat = Catalog.get(client, s)
    in_scope_sets = set(cat.data_set_ids)
    rows = []
    for batch in chunks(cat.data_element_ids, 100):
        body = client.get("dataElements", {
            "filter": f"id:in:[{','.join(batch)}]",
            "fields": "id,code,name,shortName,formName,valueType,aggregationType,"
                      "dataSetElements[dataSet[id]],dataElementGroups[name],lastUpdated",
            "paging": "false",
        })
        for de in body["dataElements"]:
            sets = sorted({e["dataSet"]["id"] for e in de.get("dataSetElements", [])} & in_scope_sets)
            rows.append({
                "id": de["id"],
                "code": de.get("code"),
                "name": de["name"],
                "short_name": de.get("shortName"),
                "form_name": de.get("formName"),
                "value_type": de.get("valueType"),
                "aggregation_type": de.get("aggregationType"),
                "data_set_ids": sets,
                "group_names": sorted(g["name"].strip() for g in de.get("dataElementGroups", [])),
                "source_last_updated": de.get("lastUpdated"),
            })
    return ExtractResult(rows, "dataElements")


# ---------------------------------------------------------------- facts

def fetch_indicator_values(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Monthly indicator values at the configured levels, batched by indicator."""
    months = last_n_months(s.months)
    rows = []
    for batch in chunks(Catalog.get(client, s).indicator_ids, s.batching["indicators_per_request"]):
        for r in analytics(client, batch, s.levels["indicators"], months):
            rows.append({"indicator_id": r["dx"], "org_unit_id": r["ou"], "period": r["pe"],
                         "value": to_float(r["value"])})
    return ExtractResult(rows, "analytics", window=months)


def fetch_indicator_values_rolling(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Indicator values aggregated over each 12-month window (true ratios, not averages of months)."""
    windows = rolling_window_periods(s.rolling_windows)
    rows = []
    for label, periods in windows.items():
        for batch in chunks(Catalog.get(client, s).indicator_ids, s.batching["indicators_per_request"]):
            for r in analytics(client, batch, s.levels["indicators"], periods, periods_as_filter=True):
                rows.append({"indicator_id": r["dx"], "org_unit_id": r["ou"], "window_label": label,
                             "value": to_float(r["value"])})
    return ExtractResult(rows, "analytics", window=list(windows))


def _reporting_rows(client, s, periods, periods_as_filter, label=None) -> list[dict]:
    rows = []
    for batch in chunks(Catalog.get(client, s).monthly_data_set_ids, s.batching["data_sets_per_request"]):
        dx = [f"{ds}.{m}" for ds in batch for m in REPORTING_METRICS]
        for r in analytics(client, dx, s.levels["reporting_rates"], periods, periods_as_filter):
            data_set_id, metric = r["dx"].split(".", 1)
            row = {"data_set_id": data_set_id, "metric": metric, "org_unit_id": r["ou"]}
            row.update({"window_label": label} if label else {"period": r["pe"]})
            row["value"] = to_float(r["value"])
            rows.append(row)
    return rows


def fetch_reporting_rates(client: Dhis2Client, s: Settings) -> ExtractResult:
    months = last_n_months(s.months)
    return ExtractResult(_reporting_rows(client, s, months, False), "analytics", window=months)


def fetch_reporting_rates_rolling(client: Dhis2Client, s: Settings) -> ExtractResult:
    windows = rolling_window_periods(s.rolling_windows)
    rows = []
    for label, periods in windows.items():
        rows += _reporting_rows(client, s, periods, True, label)
    return ExtractResult(rows, "analytics", window=list(windows))


def fetch_data_element_values(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Monthly data element totals (no disaggregation), batched by data element."""
    months = last_n_months(s.months)
    rows = []
    for batch in chunks(Catalog.get(client, s).data_element_ids, s.batching["data_elements_per_request"]):
        for r in analytics(client, batch, s.levels["data_elements"], months):
            rows.append({"data_element_id": r["dx"], "org_unit_id": r["ou"], "period": r["pe"],
                         "value": to_float(r["value"])})
    return ExtractResult(rows, "analytics", window=months)


def fetch_outliers(client: Dhis2Client, s: Settings) -> ExtractResult:
    """Facility-level outliers in the last 12 months, fetched district by district."""
    conf = s.outliers
    months = last_n_months(12)
    start = f"{months[0][:4]}-{months[0][4:]}-01"
    end_y, end_m = int(months[-1][:4]), int(months[-1][4:])
    nxt = date(end_y + (end_m == 12), end_m % 12 + 1, 1)
    end = date.fromordinal(nxt.toordinal() - 1).isoformat()
    data_sets = Catalog.get(client, s).outlier_data_set_ids

    districts = client.get("organisationUnits", {
        "filter": "level:eq:2", "fields": "id", "paging": "false"})["organisationUnits"]

    rows: dict[tuple, dict] = {}
    for d in districts:
        params = [("ds", ds) for ds in data_sets] + [
            ("ou", d["id"]), ("startDate", start), ("endDate", end),
            ("algorithm", conf["algorithm"]), ("threshold", conf["threshold"]),
            ("maxResults", conf["max_results_per_request"]), ("orderBy", "Z_SCORE")]
        body = client.get("outlierDetection", params)
        values = body.get("outlierValues", [])
        capped = len(values) >= conf["max_results_per_request"]
        for o in values:
            key = (o["de"], o["ou"], o["pe"], o["coc"], o["aoc"])
            rows[key] = {
                "data_element_id": o["de"],
                "data_element_name": o.get("deName"),
                "org_unit_id": o["ou"],
                "period": o["pe"],
                "category_option_combo_id": o["coc"],
                "category_option_combo_name": o.get("cocName"),
                "attribute_option_combo_id": o["aoc"],
                "value": to_float(o.get("value")),
                "median": to_float(o.get("median")),
                "z_score": to_float(o.get("zScore")),
                "lower_bound": to_float(o.get("lowerBound")),
                "upper_bound": to_float(o.get("upperBound")),
                "algorithm": conf["algorithm"],
                "capped": capped,
            }
    return ExtractResult(list(rows.values()), "outlierDetection", window=months)


# ---------------------------------------------------------------- registry

EXTRACTS: list[Extract] = [
    Extract("org_units", "dhis2_org_units", ("id",), "replace_all", fetch_org_units),
    Extract("indicators", "dhis2_indicators", ("id",), "replace_all", fetch_indicators),
    Extract("indicator_groups", "dhis2_indicator_group_members", ("group_id", "indicator_id"),
            "replace_all", fetch_indicator_group_members),
    Extract("data_sets", "dhis2_data_sets", ("id",), "replace_all", fetch_data_sets),
    Extract("data_elements", "dhis2_data_elements", ("id",), "replace_all", fetch_data_elements),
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
    Extract("data_element_values", "dhis2_data_element_values",
            ("data_element_id", "org_unit_id", "period"), "replace_window",
            fetch_data_element_values, window_column="period"),
    Extract("outliers", "dhis2_outliers",
            ("data_element_id", "org_unit_id", "period",
             "category_option_combo_id", "attribute_option_combo_id"), "replace_window",
            fetch_outliers, window_column="period"),
]

EXTRACTS_BY_NAME = {e.name: e for e in EXTRACTS}
