"""Stores topics with the SQLAlchemy ORM (write side; driven adapter for the TopicRepository port)."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import TopicRow
from bot.core.domain.topic import NewTopic, Topic, TopicStatus
from bot.core.ports.driven.topic_repository import TopicRepository


class SqlAlchemyTopicRepository(TopicRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, topic: NewTopic) -> int:
        row = TopicRow(
            guild_id=topic.guild_id,
            subject=topic.subject,
            text=topic.text,
            status=TopicStatus.PENDING.value,
            submitted_by=topic.submitted_by,
        )  # submitted_at is filled in by the database default.
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()  # assigns the ID
            return row.id

    async def get(self, topic_id: int) -> Topic | None:
        async with self._sessions() as session:
            row = await session.get(TopicRow, topic_id)
            return _to_topic(row) if row is not None else None

    async def save_review(self, topic: Topic) -> bool:
        # The WHERE on status makes the check and the change one step, so two
        # admins reviewing at once cannot both succeed.
        statement = (
            update(TopicRow)
            .where(TopicRow.id == topic.topic_id, TopicRow.status == TopicStatus.PENDING.value)
            .values(status=topic.status.value, reviewed_by=topic.reviewed_by, reviewed_at=func.current_timestamp())
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
            return result.rowcount == 1

    async def approved_ids(self, *, guild_id: int, subject: str) -> list[int]:
        statement = (
            select(TopicRow.id)
            .where(
                TopicRow.guild_id == guild_id,
                TopicRow.subject == subject,
                TopicRow.status == TopicStatus.APPROVED.value,
            )
            .order_by(TopicRow.id)
        )
        async with self._sessions() as session:
            return list(await session.scalars(statement))


def _to_topic(row: TopicRow) -> Topic:
    return Topic(
        topic_id=row.id,
        guild_id=row.guild_id,
        subject=row.subject,
        text=row.text,
        submitted_by=row.submitted_by,
        status=TopicStatus(row.status),
        reviewed_by=row.reviewed_by,
    )
