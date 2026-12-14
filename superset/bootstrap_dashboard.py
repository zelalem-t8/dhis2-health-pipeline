"""Dashboard as code: create or update the Superset connection, datasets, charts and dashboard.

Idempotent: objects are matched by name and updated in place, and charts that are no longer
defined here are deleted, so it is safe to re-run.

    uv run python superset/bootstrap_dashboard.py
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

BASE = f"http://127.0.0.1:{os.getenv('SUPERSET_PORT', '8089')}"
DB_NAME = "DHIS2 health warehouse"
OLD_DB_NAMES = ["DHIS2 MCH warehouse"]
DASHBOARD_TITLE = "Sierra Leone health programs: national to district"
DASHBOARD_SLUG = "dhis2-health"
OLD_DASHBOARD_SLUGS = ["dhis2-mch"]
SCHEMA = "marts"
NATIONAL = "Sierra Leone"
OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


# ------------------------------------------------------------------ API client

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
        r = self.s.request(method, f"{BASE}/api/v1/{path}", timeout=120, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:800]}")
        return r.json() if r.text else {}

    def find_all(self, resource: str, column: str, value: str) -> list[dict]:
        q = json.dumps({"filters": [{"col": column, "opr": "eq", "value": value}], "page_size": 100})
        return self.call("GET", f"{resource}/", params={"q": q})["result"]

    def find(self, resource: str, column: str, value: str) -> int | None:
        res = self.find_all(resource, column, value)
        return res[0]["id"] if res else None

    def upsert(self, resource: str, column: str, value: str, payload: dict) -> int:
        existing = self.find(resource, column, value)
        if existing:
            self.call("PUT", f"{resource}/{existing}", json=payload)
            return existing
        return self.call("POST", f"{resource}/", json=payload)["id"]


# ------------------------------------------------------------------ chart building blocks

def m(expr: str, label: str) -> dict:
    """An SQL metric."""
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label}


def where(expr: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": expr, "clause": "WHERE"}


def month_range() -> dict:
    """Temporal filter on `month`, so the dashboard's month-range filter applies."""
    return {"expressionType": "SIMPLE", "subject": "month", "operator": "TEMPORAL_RANGE",
            "comparator": "No filter", "clause": "WHERE"}


def col(expr: str, label: str) -> dict:
    """A labelled column for raw-mode tables."""
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label}


def ind(indicator_id: str) -> dict:
    return where(f"indicator_id = '{indicator_id}'")


COMMON = {"time_range": "No filter", "color_scheme": "supersetColors", "row_limit": 10000}


@dataclass
class Chart:
    name: str
    dataset: str
    params: dict
    tab: str
    row: int
    width: int
    height: int = 50
    filters: set[str] = field(default_factory=set)  # native filters that apply to this chart


def big_number_trend(name, indicator_id, tab, row, fmt=".1f"):
    return Chart(name, "fct_indicator_monthly", {
        "viz_type": "big_number", "x_axis": "month", "time_grain_sqla": "P1M",
        "metric": m("MAX(value)", "value"), "adhoc_filters": [ind(indicator_id), month_range()],
        "show_trend_line": True, "start_y_axis_at_zero": False, "compare_lag": 12,
        "compare_suffix": "vs same month last year", "y_axis_format": fmt,
        "header_font_size": 0.35, "subheader_font_size": 0.13, "rolling_type": "None",
    }, tab, row, 3, 42, {"area", "months"})


def line(name, dataset, metrics, tab, row, width, filters_sql=(), groupby=(), height=55,
         filters=frozenset(), fmt=".1f", **extra):
    return Chart(name, dataset, {
        "viz_type": "echarts_timeseries_line", "x_axis": "month", "time_grain_sqla": "P1M",
        "metrics": metrics, "groupby": list(groupby),
        "adhoc_filters": [where(f) for f in filters_sql] + [month_range()],
        "show_legend": True, "legendOrientation": "top", "markerEnabled": True, "markerSize": 5,
        "rich_tooltip": True, "y_axis_format": fmt, "x_axis_time_format": "%b %Y",
        "truncate_metric": True, **extra,
    }, tab, row, width, height, set(filters) | {"months"})


# ------------------------------------------------------------------ the dashboard

