"""Features 2 to 5: a topic's card as everyone in its voice channel sees it, with its likes and dislikes."""

from bot.core.domain.errors import TopicNotFound
from bot.core.domain.subject import Subjects
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_reader import TopicReader
from bot.core.ports.driving.queries.conversation import GetTopicCardRequest, GetTopicCardUseCase, TopicCard
from bot.core.use_cases.access import can_see_subject


class GetTopicCard(GetTopicCardUseCase):
    def __init__(self, *, platform: ChatPlatform, reader: TopicReader, subjects: Subjects) -> None:
        self._platform = platform
        self._reader = reader
        self._subjects = subjects

    async def execute(self, request: GetTopicCardRequest) -> TopicCard:
        card = await self._reader.get_card(request.topic_id)  # approved topics only
        if card is None:
            raise TopicNotFound
        if not await can_see_subject(
            self._platform, self._subjects, guild_id=card.guild_id, subject=card.subject, user_id=request.user_id
        ):
            raise TopicNotFound  # A topic of a subject they can't see need not exist for them.
        return card
