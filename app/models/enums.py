from enum import StrEnum

from sqlalchemy import Enum as SAEnum


class EventKind(StrEnum):
    INCIDENT = "incident"
    WARNING = "warning"
    BACKGROUND = "background"


class HazardClass(StrEnum):
    FIRE = "fire"
    GEOLOGICAL = "geological"
    HYDROLOGICAL = "hydrological"
    METEOROLOGICAL = "meteorological"
    TECHNOGENIC = "technogenic"
    CHEMICAL_OIL = "chemical_oil"
    OTHER = "other"


class OtherReason(StrEnum):
    OUT_OF_SCOPE = "out_of_scope"
    LOW_CONFIDENCE = "low_confidence"
    UNCLASSIFIED_ML = "unclassified_ml"


class ArticleRole(StrEnum):
    INCIDENT = "incident"
    UPDATE = "update"
    WARNING = "warning"
    ADVICE = "advice"
    MENTION = "mention"


class EventCause(StrEnum):
    NATURAL = "natural"
    TECHNOGENIC = "technogenic"
    MIXED = "mixed"


class EventMedium(StrEnum):
    AIR = "air"
    LAND = "land"
    WATER = "water"


class EventStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


def enum_type(enum_cls: type[StrEnum], name: str) -> SAEnum:
    """Нативный PostgreSQL-enum со значениями из StrEnum, а не с именами членов."""
    return SAEnum(
        enum_cls,
        name=name,
        values_callable=lambda cls: [member.value for member in cls],
        validate_strings=True,
    )
