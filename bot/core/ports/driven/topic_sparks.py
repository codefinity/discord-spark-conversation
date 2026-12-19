"""Write side: port for recording which topic was sparked, by whom and when."""

from abc import ABC, abstractmethod


class TopicSparks(ABC):
    @abstractmethod
    async def record_spark(self, *, topic_id: int, channel_id: int, user_id: int) -> None:
        """Record that the user sparked a conversation with the topic in the channel now."""

    @abstractmethod
    async def last_sparked(self, channel_id: int) -> int | None:
        """Return the ID of the topic sparked most recently in the channel, or None if none was."""