ANC3, SBA, PENTA3, SEV_MALN, LLITN = "sB79w2hiLp8", "elTqMUTRgdk", "tUIlpyeeX9N", "vhzPbO1eEyr", "nkjlWUMIdHh"
ANC1, ANC_DROP, PENTA_DROP, MEASLES_DROP = "Uvn6LCg7dVU", "ReUHfIn0pTQ", "EdN7qlmI5FS", "d9thHOJMROr"

TABS = [
    ("overview", "Overview"),
    ("mch", "Maternal & child health"),
    ("programs", "All programs & services"),
    ("districts", "District comparison"),
    ("quality", "Data quality"),
    ("about", "About the data"),
]

INTRO_MD = f"""
#### Health programs in Sierra Leone, from national totals to every district
Built on the **DHIS2 public demo database**: {{indicators}} indicators in 9 program areas, {{data_sets}} data sets,
{{data_elements}} data elements, 13 districts, 152 chiefdoms and 1,166 facilities, over the last 24 months.
Use the filters on the left: **Area** switches every trend between {NATIONAL} and a district,
**Indicator** drives the trend, ranking and map, **Program area** narrows the indicator lists.
"""

ABOUT_MD = """
### How this dashboard is built
**DHIS2 Web API → Python ETL → PostgreSQL → dbt → Superset**, all reproducible from the project repository.

* **Extract.** A config-driven Python ETL pulls every indicator, data set and numeric data element from the
  DHIS2 analytics API, in batches, for the last 24 months, plus metadata, district boundaries and outlier detection.
  Each run is logged with row counts; loads are idempotent (the time window is replaced, so corrections flow through).
* **Model.** dbt turns raw tables into staging views and tested marts: facts at monthly and 12-month grain,
  dimensions, care cascades, district profiles and data-quality flags. 53 data tests run on every build.
* **Program areas.** DHIS2 indicator groups overlap, so each indicator gets one program area: an explicit
  override first, then its most specific group (seeds in `dbt/seeds`).
* **12-month values** are aggregated by DHIS2 over the whole window (true ratios), not averages of months.

### Reading the numbers
* The demo database is generated data. Some values are unrealistic (ANC 1 coverage above 100%, low immunization
  coverage); the **Data quality** tab reports these rather than hiding them.
* Months where few facilities have reported yet are lower than they will be; check the reporting rate first.
"""

