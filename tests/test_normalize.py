from app.ingest.normalize import content_hash, make_lead, strip_html


def test_strip_html_removes_tags_and_entities() -> None:
    assert strip_html("<p>Привет&nbsp;мир</p>") == "Привет мир"


def test_make_lead_cuts_at_sentence() -> None:
    body = "Первое предложение. " + "Второе предложение. " * 30

    lead = make_lead(body, limit=80)

    assert len(lead) <= 80
    assert lead.endswith(".")


def test_content_hash_is_stable_and_case_sensitive() -> None:
    assert content_hash("Пожар", "Текст") == content_hash("Пожар", "Текст")
    assert content_hash("Пожар", "Текст") != content_hash("пожар", "Текст")
