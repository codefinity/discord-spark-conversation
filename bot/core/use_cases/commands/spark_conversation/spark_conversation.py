"""Features 1, 2, 3, 6 and 7: a member uses /sparkconversation in a voice channel and gets a random topic of that channel."""

import random
from collections.abc import Callable, Sequence

from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_repository import TopicRepository
from bot.core.ports.driven.topic_sparks import TopicSparks
from bot.core.ports.driving.commands.conversation import SparkConversationRequest, SparkConversationUseCase
from bot.core.use_cases.access import require_conversation_channel, require_viewer


class SparkConversation(SparkConversationUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        topics: TopicRepository,
        sparks: TopicSparks,
        conversation_channel_ids: frozenset[int],
        choose: Callable[[Sequence[int]], int] = random.choice,
    ) -> None:
        self._platform = platform
        self._topics = topics
        self._sparks = sparks
        self._conversation_channel_ids = conversation_channel_ids
        # Tests pass a choice they can predict.
        self._choose = choose

    async def execute(self, request: SparkConversationRequest) -> int | None:
        channel = await require_conversation_channel(
            self._platform, self._conversation_channel_ids, request.channel_id
        )
        # A New topic button names its channel; the member may have lost
        # access to the channel since the card was posted.
        await require_viewer(
            self._platform, guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=request.user_id
        )

        candidates = await self._topics.approved_ids(channel.channel_id)
        if not candidates:
            return None
        if len(candidates) > 1:
            # A random pick could give the topic everyone has just talked
            # about. Leave it out this once, so New topic always brings a new one.
            last = await self._sparks.last_sparked(channel.channel_id)
            candidates = [topic_id for topic_id in candidates if topic_id != last]
        topic_id = self._choose(candidates)
        await self._sparks.record_spark(topic_id=topic_id, user_id=request.user_id)
        return topic_id
