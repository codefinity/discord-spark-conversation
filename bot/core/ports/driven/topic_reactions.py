"""Write side: port for recording what members thought of the topics."""

from abc import ABC, abstractmethod

from bot.core.domain.topic import Reaction


class TopicReactions(ABC):
    @abstractmethod
    async def record_reaction(self, *, user_id: int, topic_id: int, reaction: Reaction) -> None:
        """Record the user's reaction to the topic, and when they gave it.

        A user has at most one reaction to each topic: a new one replaces it.
        """
