"""Command ports for features 1 to 7: a member sparks a conversation in a voice channel, and reacts to its topic."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.topic import Reaction


@dataclass(frozen=True)
class SparkConversationRequest:
    user_id: int
    channel_id: int
    """The conversation (voice) channel it was used in. Only its topics are picked."""


@dataclass(frozen=True)
class ReactToTopicRequest:
    user_id: int
    topic_id: int
    reaction: Reaction


class SparkConversationUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SparkConversationRequest) -> int | None:
        """Pick an approved topic of the channel at random, record the spark, and return the topic's ID.

        The topic sparked last in the channel is not picked again straight
        away, unless it is the channel's only one. Return None if the channel
        has no approved topic. Raises NotAConversationChannel, and
        CannotViewChannel unless the member can see the channel.
        """


class ReactToTopicUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReactToTopicRequest) -> None:
        """Record that the member liked or disliked a topic. A new reaction replaces the old one.

        Raises TopicNotFound unless the topic exists and is approved, and
        CannotViewChannel unless the member can see the topic's channel.
        """
