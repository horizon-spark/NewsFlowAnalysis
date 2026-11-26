from app.ingest.simhash import from_signed_64, hamming_distance, simhash, to_signed_64


def test_identical_text_has_zero_distance() -> None:
    text = "В Челябинске загорелся склад, погибших нет."

    assert hamming_distance(simhash(text), simhash(text)) == 0


def test_punctuation_does_not_change_fingerprint() -> None:
    assert simhash("Пожар в складе") == simhash("Пожар в складе.")


def test_different_texts_are_far_apart() -> None:
    left = simhash("Пожар на складе в Челябинске")
    right = simhash("Штормовое предупреждение в Волгограде")

    assert hamming_distance(left, right) > 10


def test_signed_round_trip() -> None:
    value = (1 << 64) - 1

    signed = to_signed_64(value)

    assert -(1 << 63) <= signed < (1 << 63)
    assert from_signed_64(signed) == value