CHARTS: list[Chart] = [
    # ---------------- Overview
    big_number_trend("ANC 3rd visit coverage (%)", ANC3, "overview", 1),
    big_number_trend("Skilled birth attendance (%)", SBA, "overview", 1),
    big_number_trend("Penta 3 coverage <1y (%)", PENTA3, "overview", 1),
    big_number_trend("Slept under bed net (%)", LLITN, "overview", 1),
    Chart("Headline indicators: last 12 months vs previous 12", "mart_headline_kpis", {
        "viz_type": "table", "query_mode": "raw",
        "all_columns": [col("label", "Indicator"), col("program_area", "Program area"),
                        col("current_value", "Last 12 months"), col("previous_value", "Previous 12 months"),
                        col("change_pct", "Change %"), col("status", "Status")],
        "order_by_cols": [json.dumps(["sort_order", True])], "show_cell_bars": False,
        "column_config": {"Change %": {"d3NumberFormat": "+.1f"}},
    }, "overview", 2, 8, 50),
    Chart("Reporting rate, last 12 months (%)", "fct_reporting_12m", {
        "viz_type": "gauge_chart", "metric": m("AVG(reporting_rate)", "Reporting rate"), "groupby": [],
        "adhoc_filters": [where("is_active")], "min_val": 0, "max_val": 100, "number_format": ".1f",
        "show_progress": True, "overlap": True, "round_cap": True, "split_number": 5, "animation": False,
        "intervals": "60,80,100", "interval_color_indices": "4,3,2",
    }, "overview", 2, 4, 50, {"area", "data_set"}),
    line("Selected indicator: this year vs last year", "fct_indicator_monthly",
         [m("MAX(value)", "This year"), m("MAX(value_last_year)", "Same month last year")],
         "overview", 3, 8, filters={"area", "indicator"},
         filters_sql=["window_label = 'current_12m'"]),
    Chart("Indicators by program area", "dim_indicator", {
        "viz_type": "pie", "groupby": ["program_area"], "metric": m("COUNT(*)", "Indicators"),
        "donut": True, "show_labels": True, "label_type": "value", "innerRadius": 40, "outerRadius": 70,
        "show_legend": True, "legendOrientation": "bottom", "legendType": "scroll", "labels_outside": False,
        "number_format": ",d",
    }, "overview", 3, 4, 55, {"program"}),

    # ---------------- Maternal & child health
    Chart("Antenatal care cascade (12 months, % of expected pregnancies)", "mart_cascades", {
        "viz_type": "funnel", "groupby": ["step_label"], "metric": m("MAX(value)", "Coverage"),
        "adhoc_filters": [where("cascade = 'Antenatal care'")], "sort_by_metric": False,
        "show_labels": True, "label_type": "key_value", "show_legend": False, "number_format": ".1f",
    }, "mch", 1, 4, 55, {"area"}),
    Chart("Immunization cascade (12 months, % of children <1y)", "mart_cascades", {
        "viz_type": "funnel", "groupby": ["step_label"], "metric": m("MAX(value)", "Coverage"),
        "adhoc_filters": [where("cascade = 'Immunization'")], "sort_by_metric": False,
        "show_labels": True, "label_type": "key_value", "show_legend": False, "number_format": ".1f",
    }, "mch", 1, 4, 55, {"area"}),
    line("Dropout rates (%)", "fct_indicator_monthly", [m("MAX(value)", "value")], "mch", 1, 4,
         groupby=["indicator_name"],
         filters_sql=[f"indicator_id IN ('{ANC_DROP}', '{PENTA_DROP}', '{MEASLES_DROP}')"],
         filters={"area"}, legendOrientation="bottom"),
    Chart("ANC 3rd visit coverage by district and month (%)", "fct_indicator_monthly", {
        "viz_type": "heatmap_v2", "x_axis": "month", "time_grain_sqla": "P1M", "groupby": "district_name",
        "metric": m("MAX(value)", "ANC 3 coverage"),
        "adhoc_filters": [ind(ANC3), where("level = 2"), month_range()],
        "linear_color_scheme": "superset_seq_1", "normalize_across": "heatmap", "show_values": False,
        "show_legend": True, "legend_type": "continuous", "sort_x_axis": "alpha_asc",
        "sort_y_axis": "alpha_asc", "xscale_interval": -1, "yscale_interval": -1,
        "y_axis_format": ".0f", "x_axis_time_format": "%b %y", "left_margin": "auto", "bottom_margin": "auto",
    }, "mch", 2, 12, 60, {"months"}),
    Chart("Maternal care by district, last 12 months (%)", "fct_indicator_12m", {
        "viz_type": "echarts_timeseries_bar", "x_axis": "district_name", "groupby": [],
        "metrics": [
            m(f"MAX(current_value) FILTER (WHERE indicator_id = '{ANC1}')", "ANC 1st visit"),
            m(f"MAX(current_value) FILTER (WHERE indicator_id = '{ANC3}')", "ANC 3rd visit"),
            m(f"MAX(current_value) FILTER (WHERE indicator_id = '{SBA}')", "Skilled birth attendance"),
        ],
        "adhoc_filters": [where("level = 2")], "orientation": "vertical", "show_legend": True,
        "legendOrientation": "top", "y_axis_format": ".0f", "x_axis_sort": "ANC 3rd visit",
        "x_axis_sort_asc": False, "show_value": False, "rich_tooltip": True,
    }, "mch", 3, 8, 55),
    Chart("Severe malnutrition rate by district (%)", "fct_indicator_12m", {
        "viz_type": "echarts_timeseries_bar", "x_axis": "district_name", "groupby": [],
        "metrics": [m("MAX(current_value)", "Severe malnutrition %")],
        "adhoc_filters": [ind(SEV_MALN), where("level = 2")], "orientation": "horizontal",
        "x_axis_sort": "Severe malnutrition %", "x_axis_sort_asc": True, "show_value": True,
        "show_legend": False, "y_axis_format": ".1f",
    }, "mch", 3, 4, 55),
    Chart("ANC 3rd visit coverage across chiefdoms, by district (%)", "fct_indicator_12m", {
        "viz_type": "box_plot", "columns": ["org_unit_name"], "groupby": ["district_name"],
        "metrics": [m("MAX(current_value)", "ANC 3 coverage")],
        "adhoc_filters": [ind(ANC3), where("level = 3")], "whiskerOptions": "Tukey",
        "x_ticks_layout": "45°", "number_format": ".0f", "date_format": "smart_date",
    }, "mch", 4, 12, 55),

    # ---------------- All programs & services
    Chart("Every indicator by district, last 12 months", "fct_indicator_12m", {
        "viz_type": "pivot_table_v2", "groupbyRows": ["program_area", "indicator_name"],
        "groupbyColumns": ["district_name"], "metrics": [m("MAX(current_value)", "value")],
        "adhoc_filters": [where("level <= 2")], "aggregateFunction": "Sum", "valueFormat": ".1f",
        "metricsLayout": "COLUMNS", "rowTotals": False, "colTotals": False, "transposePivot": False,
        "combineMetric": False, "rowOrder": "key_a_to_z", "colOrder": "key_a_to_z",
    }, "programs", 1, 12, 90, {"program"}),
    Chart("Change vs previous 12 months, national (%)", "fct_indicator_12m", {
        "viz_type": "echarts_timeseries_bar", "x_axis": "indicator_name", "groupby": [],
        "metrics": [m("MAX(change_pct)", "Change %")],
        "adhoc_filters": [where("level = 1"), where("change_pct IS NOT NULL")],
        "orientation": "horizontal", "x_axis_sort": "Change %", "x_axis_sort_asc": True,
        "show_value": True, "show_legend": False, "y_axis_format": "+.0f", "row_limit": 100,
    }, "programs", 2, 6, 100, {"program"}),
    Chart("Service volume by program area (data element totals)", "fct_data_element_monthly", {
        "viz_type": "echarts_area", "x_axis": "month", "time_grain_sqla": "P1M",
        "metrics": [m("SUM(value)", "Volume")], "groupby": ["program_area"],
        "adhoc_filters": [where("aggregation_type = 'SUM'"), month_range()], "stack": "Stack",
        "show_legend": True, "legendOrientation": "top", "opacity": 0.7, "markerEnabled": False,
        "y_axis_format": "SMART_NUMBER", "x_axis_time_format": "%b %Y", "rich_tooltip": True,
    }, "programs", 3, 6, 55, {"area", "program", "months"}),
    Chart("Top reported conditions, last 12 months (Morbidity data set)", "fct_data_element_monthly", {
        "viz_type": "echarts_timeseries_bar", "x_axis": "data_element_label", "groupby": [],
        "metrics": [m("SUM(value)", "Cases")],
        "adhoc_filters": [where("data_set_name = 'Morbidity'"), where("window_label = 'current_12m'")],
        "orientation": "horizontal", "x_axis_sort": "Cases", "x_axis_sort_asc": True,
        "show_value": True, "show_legend": False, "y_axis_format": "SMART_NUMBER", "row_limit": 15,
    }, "programs", 3, 6, 55, {"area"}),
    Chart("Service volume, last 12 months: data set and data element", "fct_data_element_monthly", {
        "viz_type": "treemap_v2", "groupby": ["data_set_name", "data_element_label"],
        "metric": m("SUM(value)", "Volume"),
        "adhoc_filters": [where("aggregation_type = 'SUM'"), where("window_label = 'current_12m'")],
        "show_labels": True, "show_upper_labels": True, "label_type": "key", "number_format": "SMART_NUMBER",
        "row_limit": 300,
    }, "programs", 2, 6, 100, {"area", "program"}),

    # ---------------- District comparison
    Chart("Selected indicator by district (map)", "mart_district_map", {
        "viz_type": "deck_polygon", "line_column": "boundary", "line_type": "json",
        "metric": m("MAX(current_value)", "value"), "point_radius_fixed": {"type": "fix", "value": 1000},
        "filled": True, "stroked": True, "extruded": False, "line_width": 1, "line_width_unit": "pixels",
        "multiplier": 1, "linear_color_scheme": "superset_seq_1", "opacity": 75, "num_buckets": 5,
        "legend_position": "tr", "legend_format": ".1f", "reverse_long_lat": False,
        "mapbox_style": OSM_TILES, "autozoom": True, "js_columns": ["district_name"],
        "viewport": {"longitude": -11.8, "latitude": 8.55, "zoom": 6.6, "bearing": 0, "pitch": 0},
        "stroke_color_picker": {"r": 255, "g": 255, "b": 255, "a": 1},
        "fill_color_picker": {"r": 37, "g": 125, "b": 224, "a": 1}, "row_limit": 100,
    }, "districts", 1, 6, 75, {"indicator", "program"}),
    Chart("Selected indicator: district ranking", "fct_indicator_12m", {
        "viz_type": "echarts_timeseries_bar", "x_axis": "district_name", "groupby": [],
        "metrics": [m("MAX(current_value)", "Last 12 months"), m("MAX(national_value)", "National")],
        "adhoc_filters": [where("level = 2")], "orientation": "horizontal",
        "x_axis_sort": "Last 12 months", "x_axis_sort_asc": True, "show_value": False,
        "show_legend": True, "legendOrientation": "top", "y_axis_format": ".1f", "rich_tooltip": True,
    }, "districts", 1, 6, 75, {"indicator", "program"}),
    Chart("ANC 3 vs skilled birth attendance (bubble size = births)", "mart_district_profile", {
        "viz_type": "bubble_v2", "entity": "district_name",
        "x": m("MAX(anc3_coverage)", "ANC 3rd visit coverage %"),
        "y": m("MAX(skilled_birth_attendance)", "Skilled birth attendance %"),
        "size": m("MAX(births_total)", "Births"), "max_bubble_size": "25", "show_legend": False,
        "x_axis_label": "ANC 3rd visit coverage %", "y_axis_label": "Skilled birth attendance %",
        "xAxisFormat": ".0f", "y_axis_format": ".0f", "opacity": 0.7, "row_limit": 100,
        "tooltipSizeFormat": "SMART_NUMBER",
    }, "districts", 2, 6, 60),
    Chart("District profile (selected districts)", "mart_district_profile", {
        "viz_type": "radar", "groupby": ["district_name"],
        "metrics": [
            m("MAX(anc3_coverage)", "ANC 3"), m("MAX(skilled_birth_attendance)", "Skilled birth"),
            m("MAX(penta3_coverage)", "Penta 3"), m("MAX(measles_coverage)", "Measles"),
            m("MAX(slept_under_llitn)", "Bed net use"), m("MAX(exclusive_breastfeeding)", "Excl. breastfeeding"),
        ],
        "show_legend": True, "legendOrientation": "top", "is_circle": False, "show_labels": False,
        "column_config": {}, "row_limit": 13,
    }, "districts", 2, 6, 60, {"district"}),
    Chart("District vs national, every indicator (% difference, capped at ±50)", "fct_indicator_12m", {
        "viz_type": "heatmap_v2", "x_axis": "district_name", "groupby": "indicator_name",
        "metric": m("GREATEST(-50, LEAST(50, MAX(diff_vs_national_pct)))", "% vs national"),
        "adhoc_filters": [where("level = 2")],
        "linear_color_scheme": "red_yellow_blue", "normalize_across": "heatmap", "show_values": False,
        "value_bounds": [-50, 50],
        "show_legend": True, "legend_type": "continuous", "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_asc",
        "xscale_interval": -1, "yscale_interval": -1, "y_axis_format": "+.1f", "left_margin": "auto",
        "bottom_margin": "auto",
    }, "districts", 3, 12, 110, {"program"}),

    # ---------------- Data quality
    Chart("Reporting rate (%)", "fct_reporting_12m", {
        "viz_type": "big_number_total", "metric": m("AVG(reporting_rate)", "Reporting rate"),
        "adhoc_filters": [where("is_active")],
        "subheader": "average across active data sets, last 12 months", "y_axis_format": ".1f",
        "header_font_size": 0.4, "subheader_font_size": 0.13,
    }, "quality", 1, 3, 30, {"area", "data_set"}),
    Chart("Reported on time (%)", "fct_reporting_12m", {
        "viz_type": "big_number_total", "metric": m("AVG(on_time_rate)", "On time"),
        "adhoc_filters": [where("is_active")],
        "subheader": "of expected reports, active data sets", "y_axis_format": ".1f",
        "header_font_size": 0.4, "subheader_font_size": 0.13,
    }, "quality", 1, 3, 30, {"area", "data_set"}),
    Chart("Data-quality flags", "mart_data_quality_flags", {
        "viz_type": "big_number_total", "metric": m("COUNT(*)", "Flags"),
        "subheader": "late reporting, low completeness, coverage over 100%, outliers", "y_axis_format": ",d",
        "header_font_size": 0.4, "subheader_font_size": 0.13,
    }, "quality", 1, 3, 30, {"data_set"}),
    Chart("Outlier values (facility level)", "fct_outliers", {
        "viz_type": "big_number_total", "metric": m("COUNT(*)", "Outliers"),
        "subheader": "modified z-score above 3, last 12 months (minimum)", "y_axis_format": ",d",
        "header_font_size": 0.4, "subheader_font_size": 0.13,
    }, "quality", 1, 3, 30, {"data_set"}),
    Chart("Reporting rate by data set and month (%)", "fct_reporting_monthly", {
        "viz_type": "heatmap_v2", "x_axis": "month", "time_grain_sqla": "P1M", "groupby": "data_set_name",
        "metric": m("AVG(reporting_rate)", "Reporting rate"), "adhoc_filters": [where("is_active"), month_range()],
        "linear_color_scheme": "red_yellow_blue", "normalize_across": "heatmap", "show_values": True,
        "show_legend": True, "legend_type": "continuous", "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_asc",
        "xscale_interval": -1, "yscale_interval": -1, "y_axis_format": ".0f", "x_axis_time_format": "%b %y",
        "left_margin": "auto", "bottom_margin": "auto", "value_bounds": [0, 100],
    }, "quality", 2, 12, 75, {"area", "data_set", "months"}),
    line("Reporting rate and on-time rate (%)", "fct_reporting_monthly",
         [m("AVG(reporting_rate)", "Reporting rate"), m("AVG(on_time_rate)", "On time")],
         "quality", 3, 6, filters_sql=["is_active"], filters={"area", "data_set"}, fmt=".0f"),
    Chart("Reporting rate by district, last 12 months (%)", "fct_reporting_12m", {
        "viz_type": "echarts_timeseries_bar", "x_axis": "district_name", "groupby": [],
        "metrics": [m("AVG(reporting_rate)", "This year"), m("AVG(previous_reporting_rate)", "Previous year")],
        "adhoc_filters": [where("level = 2"), where("is_active")], "orientation": "horizontal",
        "x_axis_sort": "This year",
        "x_axis_sort_asc": True, "show_legend": True, "legendOrientation": "top", "y_axis_format": ".0f",
    }, "quality", 3, 6, 55, {"data_set"}),
    Chart("Flags by check and program area", "mart_data_quality_flags", {
        "viz_type": "sunburst_v2", "columns": ["check_name", "program_area"], "metric": m("COUNT(*)", "Flags"),
        "show_labels": True, "label_type": "key", "number_format": ",d", "show_total": True,
    }, "quality", 4, 4, 60, {"data_set", "program"}),
    Chart("Data-quality flags (detail)", "mart_data_quality_flags", {
        "viz_type": "table", "query_mode": "raw", "show_cell_bars": False,
        "all_columns": ["severity", "check_name", "data_set_name", "org_unit_name", "month", "observed",
                        "threshold", "detail"],
        "order_by_cols": [json.dumps(["check_name", True]), json.dumps(["observed", True])],
        "table_timestamp_format": "%b %Y", "page_length": 20, "include_search": True,
    }, "quality", 4, 8, 60, {"data_set", "program"}),
    Chart("Largest outliers (facility values)", "fct_outliers", {
        "viz_type": "table", "query_mode": "raw", "show_cell_bars": False,
        "all_columns": ["data_element_name", "category_option_combo_name", "facility_name", "district_name",
                        "month", "value", "median", "times_median", "z_score"],
        "order_by_cols": [json.dumps(["z_score", False])], "row_limit": 200, "page_length": 15,
        "table_timestamp_format": "%b %Y", "include_search": True,
    }, "quality", 5, 12, 60, {"data_set", "program"}),
]

