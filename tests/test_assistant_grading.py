from assistant.grading import first_area, grade, has_number, numbers_in

AREAS = ["Bo", "Bombali", "Kenema", "Kambia", "Kakua", "Western Area"]


def test_numbers_ignore_ranges_and_read_thousands():
    assert [v for v, _ in numbers_in("Penta 1-3 dropout was 34.84% in Kambia")] == [1, 3, 34.84]
    assert [v for v, _ in numbers_in("Inpatient visits per 10 000 people: 1,234.5")] == [10000, 1234.5]


def test_has_number_allows_rounding_to_the_written_precision():
    assert has_number(92.77, "coverage was 92.8%")
    assert has_number(92.77, "about 93%")
    assert has_number(92.77, "92.77 %")
    assert not has_number(92.77, "92.6%")
    assert not has_number(92.77, "91%")


def test_first_area_skips_places_named_in_the_question_and_whole_words_only():
    text = "In Bo district, Kakua chiefdom had the highest value."
    assert first_area(text, AREAS) == "Bo"
    assert first_area(text, AREAS, skip=["Bo"]) == "Kakua"
    assert first_area("Bombali led, then Bo.", AREAS) == "Bombali"


def test_grade_kinds():
    values = {"question": "x", "kind": "values"}
    assert grade(values, "Bo 81.2% and Kenema 64.0%", [(81.2,), (64.0,)], AREAS)[0]
    assert not grade(values, "Bo 81.2%", [(81.2,), (64.0,)], AREAS)[0]

    direction = {"question": "x", "kind": "direction"}
    assert grade(direction, "It fell from 28.26% to 22.97%.", [("down", 22.97, 28.26)], AREAS)[0]
    assert not grade(direction, "It rose from 28.26% to 22.97%.", [("down", 22.97, 28.26)], AREAS)[0]

    chiefdom = {"question": "Which chiefdom in Bo district was highest?", "kind": "first_area"}
    assert grade(chiefdom, "In Bo district, Kakua was highest.", [("Kakua",)], AREAS)[0]

    refusal = {"question": "x", "kind": "refusal"}
    assert grade(refusal, "The database doesn’t have that indicator.", [], AREAS)[0]
    assert not grade(refusal, "Kenema has 120 beds.", [], AREAS)[0]
