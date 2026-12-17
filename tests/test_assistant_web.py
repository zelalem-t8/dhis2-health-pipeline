from datetime import date

from assistant.web import RateLimiter, chart_from_steps

DAY = date(2026, 12, 17)


def test_rate_limiter_per_minute_window_slides():
    limiter = RateLimiter(per_minute=2, per_day=100)
    assert limiter.check("a", now=0, today=DAY) is None
    assert limiter.check("a", now=1, today=DAY) is None
    assert "minute" in limiter.check("a", now=2, today=DAY)
    assert limiter.check("b", now=2, today=DAY) is None  # other visitors are not affected
    assert limiter.check("a", now=61, today=DAY) is None  # the first question left the window


def test_rate_limiter_daily_cap_resets_next_day():
    limiter = RateLimiter(per_minute=100, per_day=2)
    assert limiter.check("a", now=0, today=DAY) is None
    assert limiter.check("b", now=0, today=DAY) is None
    assert "daily" in limiter.check("c", now=0, today=DAY)
    assert limiter.check("c", now=0, today=date(2026, 12, 18)) is None


def test_chart_uses_the_last_multi_area_comparison():
    compare = {"tool": "compare_periods", "result": {
        "indicator": "Dropout rate Penta 1 - 3", "unit": "%", "higher_is_better": False,
        "last_12_months": "Dec 2025 to Nov 2026", "national_last_12_months": 18.47,
        "rows": [{"area": "Kambia", "last_12_months": 34.84, "previous_12_months": 30.1},
                 {"area": "Bo", "last_12_months": 12.0, "previous_12_months": None}]}}
    chart = chart_from_steps([{"tool": "find_indicator", "result": {}}, compare])
    assert chart["title"] == "Dropout rate Penta 1 - 3, Dec 2025 to Nov 2026"
    assert [r["area"] for r in chart["rows"]] == ["Kambia", "Bo"]
    assert chart["national"] == 18.47 and chart["higher_is_better"] is False


def test_no_chart_for_single_area_answers():
    single = {"tool": "compare_periods", "result": {"indicator": "x", "rows": [{"area": "Sierra Leone",
                                                                             "last_12_months": 1.0}]}}
    assert chart_from_steps([single]) is None
    assert chart_from_steps([{"tool": "get_values", "result": {"rows": []}}]) is None
