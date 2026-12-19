"""Read side: port for the read models the queries return.

The implementation reads the tables the write side keeps, with plain SQL, and
returns read models straight from the rows: no domain entities, and nothing is
ever changed (see docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.topic import TopicStatus
from bot.core.ports.driving.queries.conversation import TopicCard
from bot.core.ports.driving.queries.curation import TopicSummary


class TopicReader(ABC):
    @abstractmethod
    async def get_card(self, topic_id: int) -> TopicCard | None:
        """Return the topic as members see it, with its likes and dislikes.

        Return None if there is no such topic, or it is not approved.
        """

    @abstractmethod
    async def get_summary(self, topic_id: int) -> TopicSummary | None:
        """Return the topic with its review, sparks and reactions, or None if there is no such topic."""

    @abstractmethod
    async def list_for_subject(
        self, *, guild_id: int, subject: str, status: TopicStatus | None = None
    ) -> list[TopicSummary]:
        """Return the subject's topics in the server, with that status if one is given, oldest first."""

    @abstractmethod
    async def list_submitted_by(self, user_id: int) -> list[TopicSummary]:
        """Return the topics the user submitted, of every subject, oldest first."""
