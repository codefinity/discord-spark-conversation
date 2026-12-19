"""Records which topic was sparked, where, by whom and when, with the SQLAlchemy ORM (write side; TopicSparks port)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import TopicSparkRow
from bot.core.ports.driven.topic_sparks import TopicSparks


class SqlAlchemyTopicSparks(TopicSparks):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record_spark(self, *, topic_id: int, channel_id: int, user_id: int) -> None:
        async with self._sessions.begin() as session:
            # sparked_at is filled in by the database default.
            session.add(TopicSparkRow(topic_id=topic_id, channel_id=channel_id, sparked_by=user_id))

    async def last_sparked(self, channel_id: int) -> int | None:
        statement = (
            select(TopicSparkRow.topic_id)
            .where(TopicSparkRow.channel_id == channel_id)
            .order_by(TopicSparkRow.id.desc())  # the order they were sparked
            .limit(1)
        )
        async with self._sessions() as session:
            return (await session.scalars(statement)).first()
