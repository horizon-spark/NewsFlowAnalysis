from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.enums import ArticleRole, HazardClass, OtherReason
from app.pipeline.geo import extract_geo
from app.pipeline.severity import extract_severity


@dataclass(frozen=True)
class ArticleAnalysis:
    is_relevant: bool
    role: ArticleRole | None = None
    hazard_class: HazardClass | None = None
    other_reason: OtherReason | None = None
    geo: str | None = None
    severity: dict[str, int | float] = field(default_factory=dict)
    score: float = 0.0
    reasons: tuple[str, ...] = ()
    needs_review: bool = False

    def to_payload(self) -> dict:
        return {
            "is_relevant": self.is_relevant,
            "role": self.role.value if self.role else None,
            "hazard_class": self.hazard_class.value if self.hazard_class else None,
            "other_reason": self.other_reason.value if self.other_reason else None,
            "geo": self.geo,
            "severity": self.severity,
            "score": self.score,
            "reasons": list(self.reasons),
            "needs_review": self.needs_review,
        }


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# Пары (регулярка, вес). Вес — не вероятность, а сила триггера для арбитража классов.
_CLASS_TRIGGERS: dict[HazardClass, tuple[tuple[re.Pattern[str], float], ...]] = {
    HazardClass.FIRE: (
        (_rx(r"\bпожар(?:а|у|ом|е|ы|ов|ам|ами|ах)?\b"), 2.0),
        (_rx(r"\bвозгорани"), 2.0),
        (_rx(r"\bзагорел"), 2.0),
        (_rx(r"\bсгорел"), 1.5),
        (_rx(r"\bгорит\b"), 1.5),
        (_rx(r"\bогнеборц"), 1.0),
        (_rx(r"\bпожарн"), 0.5),
    ),
    HazardClass.GEOLOGICAL: (
        (_rx(r"\bземлетряс"), 3.0),
        (_rx(r"\bоползен"), 2.5),
        (_rx(r"\bкамнепад"), 2.0),
        (_rx(r"\bселев"), 2.0),
        (_rx(r"\bкарст"), 1.5),
        (_rx(r"\bпровал\w*\s+грунт"), 2.0),
        (_rx(r"\bобрушени\w*\s+(?:грунта|породы|берега|склона)"), 2.5),
    ),
    HazardClass.HYDROLOGICAL: (
        (_rx(r"\bнаводнен"), 3.0),
        (_rx(r"\bпаводок"), 2.5),
        (_rx(r"\bподтоплен"), 2.5),
        (_rx(r"\bполоводь"), 2.5),
        (_rx(r"\bзатопил"), 2.0),
        (_rx(r"\bразлив\w*\s+рек"), 2.0),
        (_rx(r"\bцунами"), 3.0),
        (_rx(r"\bабрази"), 1.5),
    ),
    HazardClass.METEOROLOGICAL: (
        (_rx(r"\bураган"), 2.5),
        (_rx(r"\bшторм"), 2.0),
        (_rx(r"\bсмерч"), 2.5),
        (_rx(r"\bливень"), 1.5),
        (_rx(r"\bснегопад"), 1.5),
        (_rx(r"\bметель"), 1.5),
        (_rx(r"\bзаморозк"), 1.5),
        (_rx(r"\bжара\b"), 1.0),
        (_rx(r"\bсильн\w*\s+ветер"), 1.5),
        (_rx(r"\bград\b"), 1.0),
        (_rx(r"\bтуман\b"), 0.5),
        (_rx(r"\bаномальн\w*\s+температур"), 1.5),
    ),
    HazardClass.TECHNOGENIC: (
        (_rx(r"\bвзрыв(?:а|у|ом|е|ы|ов|ам|ами|ах)?\b"), 2.0),
        (_rx(r"\bавари[яию]\b"), 2.0),
        (_rx(r"\bобрушени\w*\s+(?:здани|дом|конструкц|кровл|потолк|стен)"), 2.5),
        (_rx(r"\bобрушил"), 2.0),
        (_rx(r"\bотключен"), 1.5),
        (_rx(r"\bобесточ"), 1.5),
        (_rx(r"\bэнергоснабж"), 1.0),
        (_rx(r"\bтеплоснабж"), 1.0),
        (_rx(r"\bутечк"), 1.5),
        (_rx(r"\bразрушени"), 1.5),
        (_rx(r"\bбез\s+света\b"), 1.0),
    ),
    HazardClass.CHEMICAL_OIL: (
        (_rx(r"\bразлив\w*\s+нефт"), 3.0),
        (_rx(r"\bутечк\w*\s+(?:газа|нефт|хим|аммиак|хлор)"), 2.5),
        (_rx(r"\bвыброс"), 2.0),
        (_rx(r"\bхимическ"), 1.5),
        (_rx(r"\bртут"), 2.0),
        (_rx(r"\bаммиак"), 2.0),
        (_rx(r"\bхлор\b"), 2.0),
        (_rx(r"\bнефтяное пятно"), 2.5),
    ),
}

