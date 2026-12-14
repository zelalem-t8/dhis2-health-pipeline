import uuid

import pytest

from etl.extractors import Extract, ExtractResult
from etl.loader import EmptyExtractError, load


def _extract(mode="replace_all"):
    return Extract("x", "t", ("id",), mode, fetch=lambda c, s: None, window_column="period")


def test_empty_extract_is_refused_before_touching_the_database():
    with pytest.raises(EmptyExtractError):
        load(conn=None, extract=_extract(), result=ExtractResult([], "src"), run_id=uuid.uuid4())


def test_inconsistent_rows_are_refused():
    rows = [{"id": 1, "a": 1}, {"id": 2, "b": 2}]
    with pytest.raises(ValueError, match="inconsistent"):
        load(conn=None, extract=_extract(), result=ExtractResult(rows, "src"), run_id=uuid.uuid4())


def test_unknown_load_mode_is_refused():
    with pytest.raises(ValueError, match="unknown load mode"):
        load(conn=None, extract=_extract("upsert"), result=ExtractResult([{"id": 1}], "src"), run_id=uuid.uuid4())


def test_replace_window_requires_a_window():
    with pytest.raises(ValueError, match="needs a window"):
        load(conn=None, extract=_extract("replace_window"), result=ExtractResult([{"id": 1}], "src"),
             run_id=uuid.uuid4())
