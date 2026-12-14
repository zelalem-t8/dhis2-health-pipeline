"""Create (or update) the Superset database connection, datasets, charts and dashboard.

Idempotent: objects are matched by name and updated in place, so it is safe to re-run.

    uv run python superset/bootstrap_dashboard.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

BASE = f"http://127.0.0.1:{os.getenv('SUPERSET_PORT', '8089')}"
DB_NAME = "DHIS2 MCH warehouse"
DASHBOARD_TITLE = "Maternal & child health: national to district"
DASHBOARD_SLUG = "dhis2-mch"
SCHEMA = "marts"


class Superset:
    def __init__(self) -> None:
        self.s = requests.Session()
        r = self.s.post(f"{BASE}/api/v1/security/login", json={
            "username": os.environ["SUPERSET_ADMIN_USER"],
            "password": os.environ["SUPERSET_ADMIN_PASSWORD"],
            "provider": "db", "refresh": True,
        }, timeout=30)
        r.raise_for_status()
        self.s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        csrf = self.s.get(f"{BASE}/api/v1/security/csrf_token/", timeout=30)
        csrf.raise_for_status()
        self.s.headers.update({"X-CSRFToken": csrf.json()["result"], "Referer": BASE})

    def call(self, method: str, path: str, **kw) -> dict:
        r = self.s.request(method, f"{BASE}/api/v1/{path}", timeout=60, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.text else {}

    def find(self, resource: str, column: str, value: str) -> int | None:
        q = json.dumps({"filters": [{"col": column, "opr": "eq", "value": value}]})
        res = self.call("GET", f"{resource}/", params={"q": q})["result"]
        return res[0]["id"] if res else None

    def upsert(self, resource: str, column: str, value: str, payload: dict) -> int:
        existing = self.find(resource, column, value)
        if existing:
            self.call("PUT", f"{resource}/{existing}", json=payload)
            return existing
        return self.call("POST", f"{resource}/", json=payload)["id"]


# ------------------------------------------------------------------ chart helpers

def sql_metric(expr: str, label: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label}


def where(expr: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": expr, "clause": "WHERE"}


def kpi(code: str, subtitle: str) -> dict:
    return {
        "viz_type": "big_number_total",
        "metric": sql_metric("MAX(value)", "value"),
        "adhoc_filters": [where(f"indicator_code = '{code}'")],
        "y_axis_format": ".1f",
        "subheader": subtitle,
        "subtitle": subtitle,
        "header_font_size": 0.4,
        "subheader_font_size": 0.15,
        "time_range": "No filter",
    }


CHARTS = [
    # (name, dataset, params, width, height)
    ("ANC 3rd visit coverage (%)", "mart_national_kpis",
     kpi("anc3_coverage", "of expected pregnancies · last 12 months"), 3, 30),
    ("ANC 1 to 3 dropout (%)", "mart_national_kpis",
     kpi("anc1_3_dropout", "women who start ANC but miss later visits"), 3, 30),
    ("Skilled birth attendance (%)", "mart_national_kpis",
     kpi("skilled_birth_att", "of estimated pregnancies"), 3, 30),
    ("Reporting rate (%)", "mart_national_kpis",
     kpi("reporting_rate", "reproductive health data set"), 3, 30),
    ("ANC 3rd visit coverage by district", "mart_district_scorecard", {
        "viz_type": "echarts_timeseries_bar",
        "x_axis": "district_name",
        "metrics": [sql_metric("MAX(anc3_coverage)", "ANC 3rd visit coverage %")],
        "groupby": [],
        "orientation": "horizontal",
        "x_axis_sort": "ANC 3rd visit coverage %",
        "x_axis_sort_asc": True,
        "show_value": True,
        "show_legend": False,
        "y_axis_format": ".1f",
        "row_limit": 100,
        "adhoc_filters": [],
        "time_range": "No filter",
        "color_scheme": "supersetColors",
    }, 6, 62),
    ("Monthly trend, national", "fct_indicator_monthly", {
        "viz_type": "echarts_timeseries_line",
        "x_axis": "month",
        "time_grain_sqla": "P1M",
        "metrics": [sql_metric("MAX(value)", "value")],
        "groupby": ["indicator_name"],
        "adhoc_filters": [
            where("level = 1"),
            where("indicator_code IN ('anc3_coverage', 'skilled_birth_att', 'anc1_3_dropout')"),
        ],
        "row_limit": 1000,
        "show_legend": True,
        "legendOrientation": "bottom",
        "markerEnabled": True,
        "y_axis_format": ".0f",
        "x_axis_time_format": "%b %Y",
        "rich_tooltip": True,
        "time_range": "No filter",
        "color_scheme": "supersetColors",
    }, 6, 62),
    ("Reporting rate by month, national", "fct_reporting_monthly", {
        "viz_type": "echarts_timeseries_line",
        "x_axis": "month",
        "time_grain_sqla": "P1M",
        "metrics": [sql_metric("MAX(reporting_rate)", "Reporting rate %")],
        "groupby": [],
        "adhoc_filters": [where("level = 1"), where("data_set_code = 'reproductive_health'")],
        "markerEnabled": True,
        "y_axis_format": ".0f",
        "x_axis_time_format": "%b %Y",
        "show_legend": False,
        "time_range": "No filter",
    }, 6, 50),
    ("Data-quality flags", "mart_data_quality_flags", {
        "viz_type": "table",
        "query_mode": "raw",
        "show_cell_bars": False,
        "all_columns": ["severity", "check_name", "org_unit_name", "month", "observed", "threshold", "detail"],
        "order_by_cols": [json.dumps(["check_name", True]), json.dumps(["org_unit_name", True])],
        "row_limit": 100,
        "adhoc_filters": [],
        "time_range": "No filter",
        "table_timestamp_format": "%b %Y",
    }, 6, 50),
    ("District scorecard", "mart_district_scorecard", {
        "viz_type": "table",
        "query_mode": "raw",
        "show_cell_bars": False,
        "all_columns": ["district_name", "anc1_coverage", "anc3_coverage", "anc1_3_dropout",
                        "skilled_birth_att", "penta3_coverage", "reporting_rate",
                        "outlier_values", "low_completeness"],
        "order_by_cols": [json.dumps(["anc3_coverage", False])],
        "row_limit": 100,
        "adhoc_filters": [],
        "time_range": "No filter",
    }, 12, 50),
    ("Largest outliers (facility values)", "fct_outliers", {
        "viz_type": "table",
        "query_mode": "raw",
        "show_cell_bars": False,
        "all_columns": ["data_element_name", "facility_name", "district_name", "month",
                        "value", "median", "times_median", "z_score"],
        "order_by_cols": [json.dumps(["z_score", False])],
        "row_limit": 25,
        "adhoc_filters": [],
        "time_range": "No filter",
        "table_timestamp_format": "%b %Y",
    }, 12, 50),
]

HEADER_MD = (
    "### Built on the DHIS2 public demo database (Sierra Leone)\n"
    "Pipeline: DHIS2 Web API → Python ETL → PostgreSQL (raw) → dbt (staging, marts, tests) → Superset. "
    "Values are the last 12 months; months with reporting below 75% are flagged as incomplete."
)


def layout(chart_ids: list[tuple[int, str, int, int]]) -> dict:
    pos: dict = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": DASHBOARD_TITLE}},
    }

    def add_row(items: list[tuple[str, dict]]) -> None:
        row_id = f"ROW-{len(pos['GRID_ID']['children']) + 1}"
        pos["GRID_ID"]["children"].append(row_id)
        pos[row_id] = {"type": "ROW", "id": row_id, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                       "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for comp_id, comp in items:
            comp["parents"] = ["ROOT_ID", "GRID_ID", row_id]
            pos[row_id]["children"].append(comp_id)
            pos[comp_id] = comp

    add_row([("MARKDOWN-intro", {"type": "MARKDOWN", "id": "MARKDOWN-intro", "children": [],
                                 "meta": {"width": 12, "height": 14, "code": HEADER_MD}})])
    row: list = []
    used = 0
    for chart_id, name, width, height in chart_ids:
        if used + width > 12:
            add_row(row)
            row, used = [], 0
        cid = f"CHART-{chart_id}"
        row.append((cid, {"type": "CHART", "id": cid, "children": [],
                          "meta": {"width": width, "height": height, "chartId": chart_id, "sliceName": name}}))
        used += width
    if row:
        add_row(row)
    return pos


def main() -> int:
    api = Superset()
    reader, pw = os.environ["READER_DB_USER"], os.environ["READER_DB_PASSWORD"]
    uri = (f"postgresql+psycopg2://{reader}:{pw}@{os.getenv('PGHOST', 'localhost')}:"
           f"{os.getenv('PGPORT', '5432')}/{os.environ['WAREHOUSE_DB']}")
    db_id = api.upsert("database", "database_name", DB_NAME, {
        "database_name": DB_NAME, "sqlalchemy_uri": uri, "expose_in_sqllab": True,
    })
    print(f"database   {DB_NAME} (id {db_id})")

    datasets: dict[str, int] = {}
    for table in sorted({c[1] for c in CHARTS}):
        ds_id = api.find("dataset", "table_name", table)
        if ds_id is None:
            ds_id = api.call("POST", "dataset/", json={"database": db_id, "schema": SCHEMA, "table_name": table})["id"]
        else:
            api.call("PUT", f"dataset/{ds_id}/refresh")
        datasets[table] = ds_id
        print(f"dataset    {SCHEMA}.{table} (id {ds_id})")

    placed = []
    for name, table, params, width, height in CHARTS:
        ds_id = datasets[table]
        params = {**params, "datasource": f"{ds_id}__table"}
        chart_id = api.upsert("chart", "slice_name", name, {
            "slice_name": name, "viz_type": params["viz_type"], "datasource_id": ds_id,
            "datasource_type": "table", "params": json.dumps(params),
        })
        placed.append((chart_id, name, width, height))
        print(f"chart      {name} (id {chart_id})")

    dash_id = api.upsert("dashboard", "slug", DASHBOARD_SLUG, {
        "dashboard_title": DASHBOARD_TITLE, "slug": DASHBOARD_SLUG, "published": True,
        "position_json": json.dumps(layout(placed)),
        "json_metadata": json.dumps({"color_scheme": "supersetColors", "refresh_frequency": 0}),
    })
    for chart_id, *_ in placed:
        api.call("PUT", f"chart/{chart_id}", json={"dashboards": [dash_id]})
    print(f"dashboard  {BASE}/superset/dashboard/{DASHBOARD_SLUG}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
