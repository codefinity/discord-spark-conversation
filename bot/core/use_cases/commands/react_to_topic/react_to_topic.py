"""Features 4 and 5: a member likes or dislikes the topic on a card."""

from bot.core.domain.errors import CannotViewChannel, TopicNotFound
from bot.core.domain.subject import Subjects
from bot.core.domain.topic import TopicStatus
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.topic_reactions import TopicReactions
from bot.core.ports.driven.topic_repository import TopicRepository
from bot.core.ports.driving.commands.conversation import ReactToTopicRequest, ReactToTopicUseCase
from bot.core.use_cases.access import can_see_subject


class ReactToTopic(ReactToTopicUseCase):
    def __init__(
        self, *, platform: ChatPlatform, topics: TopicRepository, reactions: TopicReactions, subjects: Subjects
    ) -> None:
        self._platform = platform
        self._topics = topics
        self._reactions = reactions
        self._subjects = subjects

    async def execute(self, request: ReactToTopicRequest) -> None:
        topic = await self._topics.get(request.topic_id)
        # Members only ever see approved topics, on the cards in their channel.
        if topic is None or topic.status is not TopicStatus.APPROVED:
            raise TopicNotFound
        # The card is public in a voice channel's chat; whoever reacts must
        # still be able to see a channel where the topic's cards go.
        if not await can_see_subject(
            self._platform, self._subjects, guild_id=topic.guild_id, subject=topic.subject, user_id=request.user_id
        ):
            raise CannotViewChannel
        await self._reactions.record_reaction(
            user_id=request.user_id, topic_id=request.topic_id, reaction=request.reaction
        )
