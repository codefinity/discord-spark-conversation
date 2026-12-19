"""The review card and the API: an admin approves a pending topic, so it can be sparked, or rejects it."""

from bot.core.domain.errors import TopicNotFound, TopicNotPending
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_repository import TopicRepository
from bot.core.ports.driving.commands.curation import ReviewTopicRequest, ReviewTopicUseCase
from bot.core.use_cases.access import require_admin


class ReviewTopic(ReviewTopicUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        topics: TopicRepository,
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._topics = topics
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: ReviewTopicRequest) -> None:
        topic = await self._topics.get(request.topic_id)
        if topic is None:
            raise TopicNotFound
        # The topic's own server decides, even if its channel has since gone.
        await require_admin(
            self._platform,
            self._admin_channel_ids,
            guild_id=topic.guild_id,
            channel_id=topic.channel_id,
            user_id=request.actor_id,
        )
        reviewed = topic.review(request.verdict, request.actor_id)  # TopicNotPending
        if not await self._topics.save_review(reviewed):
            # Another admin reviewed it in the meantime; their review stands.
            current = await self._topics.get(request.topic_id)
            raise TopicNotPending(current.status if current is not None else reviewed.status)
