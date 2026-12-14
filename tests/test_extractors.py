from datetime import date

import pytest
import responses

from etl.dhis2_client import Dhis2Client, Dhis2Error
from etl.extractors import (
    Catalog,
    chunks,
    fetch_indicator_values,
    fetch_reporting_rates,
    last_n_months,
    parse_analytics,
    rolling_window_periods,
)
from etl.settings import DbSettings, Dhis2Settings, Scope, Settings

BASE = "https://dhis2.example.org"


@pytest.fixture
def settings():
    return Settings(
        dhis2=Dhis2Settings(BASE, "u", "p", max_retries=1),
        db=DbSettings("localhost", 5432, "db", "u", "p"),
        months=12,
        scope=Scope(exclude_indicators=["JUNK"]),
        levels={"indicators": [1, 2], "reporting_rates": [1, 2], "data_elements": [1]},
        batching={"indicators_per_request": 2, "data_sets_per_request": 2, "data_elements_per_request": 2},
    )


def _catalog_metadata():
    responses.get(f"{BASE}/api/indicators", json={"indicators": [{"id": "IND1"}, {"id": "JUNK"}]})
    responses.get(f"{BASE}/api/dataSets", json={"dataSets": [
        {"id": "DS1", "periodType": "Monthly", "dataSetElements": [
            {"dataElement": {"id": "DE1", "valueType": "NUMBER", "domainType": "AGGREGATE"}},
            {"dataElement": {"id": "DE2", "valueType": "TEXT", "domainType": "AGGREGATE"}}]},
        {"id": "DS2", "periodType": "Yearly", "dataSetElements": []},
    ]})


def test_last_n_months_crosses_year_boundary():
    assert last_n_months(3, date(2026, 2, 14)) == ["202511", "202512", "202601"]


def test_last_12_months_excludes_current_month():
    months = last_n_months(12, date(2026, 12, 14))
    assert months[0] == "202512" and months[-1] == "202611" and len(months) == 12


def test_parse_analytics_maps_headers_to_rows():
    body = {"headers": [{"name": "dx"}, {"name": "value"}], "rows": [["a", "1.5"]]}
    assert parse_analytics(body) == [{"dx": "a", "value": "1.5"}]


def test_rolling_windows_are_consecutive_12_month_blocks():
    w = rolling_window_periods(["current_12m", "previous_12m"], date(2026, 12, 14))
    assert w["current_12m"][0] == "202512" and w["current_12m"][-1] == "202611"
    assert w["previous_12m"][0] == "202412" and w["previous_12m"][-1] == "202511"


def test_chunks_split_evenly_with_remainder():
    assert list(chunks([1, 2, 3, 4, 5], 2)) == [[1, 2], [3, 4], [5]]


@responses.activate
def test_catalog_applies_scope_exclusions_and_value_types(settings):
    _catalog_metadata()
    cat = Catalog(Dhis2Client(settings.dhis2), settings)
    assert cat.indicator_ids == ["IND1"]
    assert cat.data_element_ids == ["DE1"]
    assert cat.monthly_data_set_ids == ["DS1"]


@responses.activate
def test_indicator_values_are_typed_and_windowed(settings):
    _catalog_metadata()
    responses.get(f"{BASE}/api/analytics", json={
        "headers": [{"name": "dx"}, {"name": "ou"}, {"name": "pe"}, {"name": "value"}],
        "rows": [["IND1", "OU1", "202601", "66.5"], ["IND1", "OU1", "202602", ""]],
    })
    result = fetch_indicator_values(Dhis2Client(settings.dhis2), settings)
    assert result.rows[0] == {"indicator_id": "IND1", "org_unit_id": "OU1", "period": "202601", "value": 66.5}
    assert result.rows[1]["value"] is None
    assert len(result.window) == 12


@responses.activate
def test_reporting_metrics_are_split_from_dx(settings):
    _catalog_metadata()
    responses.get(f"{BASE}/api/analytics", json={
        "headers": [{"name": "dx"}, {"name": "ou"}, {"name": "pe"}, {"name": "value"}],
        "rows": [["DS1.REPORTING_RATE", "OU1", "202601", "82.4"]],
    })
    row = fetch_reporting_rates(Dhis2Client(settings.dhis2), settings).rows[0]
    assert (row["data_set_id"], row["metric"], row["value"]) == ("DS1", "REPORTING_RATE", 82.4)


@responses.activate
def test_client_retries_then_fails_on_server_errors(settings, monkeypatch):
    monkeypatch.setattr(Dhis2Client, "_sleep", staticmethod(lambda *a: None))
    responses.get(f"{BASE}/api/analytics", status=503)
    with pytest.raises(Dhis2Error):
        Dhis2Client(settings.dhis2).get("analytics")
    assert len(responses.calls) == 2  # first try + one retry


@responses.activate
def test_client_pages_through_collections(settings):
    responses.get(f"{BASE}/api/organisationUnits", match=[responses.matchers.query_param_matcher(
        {"page": "1", "pageSize": "500"}, strict_match=False)],
        json={"organisationUnits": [{"id": "A"}], "pager": {"pageCount": 2}})
    responses.get(f"{BASE}/api/organisationUnits", match=[responses.matchers.query_param_matcher(
        {"page": "2", "pageSize": "500"}, strict_match=False)],
        json={"organisationUnits": [{"id": "B"}], "pager": {"pageCount": 2}})
    items = list(Dhis2Client(settings.dhis2).get_paged("organisationUnits", "organisationUnits", {}))
    assert [i["id"] for i in items] == ["A", "B"]
