"""/addtopic and the API: a member submits a topic for a conversation channel. It waits for an admin."""

from bot.core.domain.topic import NewTopic, clean_text
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_repository import TopicRepository
from bot.core.ports.driving.commands.curation import SubmitTopicRequest, SubmitTopicUseCase
from bot.core.use_cases.access import require_conversation_channel, require_viewer


class SubmitTopic(SubmitTopicUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        topics: TopicRepository,
        conversation_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._topics = topics
        self._conversation_channel_ids = conversation_channel_ids

    async def execute(self, request: SubmitTopicRequest) -> int:
        channel = await require_conversation_channel(
            self._platform, self._conversation_channel_ids, request.channel_id
        )
        # Only a member who can see the channel may add to it.
        await require_viewer(
            self._platform, guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=request.actor_id
        )
        return await self._topics.add(
            NewTopic(
                guild_id=channel.guild_id,
                channel_id=channel.channel_id,
                text=clean_text(request.text),
                submitted_by=request.actor_id,
            )
        )