_CLASS_PRIORITY: dict[HazardClass, int] = {
    HazardClass.CHEMICAL_OIL: 6,
    HazardClass.TECHNOGENIC: 5,
    HazardClass.FIRE: 4,
    HazardClass.METEOROLOGICAL: 3,
    HazardClass.HYDROLOGICAL: 2,
    HazardClass.GEOLOGICAL: 1,
}

_MILITARY_RE = _rx(
    r"\b(?:дрон|бпла|беспилотник|обстрел|атак|ракет|пво|\bсво\b|войн|"
    r"минобороны|штурм|\bвсу\b|террорист|теракт)"
)
_CRIME_RE = _rx(
    r"\b(?:уголовн|приговор|омбудсмен|мошенник|краж|убийств|истощен|домашн|"
    r"алимент|полици|задержан|подозреваем|суд\b)"
)
_PR_RE = _rx(
    r"\b(?:конкурс|соревнован|форум|делегац|совещан|заседан|праздник|юбилей|"
    r"награжд|вручен|выставк|конференц|саммит|сотрудничеств|визит|встреч|"
    r"обсудил|посетил|возглав|информирован|простятся|проститься|похорон|панихид|"
    r"пример для подражания|квест|медвеж|животн|зоопарк|приют|ветеринар|"
    r"будут развивать|планируют|создадут|стратеги|концепц|программ)"
)
_SPORT_RE = _rx(
    r"\b(?:матч|гол\b|тренер|клуб|кхл|футбол|хоккей|ротор|спартак|цска|обыгра|"
    r"стартовый состав|чемпионат|турнир|олимпиад|соревнован)"
)
_HEALTH_RE = _rx(r"\b(?:маски|антисептик|вакцин|грипп|орви|ковид|эпидем|инфекц|минздрав)")
_ECON_RE = _rx(
    r"\b(?:товарооборот|бюджет|санкц|выборы|парламент|коалици|правительств|"
    r"саммит|делегац|сотрудничеств|форум|конференц|заседан|тариф|регулирован|"
    r"экономик|бизнес|банк)"
)

_CONSEQUENCE_RE = _rx(
    r"\b(?:пожар(?:а|у|ом|е|ы|ов|ам|ами|ах)?\b|возгорани|загорел|разлив|утечк|"
    r"выброс|обрушени|затопил|подтопил)"
)
_HAZARD_CONTEXT_RE = _rx(
    r"\b(?:чс\b|чрезвычайн|опасн\w*\s+явлен|погод|шторм|наводнен|паводок|"
    r"пожар(?:а|у|ом|е|ы|ов|ам|ами|ах)?\b|землетряс|эвакуа|спасател|дым|"
    r"водн|водоем|ликвидац|природн\w*\s+явлен|техногенн)"
)
_INCIDENT_RE = _rx(
    r"\b(?:погиб|пострада|ранен|эваку|спасен|травм|жертв|разрушен|обрушил|"
    r"затопил|подтопил|загорел|сгорел|локализован|ликвидирован|восстановлен|"
    r"отключен|обесточ|разлив|утечк|выброс|взрыв|авари[яию])"
)
_UPDATE_RE = _rx(
    r"\b(?:локализован|локализовал|ликвидирован|ликвидировал|восстановлен|"
    r"восстановил|уточнен|уточнил|потушен|потушил|завершен|завершил|"
    r"возобновлен|возобновил|снят|снял)"
)
_WARNING_RE = _rx(
    r"\b(?:прогноз|ожида|предупрежд|штормовое|экстренн|вероятност|возможно|"
    r"неблагоприятн|опасн\w*\s+явлен|на контроле)"
)
_ADVICE_RE = _rx(
    r"\b(?:памятк|рекоменду|как действовать|правила|как не стать|как поступить|"
    r"профилактик|учени[яйю]|тренировк|напомнил|напомним|инструкц|совет|"
    r"патрулир|призыва)"
)
_MENTION_RE = _rx(
    r"\b(?:в прошлом году|напомним|годовщин|история|ранее сообщал|как сообщал|"
    r"вспомнил)"
)


def _class_scores(text: str) -> dict[HazardClass, float]:
    scores: dict[HazardClass, float] = {}
    for hazard_class, triggers in _CLASS_TRIGGERS.items():
        total = sum(weight for pattern, weight in triggers if pattern.search(text))
        if total > 0:
            scores[hazard_class] = total
    return scores


