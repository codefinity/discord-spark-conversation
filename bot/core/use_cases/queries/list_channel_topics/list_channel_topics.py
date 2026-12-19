"""API: an admin lists a channel's topics, for example the ones waiting for review."""

from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_reader import TopicReader
from bot.core.ports.driving.queries.curation import (
    ListChannelTopicsRequest,
    ListChannelTopicsUseCase,
    TopicSummary,
)
from bot.core.use_cases.access import require_admin, require_conversation_channel


class ListChannelTopics(ListChannelTopicsUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        reader: TopicReader,
        conversation_channel_ids: frozenset[int],
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._reader = reader
        self._conversation_channel_ids = conversation_channel_ids
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: ListChannelTopicsRequest) -> list[TopicSummary]:
        channel = await require_conversation_channel(
            self._platform, self._conversation_channel_ids, request.channel_id
        )
        # The same rule as ReviewTopic: whoever may review a channel's topics may list them.
        await require_admin(
            self._platform,
            self._admin_channel_ids,
            guild_id=channel.guild_id,
            channel_id=channel.channel_id,
            user_id=request.actor_id,
        )
        return await self._reader.list_for_channel(channel.channel_id, request.status)
