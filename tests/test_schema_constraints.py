from __future__ import annotations

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError

INSERT_EVENT = text(
    """
    INSERT INTO events (
        kind, hazard_class, other_reason, status, severity, resonance, centroid_n
    )
    VALUES (
        CAST(:kind AS event_kind),
        CAST(:hazard_class AS hazard_class),
        CAST(:other_reason AS other_reason),
        'open',
        '{}'::jsonb,
        0,
        0
    )
    RETURNING id
    """
)


def insert_event(
    connection: Connection,
    *,
    kind: str = "incident",
    hazard_class: str | None = "fire",
    other_reason: str | None = None,
) -> int:
    return connection.execute(
        INSERT_EVENT,
        {"kind": kind, "hazard_class": hazard_class, "other_reason": other_reason},
    ).scalar_one()


def insert_article(connection: Connection, suffix: str) -> int:
    return connection.execute(
        text(
            """
            INSERT INTO articles (url, title, body, content_hash)
            VALUES (:url, :title, :body, :content_hash)
            RETURNING id
            """
        ),
        {
            "url": f"https://example.com/{suffix}",
            "title": "Тестовая статья",
            "body": "Тело статьи",
            "content_hash": f"{suffix:0>64}",
        },
    ).scalar_one()


def test_valid_incident_fire(connection: Connection) -> None:
    assert insert_event(connection) > 0


def test_valid_other_incident(connection: Connection) -> None:
    assert insert_event(connection, hazard_class="other", other_reason="unclassified_ml") > 0


def test_valid_warning_without_class(connection: Connection) -> None:
    assert insert_event(connection, kind="warning", hazard_class=None) > 0


def test_other_reason_requires_other_class(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        insert_event(connection, hazard_class="fire", other_reason="low_confidence")


def test_other_class_requires_reason(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        insert_event(connection, hazard_class="other", other_reason=None)


def test_other_reason_only_for_incident(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        insert_event(connection, kind="warning", hazard_class=None, other_reason="low_confidence")


def test_incident_with_null_class_and_reason_is_rejected(connection: Connection) -> None:
    # Именно эта комбинация проходила старые CHECK из-за трёхзначной логики.
    with pytest.raises(IntegrityError):
        insert_event(connection, kind="incident", hazard_class=None, other_reason="low_confidence")


def test_incident_requires_hazard_class(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        insert_event(connection, kind="incident", hazard_class=None, other_reason=None)


def test_centroid_count_without_sum_is_rejected(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        connection.execute(
            text(
                """
                INSERT INTO events (kind, hazard_class, status, severity, resonance, centroid_n)
                VALUES ('incident', 'fire', 'open', '{}'::jsonb, 0, 1)
                """
            )
        )


def test_centroid_sum_without_count_is_rejected(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        connection.execute(
            text(
                """
                INSERT INTO events (
                    kind, hazard_class, status, severity, resonance, centroid_sum, centroid_n
                )
                VALUES (
                    'incident', 'fire', 'open', '{}'::jsonb, 0,
                    array_fill(0.1::real, ARRAY[384])::vector, 0
                )
                """
            )
        )


def test_centroid_sum_with_count_is_valid(connection: Connection) -> None:
    event_id = connection.execute(
        text(
            """
            INSERT INTO events (
                kind, hazard_class, status, severity, resonance, centroid_sum, centroid_n
            )
            VALUES (
                'incident', 'fire', 'open', '{}'::jsonb, 0,
                array_fill(0.1::real, ARRAY[384])::vector, 1
            )
            RETURNING id
            """
        )
    ).scalar_one()

    assert event_id > 0


def test_is_primary_true_for_incident(connection: Connection) -> None:
    article_id = insert_article(connection, "10")
    event_id = insert_event(connection)

    connection.execute(
        text(
            """
            INSERT INTO article_mentions (article_id, event_id, role)
            VALUES (:article_id, :event_id, 'incident')
            """
        ),
        {"article_id": article_id, "event_id": event_id},
    )

    is_primary = connection.execute(
        text(
            """
            SELECT is_primary FROM article_mentions
            WHERE article_id = :article_id AND event_id = :event_id
            """
        ),
        {"article_id": article_id, "event_id": event_id},
    ).scalar_one()

    assert is_primary is True


def test_is_primary_false_for_mention(connection: Connection) -> None:
    article_id = insert_article(connection, "11")
    event_id = insert_event(connection)

    connection.execute(
        text(
            """
            INSERT INTO article_mentions (article_id, event_id, role)
            VALUES (:article_id, :event_id, 'mention')
            """
        ),
        {"article_id": article_id, "event_id": event_id},
    )

    is_primary = connection.execute(
        text(
            """
            SELECT is_primary FROM article_mentions
            WHERE article_id = :article_id AND event_id = :event_id
            """
        ),
        {"article_id": article_id, "event_id": event_id},
    ).scalar_one()

    assert is_primary is False


def test_is_primary_cannot_be_written(connection: Connection) -> None:
    article_id = insert_article(connection, "12")
    event_id = insert_event(connection)

    with pytest.raises(DBAPIError):
        connection.execute(
            text(
                """
                INSERT INTO article_mentions (article_id, event_id, role, is_primary)
                VALUES (:article_id, :event_id, 'incident', false)
                """
            ),
            {"article_id": article_id, "event_id": event_id},
        )


def test_mention_cascades_with_article(connection: Connection) -> None:
    article_id = insert_article(connection, "13")
    event_id = insert_event(connection)
    connection.execute(
        text(
            """
            INSERT INTO article_mentions (article_id, event_id, role)
            VALUES (:article_id, :event_id, 'mention')
            """
        ),
        {"article_id": article_id, "event_id": event_id},
    )

    connection.execute(
        text("DELETE FROM articles WHERE id = :article_id"), {"article_id": article_id}
    )

    remaining = connection.execute(
        text("SELECT count(*) FROM article_mentions WHERE article_id = :article_id"),
        {"article_id": article_id},
    ).scalar_one()
    assert remaining == 0


def test_duplicate_of_cannot_reference_self(connection: Connection) -> None:
    article_id = insert_article(connection, "14")

    with pytest.raises(IntegrityError):
        connection.execute(
            text("UPDATE articles SET duplicate_of = :article_id WHERE id = :article_id"),
            {"article_id": article_id},
        )


def test_credibility_defaults_to_zero(connection: Connection) -> None:
    event_id = insert_event(connection)

    row = connection.execute(
        text(
            """
            SELECT credibility, confirmation_count, official_confirmed
            FROM events WHERE id = :event_id
            """
        ),
        {"event_id": event_id},
    ).one()

    assert row.credibility == 0
    assert row.confirmation_count == 0
    assert row.official_confirmed is False


def test_credibility_out_of_range_is_rejected(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        connection.execute(
            text(
                """
                INSERT INTO events (
                    kind, hazard_class, status, severity, resonance, centroid_n, credibility
                )
                VALUES ('incident', 'fire', 'open', '{}'::jsonb, 0, 0, 1.5)
                """
            )
        )


def test_negative_confirmation_count_is_rejected(connection: Connection) -> None:
    with pytest.raises(IntegrityError):
        connection.execute(
            text(
                """
                INSERT INTO events (
                    kind, hazard_class, status, severity, resonance, centroid_n, confirmation_count
                )
                VALUES ('incident', 'fire', 'open', '{}'::jsonb, 0, 0, -1)
                """
            )
        )
