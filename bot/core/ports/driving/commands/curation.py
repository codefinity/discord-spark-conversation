"""Command ports for /addtopic, the review card and the API: submitting topics, and approving or rejecting them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.topic import Verdict


@dataclass(frozen=True)
class SubmitTopicRequest:
    actor_id: int
    """The member submitting the topic: who used /addtopic, or whom the API's Discord token identified."""
    channel_id: int
    """A conversation channel: the topic is for its subject, in its server."""
    text: str


@dataclass(frozen=True)
class ReviewTopicRequest:
    actor_id: int
    """The admin reviewing the topic: who clicked the review card, or whom the API's token identified."""
    topic_id: int
    verdict: Verdict


class SubmitTopicUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SubmitTopicRequest) -> int:
        """Save the topic for the channel's subject as pending, and return its ID.

        Raises NotAConversationChannel, CannotViewChannel unless the member can
        see the channel, and InvalidTopic.
        """


class ReviewTopicUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReviewTopicRequest) -> None:
        """Approve the topic, so it can be sparked in its subject's channels, or reject it.

        Raises TopicNotFound, NotAnAdmin unless the member is an admin of the
        topic's server (can see its admin channel, or has Manage Server), and
        TopicNotPending if it has already been reviewed.
        """
