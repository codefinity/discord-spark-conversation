"""Query ports for features 1 to 7: what the topic card shows, and the channels where members spark conversations."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class GetTopicCardRequest:
    user_id: int
    topic_id: int


@dataclass(frozen=True)
class ListConversationChannelsRequest:
    user_id: int
    guild_id: int | None = None
    """Only the channels of this server, or of every server if None."""


@dataclass(frozen=True)
class TopicCard:
    """A topic as everyone in its voice channel sees it on its card."""

    topic_id: int
    guild_id: int
    channel_id: int
    text: str
    submitted_by: int
    """The Discord user ID of the member who suggested it."""
    likes: int
    dislikes: int


@dataclass(frozen=True)
class ConversationChannel:
    """A voice channel where a member can spark conversations and suggest topics."""

    channel_id: int
    guild_id: int
    name: str


class GetTopicCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetTopicCardRequest) -> TopicCard:
        """Return the topic's card.

        Raises TopicNotFound unless the topic exists, is approved, and the
        member can see its channel.
        """


class ListConversationChannelsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListConversationChannelsRequest) -> list[ConversationChannel]:
        """Return the conversation channels the member can see, sorted by name."""