# Native filters: (key, name, type, dataset, column, options)
FILTERS = [
    ("area", "Area", "fct_indicator_monthly", "org_unit_name",
     {"single": True, "default": [NATIONAL], "prefilter": "level <= 2",
      "description": f"{NATIONAL} or one district; applies to every trend and total."}),
    ("indicator", "Indicator", "dim_indicator", "indicator_name",
     {"single": True, "default": ["ANC 3 Coverage"], "parent": "program",
      "description": "Drives the year-on-year trend, the district ranking and the map."}),
    ("program", "Program area", "dim_indicator", "program_area",
     {"single": False, "description": "Narrows indicator lists, the pivot table and the heatmaps."}),
    ("district", "Districts to compare", "mart_district_profile", "district_name",
     {"single": False, "default": ["Bo", "Kono", "Western Area", "Koinadugu"],
      "description": "Districts shown in the district profile radar."}),
    ("data_set", "Data set", "dim_data_set", "data_set_name",
     {"single": False, "description": "Narrows the reporting and data-quality charts."}),
    ("months", "Months", None, None, {"description": "Limits every monthly chart to a date range."}),
]


# ------------------------------------------------------------------ layout and filters

def layout(placed: list[tuple[int, Chart]], intro: str) -> dict:
    pos: dict = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["TABS-main"]},
        "TABS-main": {"type": "TABS", "id": "TABS-main", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": DASHBOARD_TITLE}},
    }
    for key, title in TABS:
        tab_id = f"TAB-{key}"
        pos["TABS-main"]["children"].append(tab_id)
        pos[tab_id] = {"type": "TAB", "id": tab_id, "children": [], "parents": ["ROOT_ID", "TABS-main"],
                       "meta": {"text": title, "defaultText": "Tab title", "placeholder": "Tab title"}}

    def add_row(tab: str, row_key: str, items: list[tuple[str, dict]]) -> None:
        tab_id = f"TAB-{tab}"
        row_id = f"ROW-{tab}-{row_key}"
        parents = ["ROOT_ID", "TABS-main", tab_id]
        pos[tab_id]["children"].append(row_id)
        pos[row_id] = {"type": "ROW", "id": row_id, "children": [], "parents": parents,
                       "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for comp_id, comp in items:
            comp["parents"] = [*parents, row_id]
            pos[row_id]["children"].append(comp_id)
            pos[comp_id] = comp

    def markdown(md_id: str, text: str, height: int) -> tuple[str, dict]:
        return md_id, {"type": "MARKDOWN", "id": md_id, "children": [],
                       "meta": {"width": 12, "height": height, "code": text}}

    add_row("overview", "intro", [markdown("MARKDOWN-intro", intro, 22)])
    for tab, _ in TABS:
        rows: dict[int, list] = {}
        for chart_id, c in placed:
            if c.tab == tab:
                rows.setdefault(c.row, []).append(
                    (f"CHART-{chart_id}", {"type": "CHART", "id": f"CHART-{chart_id}", "children": [],
                                           "meta": {"width": c.width, "height": c.height,
                                                    "chartId": chart_id, "sliceName": c.name}}))
        for row_key in sorted(rows):
            add_row(tab, str(row_key), rows[row_key])
    add_row("about", "text", [markdown("MARKDOWN-about", ABOUT_MD, 90)])
    return pos


def native_filters(placed: list[tuple[int, Chart]], datasets: dict[str, int]) -> list[dict]:
    all_ids = [cid for cid, _ in placed]
    tab_of = {cid: f"TAB-{c.tab}" for cid, c in placed}
    out = []
    for key, name, dataset, column, opts in FILTERS:
        in_scope = [cid for cid, c in placed if key in c.filters]
        base = {
            "id": f"NATIVE_FILTER-{key}", "name": name, "type": "NATIVE_FILTER",
            "description": opts.get("description", ""), "cascadeParentIds": [],
            "scope": {"rootPath": ["ROOT_ID"], "excluded": [i for i in all_ids if i not in in_scope]},
            "chartsInScope": in_scope, "tabsInScope": sorted({tab_of[i] for i in in_scope}),
        }
        if key == "months":
            base.update({
                "filterType": "filter_time", "targets": [{}],
                "controlValues": {"enableEmptyFilter": False},
                "defaultDataMask": {"extraFormData": {"time_range": "No filter"},
                                    "filterState": {"value": "No filter"}, "ownState": {}},
            })
        else:
            default = opts.get("default")
            base.update({
                "filterType": "filter_select",
                "targets": [{"datasetId": datasets[dataset], "column": {"name": column}}],
                "controlValues": {"enableEmptyFilter": bool(opts.get("single") and default),
                                  "defaultToFirstItem": False, "multiSelect": not opts.get("single"),
                                  "searchAllOptions": False, "inverseSelection": False, "sortAscending": True},
                "defaultDataMask": (
                    {"extraFormData": {"filters": [{"col": column, "op": "IN", "val": default}]},
                     "filterState": {"value": default, "label": ", ".join(default)}, "ownState": {}}
                    if default else {"extraFormData": {}, "filterState": {}, "ownState": {}}),
                "adhoc_filters": [where(opts["prefilter"])] if opts.get("prefilter") else [],
                "time_range": "No filter",
            })
            if opts.get("parent"):
                base["cascadeParentIds"] = [f"NATIVE_FILTER-{opts['parent']}"]
        out.append(base)
    return out


# ------------------------------------------------------------------ main

def count(api: Superset, db_id: int, sql: str) -> int:
    res = api.call("POST", "sqllab/execute/", json={"database_id": db_id, "sql": sql, "runAsync": False,
                                                     "schema": SCHEMA})
    return int(list(res["data"][0].values())[0])


def main() -> int:
    api = Superset()
    reader, pw = os.environ["READER_DB_USER"], os.environ["READER_DB_PASSWORD"]
    uri = (f"postgresql+psycopg2://{reader}:{pw}@{os.getenv('PGHOST', 'localhost')}:"
           f"{os.getenv('PGPORT', '5432')}/{os.environ['WAREHOUSE_DB']}")

    for old in OLD_DASHBOARD_SLUGS:
        if (old_id := api.find("dashboard", "slug", old)):
            api.call("DELETE", f"dashboard/{old_id}")
    for old in OLD_DB_NAMES:
        if (old_id := api.find("database", "database_name", old)):
            api.call("PUT", f"database/{old_id}", json={"database_name": DB_NAME})

    db_id = api.upsert("database", "database_name", DB_NAME, {
        "database_name": DB_NAME, "sqlalchemy_uri": uri, "expose_in_sqllab": True, "allow_run_async": False,
    })
    print(f"database   {DB_NAME} (id {db_id})")

    needed = sorted({c.dataset for c in CHARTS} | {f[2] for f in FILTERS if f[2]})
    q = json.dumps({"page_size": 100, "columns": ["id", "table_name", "database.id"]})
    existing = {d["table_name"]: d["id"] for d in api.call("GET", "dataset/", params={"q": q})["result"]
                if d["database"]["id"] == db_id}
    # Datasets (and their charts) that this file no longer uses are removed.
    for table, ds_id in existing.items():
        if table not in needed:
            cq = json.dumps({"filters": [{"col": "datasource_id", "opr": "eq", "value": ds_id}], "page_size": 100})
            for ch in api.call("GET", "chart/", params={"q": cq})["result"]:
                api.call("DELETE", f"chart/{ch['id']}")
            api.call("DELETE", f"dataset/{ds_id}")
    datasets: dict[str, int] = {}
    for table in needed:
        ds_id = existing.get(table) or api.call(
            "POST", "dataset/", json={"database": db_id, "schema": SCHEMA, "table_name": table})["id"]
        api.call("PUT", f"dataset/{ds_id}/refresh")
        if table.startswith("fct_") and table.endswith("_monthly"):
            api.call("PUT", f"dataset/{ds_id}", json={"main_dttm_col": "month"})
        datasets[table] = ds_id
    print(f"datasets   {len(datasets)}")

    keep: set[int] = set()
    placed: list[tuple[int, Chart]] = []
    for c in CHARTS:
        ds_id = datasets[c.dataset]
        params = {**COMMON, **c.params, "datasource": f"{ds_id}__table"}
        chart_id = api.upsert("chart", "slice_name", c.name, {
            "slice_name": c.name, "viz_type": params["viz_type"], "datasource_id": ds_id,
            "datasource_type": "table", "params": json.dumps(params),
        })
        keep.add(chart_id)
        placed.append((chart_id, c))
    print(f"charts     {len(placed)}")

    # Remove charts built from these datasets that are no longer defined here.
    for ds_id in datasets.values():
        q = json.dumps({"filters": [{"col": "datasource_id", "opr": "eq", "value": ds_id}], "page_size": 100})
        for ch in api.call("GET", "chart/", params={"q": q})["result"]:
            if ch["id"] not in keep:
                api.call("DELETE", f"chart/{ch['id']}")

    intro = INTRO_MD.format(
        indicators=count(api, db_id, "select count(*) from marts.dim_indicator"),
        data_sets=count(api, db_id, "select count(*) from marts.dim_data_set"),
        data_elements=count(api, db_id, "select count(*) from marts.dim_data_element"),
    )
    dash_id = api.upsert("dashboard", "slug", DASHBOARD_SLUG, {
        "dashboard_title": DASHBOARD_TITLE, "slug": DASHBOARD_SLUG, "published": True,
        "position_json": json.dumps(layout(placed, intro)),
        "json_metadata": json.dumps({
            "color_scheme": "supersetColors", "refresh_frequency": 0, "cross_filters_enabled": True,
            "native_filter_configuration": native_filters(placed, datasets),
        }),
    })
    for chart_id, _ in placed:
        api.call("PUT", f"chart/{chart_id}", json={"dashboards": [dash_id]})
    print(f"dashboard  {BASE}/superset/dashboard/{DASHBOARD_SLUG}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
