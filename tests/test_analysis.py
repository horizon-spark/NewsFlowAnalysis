import pytest

from app.models.enums import ArticleRole, HazardClass
from app.pipeline.analysis import analyze


def test_fire_update_st_petersburg() -> None:
    result = analyze("В Петербурге локализовали пожар в здании, где находится клиника")

    assert result.is_relevant
    assert result.role == ArticleRole.UPDATE
    assert result.hazard_class == HazardClass.FIRE
    assert result.geo == "ru-spb"


def test_fire_incident_volgograd() -> None:
    result = analyze(
        "«Вот подарочек будет хозяевам»: в Волгограде загорелась квартира "
        "исторического дома в центре"
    )

    assert result.is_relevant
    assert result.role == ArticleRole.INCIDENT
    assert result.hazard_class == HazardClass.FIRE
    assert result.geo == "ru-volgograd"


def test_refinery_fire_and_spill_krasnodar() -> None:
    result = analyze(
        "На НПЗ начался пожар, произошел разлив нефти: подробности атаки на Краснодарский край"
    )

    assert result.is_relevant
    assert result.hazard_class == HazardClass.CHEMICAL_OIL
    assert result.geo == "ru-krasnodar"


def test_storm_power_outage_us() -> None:
    result = analyze("В США из-за шторма без света остались более 600 тыс. потребителей")

    assert result.is_relevant
    assert result.hazard_class == HazardClass.METEOROLOGICAL
    assert result.geo == "us"
    assert result.severity["affected"] == 600_000


def test_boat_storm_rostov() -> None:
    result = analyze("В Ростовской области после опрокидывания лодки в шторм ищут двух рыбаков")

    assert result.is_relevant
    assert result.hazard_class == HazardClass.METEOROLOGICAL
    assert result.geo == "ru-rostov"


def test_heating_accident_ivanovo_is_update() -> None:
    result = analyze("В Иванове восстановили теплоснабжение после аварии")

    assert result.is_relevant
    assert result.role == ArticleRole.UPDATE
    assert result.hazard_class == HazardClass.TECHNOGENIC
    assert result.geo == "ru-ivanovo"


def test_fuel_truck_explosion_egypt_severity() -> None:
    result = analyze(
        "Огненный ад по пути к пирамидам: 30 человек погибли при взрыве бензовоза в Египте"
    )

    assert result.is_relevant
    assert result.hazard_class == HazardClass.TECHNOGENIC
    assert result.geo == "eg"
    assert result.severity["deaths"] == 30


def test_forecast_is_warning_without_class() -> None:
    result = analyze(
        "Оперативный ежедневный прогноз ЧС на 27 ноября 2026 г.",
        "В связи с воздействием атмосферных фронтов прогнозируется вероятность ЧС.",
    )

    assert result.is_relevant
    assert result.role == ArticleRole.WARNING
    assert result.hazard_class is None


def test_na_kontrole_is_warning() -> None:
    result = analyze(
        "На контроле МЧС России на 26 ноября 2026 г.",
        "В течение суток произошло несколько происшествий.",
    )

    assert result.is_relevant
    assert result.role == ArticleRole.WARNING


def test_exercise_is_advice_not_incident() -> None:
    result = analyze(
        "Дым на сцене, эвакуация и спасение. В Миассе прошли масштабные учения",
        "По легенде, в здании возник пожар.",
    )

    assert result.is_relevant
    assert result.role == ArticleRole.ADVICE
    assert result.geo == "ru-chelyabinsk"


@pytest.mark.parametrize(
    "title",
    [
        "В Виннице прогремели взрывы",
        "В Запорожской области при атаке дрона ВСУ на автомобиль пострадали три жителя",
        "В результате атаки иранских БПЛА на Кувейт погибли два итальянца",
        "В Горловке мирный житель погиб при атаке дрона ВСУ",
        "В Николаеве прогремел взрыв",
        "В Кривом Роге прогремели взрывы",
    ],
)
def test_military_out_of_scope(title: str) -> None:
    assert analyze(title).is_relevant is False


def test_metaphor_heart_is_irrelevant() -> None:
    result = analyze("«Сердце пожарил на сковороде и съел»: история «кровавого циркача»")

    assert result.is_relevant is False


def test_economic_forecast_is_irrelevant() -> None:
    result = analyze("Мантуров прогнозирует рост товарооборота РФ и Таджикистана в 2026 году")

    assert result.is_relevant is False


def test_crime_is_irrelevant() -> None:
    result = analyze("Омбудсмен навестила братьев и сестер девочки, погибшей от истощения")

    assert result.is_relevant is False


def test_sport_is_irrelevant() -> None:
    assert analyze('ЦСКА впервые обыграл "Спартак" в сезоне КХЛ').is_relevant is False
