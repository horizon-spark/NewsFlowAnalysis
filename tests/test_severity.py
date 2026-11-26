from app.pipeline.severity import extract_severity, severity_total


def test_deaths() -> None:
    assert extract_severity("30 человек погибли при взрыве")["deaths"] == 30
    assert extract_severity("Погибли 12 человек")["deaths"] == 12


def test_injured_and_evacuated() -> None:
    severity = extract_severity("Пострадали 5 человек, эвакуировали 120 жителей")

    assert severity["injured"] == 5
    assert severity["evacuated"] == 120


def test_affected_thousands() -> None:
    severity = extract_severity("Без света остались более 600 тыс. потребителей")

    assert severity["affected"] == 600_000


def test_area() -> None:
    assert extract_severity("Площадь пожара составила 500 кв. м")["area_m2"] == 500
    assert extract_severity("Площадь пожара 10 га")["area_ha"] == 10


def test_total_positive() -> None:
    assert severity_total({"deaths": 2, "injured": 3}) > 0
