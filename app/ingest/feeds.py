from dataclasses import dataclass


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    source: str
    kind: str
    is_official: bool = False


# Проверены вручную 26.11.2026. Общие фиды — естественный поток для prevalence/precision;
# МЧС — обогащённый официальный поток с полным текстом (yandex:full-text) для positives,
# ролей, классов и credibility. Регионы МЧС совпадают с регионами 74.ru и v1.ru.
FEEDS: tuple[Feed, ...] = (
    Feed(
        name="tass",
        url="https://tass.ru/rss/v2.xml",
        source="ТАСС",
        kind="media",
    ),
    Feed(
        name="ria",
        url="https://ria.ru/export/rss2/archive/index.xml",
        source="РИА Новости",
        kind="media",
    ),
    Feed(
        name="interfax",
        url="https://www.interfax.ru/rss.asp",
        source="Интерфакс",
        kind="media",
    ),
    Feed(
        name="74",
        url="https://74.ru/rss/",
        source="74.ru",
        kind="regional",
    ),
    Feed(
        name="v1",
        url="https://v1.ru/rss/",
        source="v1.ru",
        kind="regional",
    ),
    Feed(
        name="mchs",
        url="https://www.mchs.gov.ru/deyatelnost/press-centr/novosti/rss",
        source="МЧС России",
        kind="official",
        is_official=True,
    ),
    Feed(
        name="mchs_oper",
        url="https://www.mchs.gov.ru/deyatelnost/press-centr/operativnaya-informaciya/rss",
        source="МЧС России",
        kind="official",
        is_official=True,
    ),
    Feed(
        name="mchs74",
        url="https://74.mchs.gov.ru/deyatelnost/press-centr/novosti/rss",
        source="МЧС Челябинской области",
        kind="official",
        is_official=True,
    ),
    Feed(
        name="mchs34",
        url="https://34.mchs.gov.ru/deyatelnost/press-centr/novosti/rss",
        source="МЧС Волгоградской области",
        kind="official",
        is_official=True,
    ),
)
