"""Write side: port for storing topics and their review.

The commands use it. Queries read through TopicReader instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.topic import NewTopic, Topic


class TopicRepository(ABC):
    @abstractmethod
    async def add(self, topic: NewTopic) -> int:
        """Save a newly submitted topic as pending, record when it was submitted, and return its ID."""

    @abstractmethod
    async def get(self, topic_id: int) -> Topic | None:
        """Return the topic, or None if there is none with this ID."""

    @abstractmethod
    async def save_review(self, topic: Topic) -> bool:
        """Save the topic's status and reviewer, and record that it was reviewed now.

        Return False, and change nothing, if the stored topic is no longer
        pending: another admin reviewed it first.
        """

    @abstractmethod
    async def approved_ids(self, *, guild_id: int, subject: str) -> list[int]:
        """Return the IDs of the subject's approved topics in the server: the ones its channels can spark."""
