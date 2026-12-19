"""Features 2 to 5: a topic's card as everyone in its voice channel sees it, with its likes and dislikes."""

from bot.core.domain.errors import TopicNotFound
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_reader import TopicReader
from bot.core.ports.driving.queries.conversation import GetTopicCardRequest, GetTopicCardUseCase, TopicCard


class GetTopicCard(GetTopicCardUseCase):
    def __init__(self, *, platform: ChatPlatform, reader: TopicReader) -> None:
        self._platform = platform
        self._reader = reader

    async def execute(self, request: GetTopicCardRequest) -> TopicCard:
        card = await self._reader.get_card(request.topic_id)  # approved topics only
        if card is None:
            raise TopicNotFound
        access = await self._platform.member_access(
            guild_id=card.guild_id, channel_id=card.channel_id, user_id=request.user_id
        )
        if not access.can_view_channel:
            raise TopicNotFound  # A topic of a channel they can't see need not exist for them.
        return card
