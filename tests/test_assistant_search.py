from assistant.documents import build_document, expand_terms
from assistant.search import reciprocal_rank_fusion

ROW = {
    "indicator_id": "EdN7qlmI5FS",
    "indicator_name": "Dropout rate Penta 1 - 3",
    "indicator_short_name": "Dropout Rate Penta 1-3",
    "program_area": "Immunization",
    "dhis2_groups": "Immunization",
    "indicator_type": "Per cent",
    "unit": "%",
    "higher_is_better": False,
    "description": "",
    "numerator_description": "(Penta1 under 1 year)-( Penta 3 under 1year)",
    "denominator_description": "(Penta1 among children 0 to 11 months)",
}


def test_document_carries_definition_when_description_is_empty():
    doc = build_document(ROW)
    assert doc.indicator_name == "Dropout rate Penta 1 - 3"
    assert "Numerator: (Penta1 under 1 year)-( Penta 3 under 1year)" in doc.content
    assert "Denominator: (Penta1 among children 0 to 11 months)" in doc.content
    assert "Lower is better." in doc.content
    assert "Description" not in doc.content


def test_document_expands_abbreviations():
    assert "Penta = pentavalent vaccine" in build_document(ROW).content


def test_document_hash_changes_with_content():
    assert build_document(ROW).content_hash != build_document({**ROW, "unit": "per 1000"}).content_hash


def test_expand_terms_matches_whole_words_only():
    assert expand_terms("ANC TT2 coverage") == (
        "ANC = antenatal care visits during pregnancy; TT2 = second dose of tetanus toxoid vaccine"
    )
    assert expand_terms("ERROR in WATER supply") == ""
    assert expand_terms("Penta1 among children") == ""  # "Penta1" is not the bare term


def test_rrf_rewards_agreement_between_rankings():
    scores = reciprocal_rank_fusion([["a", "b", "c"], ["b", "c"]], k=60)
    assert max(scores, key=scores.get) == "b"
    assert scores["a"] == 1 / 61
    assert scores["b"] == 1 / 62 + 1 / 61
