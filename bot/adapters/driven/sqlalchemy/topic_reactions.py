"""Records members' likes and dislikes with the SQLAlchemy ORM (write side; TopicReactions port)."""

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import TopicReactionRow
from bot.core.domain.topic import Reaction
from bot.core.ports.driven.topic_reactions import TopicReactions


class SqlAlchemyTopicReactions(TopicReactions):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record_reaction(self, *, user_id: int, topic_id: int, reaction: Reaction) -> None:
        try:
            await self._upsert(user_id, topic_id, reaction)
        except IntegrityError:
            # A second click by the same member (Like, then Dislike at once)
            # inserted the row between this one's check and insert. The row
            # exists now, so this attempt updates it. A failure that is not
            # that race, such as a topic that doesn't exist, fails again.
            await self._upsert(user_id, topic_id, reaction)

    async def _upsert(self, user_id: int, topic_id: int, reaction: Reaction) -> None:
        async with self._sessions.begin() as session:
            row = await session.get(TopicReactionRow, {"user_id": user_id, "topic_id": topic_id})
            if row is None:
                # reacted_at is filled in by the database default.
                session.add(TopicReactionRow(user_id=user_id, topic_id=topic_id, reaction=reaction.value))
            else:
                row.reaction = reaction.value
                row.reacted_at = func.current_timestamp()  # type: ignore[assignment]
