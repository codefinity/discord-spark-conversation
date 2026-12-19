"""Reads topics with plain SQL (read side; driven adapter for the TopicReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.topic import TopicStatus
from bot.core.ports.driven.topic_reader import TopicReader
from bot.core.ports.driving.queries.conversation import TopicCard
from bot.core.ports.driving.queries.curation import TopicSummary

_LIKES = "(SELECT COUNT(*) FROM topic_reactions AS r WHERE r.topic_id = t.id AND r.reaction = 'like')"
_DISLIKES = "(SELECT COUNT(*) FROM topic_reactions AS r WHERE r.topic_id = t.id AND r.reaction = 'dislike')"

# Only approved topics are shown on cards. Column order matches TopicCard's fields.
_CARD_SQL = f"""
SELECT t.id, t.guild_id, t.subject, t.text, t.submitted_by, {_LIKES} AS likes, {_DISLIKES} AS dislikes
FROM topics AS t
WHERE t.id = :topic_id AND t.status = 'approved'
"""

# Column order matches TopicSummary's fields; _to_summary relies on it.
_SUMMARY_SQL = f"""
SELECT
    t.id, t.guild_id, t.subject, t.text, t.status,
    t.submitted_by, t.submitted_at, t.reviewed_by, t.reviewed_at,
    (SELECT COUNT(*) FROM topic_sparks AS s WHERE s.topic_id = t.id) AS sparks,
    {_LIKES} AS likes,
    {_DISLIKES} AS dislikes
FROM topics AS t
"""

_SUBJECT_SQL = (
    _SUMMARY_SQL
    + "WHERE t.guild_id = :guild_id AND t.subject = :subject AND (:status IS NULL OR t.status = :status)\n"
    + "ORDER BY t.id"
)
_SUBMITTER_SQL = _SUMMARY_SQL + "WHERE t.submitted_by = :user_id\nORDER BY t.id"
_ONE_SQL = _SUMMARY_SQL + "WHERE t.id = :topic_id"


class SqliteTopicReader(TopicReader):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file for reading. The write side must have created its tables first."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get_card(self, topic_id: int) -> TopicCard | None:
        async with self._db.execute(_CARD_SQL, {"topic_id": topic_id}) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        topic_id, guild_id, subject, text, submitted_by, likes, dislikes = row
        return TopicCard(
            topic_id=topic_id,
            guild_id=guild_id,
            subject=subject,
            text=text,
            submitted_by=submitted_by,
            likes=likes,
            dislikes=dislikes,
        )

    async def get_summary(self, topic_id: int) -> TopicSummary | None:
        async with self._db.execute(_ONE_SQL, {"topic_id": topic_id}) as cursor:
            row = await cursor.fetchone()
        return _to_summary(row) if row is not None else None

    async def list_for_subject(
        self, *, guild_id: int, subject: str, status: TopicStatus | None = None
    ) -> list[TopicSummary]:
        parameters = {
            "guild_id": guild_id,
            "subject": subject,
            "status": status.value if status is not None else None,
        }
        async with self._db.execute(_SUBJECT_SQL, parameters) as cursor:
            rows = await cursor.fetchall()
        return [_to_summary(row) for row in rows]

    async def list_submitted_by(self, user_id: int) -> list[TopicSummary]:
        async with self._db.execute(_SUBMITTER_SQL, {"user_id": user_id}) as cursor:
            rows = await cursor.fetchall()
        return [_to_summary(row) for row in rows]


def _to_summary(row: aiosqlite.Row | tuple) -> TopicSummary:
    (
        topic_id,
        guild_id,
        subject,
        text,
        status,
        submitted_by,
        submitted_at,
        reviewed_by,
        reviewed_at,
        sparks,
        likes,
        dislikes,
    ) = row
    return TopicSummary(
        topic_id=topic_id,
        guild_id=guild_id,
        subject=subject,
        text=text,
        status=TopicStatus(status),
        submitted_by=submitted_by,
        submitted_at=_utc(submitted_at),
        reviewed_by=reviewed_by,
        reviewed_at=_utc(reviewed_at) if reviewed_at is not None else None,
        sparks=sparks,
        likes=likes,
        dislikes=dislikes,
    )


def _utc(text: str) -> datetime:
    """SQLite keeps CURRENT_TIMESTAMP as text in UTC, such as '2026-12-19 09:30:00'."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
