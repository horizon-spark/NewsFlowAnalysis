from dataclasses import dataclass


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    source: str
    kind: str
    is_official: bool = False


# Проверены вручную 26.11.2026. У МЧС и Росгидромета RSS не обнаружен —
# для них понадобится отдельный HTML-адаптер, это шаг развития.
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
)
