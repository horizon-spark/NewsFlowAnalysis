from __future__ import annotations

import re

_NUM = r"(\d+(?:[.,]\d+)?)"
_UNIT = r"(?:\s*(тыс\.?|тысяч(?:а|и)?|млн\.?|миллион(?:а|ов)?))?"

_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "deaths": (
        re.compile(rf"\bпогиб(?:ли|ло|ла)?\s+(?:более\s+)?{_NUM}{_UNIT}", re.IGNORECASE),
        re.compile(rf"{_NUM}{_UNIT}\s+(?:человек[а]?\s+)?погиб", re.IGNORECASE),
        re.compile(rf"\bжертв(?:ами)?\s+стали\s+{_NUM}", re.IGNORECASE),
    ),
    "injured": (
        re.compile(rf"\bпострадал(?:и|о)?\s+(?:более\s+)?{_NUM}{_UNIT}", re.IGNORECASE),
        re.compile(rf"{_NUM}{_UNIT}\s+(?:человек[а]?\s+)?пострада", re.IGNORECASE),
        re.compile(rf"\bранен(?:ы|о|а)?\s+{_NUM}", re.IGNORECASE),
        re.compile(rf"\bтравм\w*\s+получил(?:и)?\s+{_NUM}", re.IGNORECASE),
    ),
    "evacuated": (
        re.compile(rf"\bэвакуирован(?:ы|о)?\s+{_NUM}{_UNIT}", re.IGNORECASE),
        re.compile(rf"{_NUM}{_UNIT}\s+(?:человек[а]?\s+)?эвакуир", re.IGNORECASE),
        re.compile(rf"\bэвакуировал(?:и)?\s+{_NUM}{_UNIT}", re.IGNORECASE),
    ),
    "affected": (
        re.compile(rf"\bбез света остались\s+(?:более\s+)?{_NUM}{_UNIT}", re.IGNORECASE),
        re.compile(
            rf"{_NUM}{_UNIT}\s+(?:потребител|жител|человек)\w*\s+(?:остались\s+)?"
            rf"без\s+(?:света|энергии|воды|тепла)",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\bбез\s+(?:света|энергии|воды|тепла)\s+(?:остались\s+)?{_NUM}{_UNIT}",
            re.IGNORECASE,
        ),
    ),
    "missing": (
        re.compile(rf"\bпропал(?:и|о)?\s+{_NUM}{_UNIT}", re.IGNORECASE),
        re.compile(rf"{_NUM}{_UNIT}\s+(?:человек[а]?\s+)?пропал", re.IGNORECASE),
    ),
}

_AREA_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "area_ha": (
        re.compile(
            rf"\bплощад[ьи]\s+(?:пожара\s+)?(?:составила\s+)?{_NUM}\s*"
            rf"(?:га|гектар(?:а|ов)?)",
            re.IGNORECASE,
        ),
    ),
    "area_m2": (
        re.compile(
            rf"\bплощад[ьи]\s+(?:пожара\s+)?(?:составила\s+)?{_NUM}\s*"
            rf"(?:кв\.?\s*м|м2|квадратн\w*\s+метр\w*)",
            re.IGNORECASE,
        ),
    ),
}


def _to_number(raw: str, unit: str | None) -> int | float:
    value = float(raw.replace(",", "."))
    if unit:
        lowered = unit.lower()
        if lowered.startswith("тыс") or lowered.startswith("тысяч"):
            value *= 1_000
        elif lowered.startswith("млн") or lowered.startswith("миллион"):
            value *= 1_000_000
    return int(value) if value.is_integer() else round(value, 2)


def extract_severity(*parts: str | None) -> dict[str, int | float]:
    text = " ".join(part for part in parts if part)
    result: dict[str, int | float] = {}

    for field, patterns in _PATTERNS.items():
        values: list[int | float] = []
        for pattern in patterns:
            for match in pattern.finditer(text):
                unit = match.group(2) if pattern.groups >= 2 else None
                values.append(_to_number(match.group(1), unit))
        if values:
            result[field] = max(values)

    for field, patterns in _AREA_PATTERNS.items():
        values = []
        for pattern in patterns:
            for match in pattern.finditer(text):
                values.append(_to_number(match.group(1), None))
        if values:
            result[field] = max(values)

    return result


def severity_total(severity: dict[str, int | float]) -> float:
    """Провизорная скаляризация для резонанса; калибруется на разметке."""
    return (
        3.0 * float(severity.get("deaths", 0))
        + 2.0 * float(severity.get("injured", 0))
        + float(severity.get("evacuated", 0))
        + float(severity.get("affected", 0)) / 1_000
        + float(severity.get("area_ha", 0)) / 10
        + float(severity.get("area_m2", 0)) / 100_000
        + float(severity.get("missing", 0))
    )
