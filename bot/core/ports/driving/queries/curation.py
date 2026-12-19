"""Query ports for the review card and the API: what submitters and admins can see of the topics."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.topic import TopicStatus


@dataclass(frozen=True)
class ListChannelTopicsRequest:
    actor_id: int
    channel_id: int
    """A conversation channel: its subject's topics in its server are listed."""
    status: TopicStatus | None = None
    """Only the topics with this status, or all of them if None."""


@dataclass(frozen=True)
class ListMyTopicsRequest:
    actor_id: int


@dataclass(frozen=True)
class GetReviewCardRequest:
    actor_id: int
    topic_id: int


@dataclass(frozen=True)
class TopicSummary:
    """A topic with its review, and how members took it."""

    topic_id: int
    guild_id: int
    subject: str
    text: str
    status: TopicStatus
    submitted_by: int
    submitted_at: datetime  # UTC
    reviewed_by: int | None
    reviewed_at: datetime | None  # UTC
    sparks: int
    """How many times it was sparked."""
    likes: int
    dislikes: int


@dataclass(frozen=True)
class ReviewCard:
    """A topic as admins see it on its review card, in their server's admin channel."""

    topic: TopicSummary
    admin_channel_id: int | None
    """Where the card goes: the admin channel of the topic's server, or None if it has none."""


class ListChannelTopicsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListChannelTopicsRequest) -> list[TopicSummary]:
        """Return the topics of the channel's subject in its server, oldest first, for an admin.

        Raises NotAConversationChannel, and NotAnAdmin unless the member is an
        admin of the channel's server (can see its admin channel, or has
        Manage Server).
        """


class ListMyTopicsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListMyTopicsRequest) -> list[TopicSummary]:
        """Return the topics the member submitted, oldest first, so they can follow their review."""


class GetReviewCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        """Return the topic's review card, for the member who submitted it or an admin of its server.

        Raises TopicNotFound if there is no such topic, or the member is neither.
        """
