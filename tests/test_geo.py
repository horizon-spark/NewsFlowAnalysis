from app.pipeline.geo import extract_geo, geo_label


def test_geo_city_and_region() -> None:
    assert extract_geo("В Челябинской области") == "ru-chelyabinsk"
    assert extract_geo("в Миассе") == "ru-chelyabinsk"
    assert extract_geo("В Петербурге") == "ru-spb"
    assert extract_geo("В США") == "us"
    assert extract_geo("В Виннице") == "ua"
    assert extract_geo("Ничего не найдено") is None


def test_geo_longest_alias_wins() -> None:
    assert extract_geo("Нижний Новгород") == "ru-nizhny"
    assert extract_geo("Ростовская область") == "ru-rostov"


def test_geo_label() -> None:
    assert geo_label("ru-spb") == "Санкт-Петербург и Ленинградская область"
    assert geo_label(None) is None