def _build(
    role: ArticleRole,
    hazard_class: HazardClass | None,
    geo: str | None,
    severity: dict[str, int | float],
    score: float,
    *,
    other_reason: OtherReason | None = None,
    needs_review: bool | None = None,
) -> ArticleAnalysis:
    if needs_review is None:
        needs_review = (
            hazard_class == HazardClass.OTHER
            or (role in (ArticleRole.INCIDENT, ArticleRole.UPDATE) and geo is None)
            or (score < 0.5 and role in (ArticleRole.INCIDENT, ArticleRole.UPDATE))
        )

    reasons = [f"role:{role.value}"]
    if hazard_class is not None:
        reasons.append(f"class:{hazard_class.value}")
    if other_reason is not None:
        reasons.append(f"reason:{other_reason.value}")
    if geo is not None:
        reasons.append(f"geo:{geo}")
    if severity:
        reasons.append("severity:" + ",".join(sorted(severity)))

    return ArticleAnalysis(
        is_relevant=True,
        role=role,
        hazard_class=hazard_class,
        other_reason=other_reason,
        geo=geo,
        severity=severity,
        score=round(min(score, 1.0), 2),
        reasons=tuple(reasons),
        needs_review=needs_review,
    )


def _irrelevant(reason: str) -> ArticleAnalysis:
    return ArticleAnalysis(is_relevant=False, score=0.0, reasons=(reason,))


def analyze(title: str, body: str | None = None) -> ArticleAnalysis:
    """Словарный baseline v0: релевантность, роль, класс, гео, severity."""
    title_text = title or ""
    body_text = body or ""
    text = f"{title_text}\n{body_text}"
    lowered = text.lower()
    title_lowered = title_text.lower()

    geo_title = extract_geo(title_lowered)
    geo_full = extract_geo(lowered)
    severity = extract_severity(title_text, body_text)

    scores = _class_scores(lowered)
    best_class = (
        max(scores, key=lambda cls: (scores[cls], _CLASS_PRIORITY[cls])) if scores else None
    )
    class_score = scores[best_class] if best_class is not None else 0.0

    title_scores = _class_scores(title_lowered)
    title_best_class = (
        max(title_scores, key=lambda cls: (title_scores[cls], _CLASS_PRIORITY[cls]))
        if title_scores
        else None
    )

    military = bool(_MILITARY_RE.search(lowered))
    crime = bool(_CRIME_RE.search(lowered))
    pr = bool(_PR_RE.search(lowered))
    sport = bool(_SPORT_RE.search(lowered))
    health = bool(_HEALTH_RE.search(lowered))
    econ = bool(_ECON_RE.search(lowered))
    consequence = bool(_CONSEQUENCE_RE.search(lowered))
    consequence_title = bool(_CONSEQUENCE_RE.search(title_lowered))
    hazard_context = bool(_HAZARD_CONTEXT_RE.search(lowered))
    incident = bool(_INCIDENT_RE.search(lowered))
    incident_title = bool(_INCIDENT_RE.search(title_lowered))
    update = bool(_UPDATE_RE.search(lowered))
    warning_title = bool(_WARNING_RE.search(title_lowered))
    advice_title = bool(_ADVICE_RE.search(title_lowered))
    mention_title = bool(_MENTION_RE.search(title_lowered))
    pr_title = bool(_PR_RE.search(title_lowered))

    # Военная и криминальная повестка вне области, кроме опасных последствий в заголовке.
    if military and not consequence_title:
        return _irrelevant("military_out_of_scope")
    if geo_full == "ua" and not consequence_title:
        return _irrelevant("ua_out_of_scope")
    if pr_title and not consequence_title and not incident_title:
        return _irrelevant("pr_out_of_scope")
    if (crime or pr or sport or health or econ) and best_class is None and not consequence:
        return _irrelevant("domain_out_of_scope")

    if advice_title or mention_title:
        if title_best_class is not None or hazard_context:
            role = ArticleRole.ADVICE if advice_title else ArticleRole.MENTION
            return _build(role, title_best_class, geo_title, {}, 0.5 if advice_title else 0.4)
        return _irrelevant("no_hazard_context")

    if warning_title and (
        title_best_class is not None or hazard_context or "на контроле" in title_lowered
    ):
        return _build(ArticleRole.WARNING, title_best_class, geo_title, {}, 0.6)

    if best_class is not None:
        role = ArticleRole.UPDATE if update else ArticleRole.INCIDENT
        score = class_score / 4.0 + (0.1 if incident else 0.0)
        return _build(role, best_class, geo_full, severity, score)

    if incident:
        return _build(
            ArticleRole.INCIDENT,
            HazardClass.OTHER,
            geo_full,
            severity,
            0.3,
            other_reason=OtherReason.UNCLASSIFIED_ML,
            needs_review=True,
        )

    return _irrelevant("no_hazard")
