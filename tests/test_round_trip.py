"""Every feature end to end, through main.build_use_cases, on the real database adapters.

Commands go through the write side (SQLAlchemy) and queries through the read
side (plain SQL), on one SQLite file, as when the bot runs. Only Discord is faked.
"""

import asyncio

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.topic_reactions import SqlAlchemyTopicReactions
from bot.adapters.driven.sqlalchemy.topic_repository import SqlAlchemyTopicRepository
from bot.adapters.driven.sqlalchemy.topic_sparks import SqlAlchemyTopicSparks
from bot.adapters.driven.sqlite.topic_reader import SqliteTopicReader
from bot.core.domain.errors import TopicNotFound
from bot.core.domain.topic import Reaction, TopicStatus, Verdict
from bot.core.ports.driving.commands.conversation import ReactToTopicRequest, SparkConversationRequest
from bot.core.ports.driving.commands.curation import ReviewTopicRequest, SubmitTopicRequest
from bot.core.ports.driving.queries.conversation import GetTopicCardRequest
from bot.core.ports.driving.queries.curation import ListChannelTopicsRequest, ListMyTopicsRequest
from main import build_use_cases
from tests.fakes import (
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    CHANNEL_ID,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PSYCHOLOGY,
    SAME_SUBJECT_CHANNEL_ID,
    SUBJECTS,
    FakeChatPlatform,
)


def test_submit_approve_spark_and_react(tmp_path):
    async def run():
        path = tmp_path / "bot.db"
        database = await Database.open(path)
        reader = await SqliteTopicReader.open(path)
        try:
            bot, api = build_use_cases(
                platform=FakeChatPlatform(),
                topics=SqlAlchemyTopicRepository(database.sessions),
                sparks=SqlAlchemyTopicSparks(database.sessions),
                reactions=SqlAlchemyTopicReactions(database.sessions),
                reader=reader,
                subjects=SUBJECTS,
                admin_channel_ids=ADMIN_CHANNEL_IDS,
            )

            # The API: a member submits three Psychology topics, from both its
            # channels, and one Philosophy topic.
            async def submit(channel_id, text):
                request = SubmitTopicRequest(actor_id=OTHER_MEMBER_ID, channel_id=channel_id, text=text)
                return await api.submit_topic.execute(request)

            first = await submit(CHANNEL_ID, "First")
            second = await submit(SAME_SUBJECT_CHANNEL_ID, "Second")
            rejected = await submit(CHANNEL_ID, "Rejected")
            elsewhere = await submit(OTHER_CHANNEL_ID, "Elsewhere")
            pending = await api.list_channel_topics.execute(
                ListChannelTopicsRequest(actor_id=ADMIN_ID, channel_id=CHANNEL_ID, status=TopicStatus.PENDING)
            )
            assert [(t.topic_id, t.subject) for t in pending] == [
                (first, PSYCHOLOGY),
                (second, PSYCHOLOGY),
                (rejected, PSYCHOLOGY),
            ]

            # The admins approve three, and reject one.
            for topic_id, verdict, admin in [
                (first, Verdict.APPROVE, ADMIN_ID),
                (second, Verdict.APPROVE, MANAGER_ID),
                (rejected, Verdict.REJECT, ADMIN_ID),
                (elsewhere, Verdict.APPROVE, ADMIN_ID),
            ]:
                await api.review_topic.execute(ReviewTopicRequest(actor_id=admin, topic_id=topic_id, verdict=verdict))

            # Discord: members spark conversations in either Psychology channel:
            # only its approved topics, and never the same one twice in a row.
            spark = SparkConversationRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID)
            sparked = [await bot.spark_conversation.execute(spark) for _ in range(6)]
            assert set(sparked) == {first, second}
            assert all(a != b for a, b in zip(sparked, sparked[1:]))
            spark = SparkConversationRequest(user_id=MEMBER_ID, channel_id=SAME_SUBJECT_CHANNEL_ID)
            sparked.append(await bot.spark_conversation.execute(spark))
            assert sparked[-1] in {first, second}

            # They react from the card, and change their mind; the card counts them.
            for user_id, reaction in [(MEMBER_ID, Reaction.LIKE), (MEMBER_ID, Reaction.DISLIKE), (ADMIN_ID, Reaction.LIKE)]:
                await bot.react_to_topic.execute(ReactToTopicRequest(user_id=user_id, topic_id=first, reaction=reaction))
            card = await bot.get_topic_card.execute(GetTopicCardRequest(user_id=MEMBER_ID, topic_id=first))
            assert (card.text, card.likes, card.dislikes) == ("First", 1, 1)
            with pytest.raises(TopicNotFound):
                await bot.react_to_topic.execute(
                    ReactToTopicRequest(user_id=MEMBER_ID, topic_id=rejected, reaction=Reaction.LIKE)
                )

            # The submitter follows their topics: reviews, sparks and reactions.
            mine = await api.list_my_topics.execute(ListMyTopicsRequest(actor_id=OTHER_MEMBER_ID))
            return sparked, [(t.topic_id, t.status, t.sparks, t.likes, t.dislikes) for t in mine]
        finally:
            await reader.close()
            await database.close()

    sparked, mine = asyncio.run(run())

    first, second, rejected, elsewhere = 1, 2, 3, 4
    assert mine == [
        (first, TopicStatus.APPROVED, sparked.count(first), 1, 1),
        (second, TopicStatus.APPROVED, sparked.count(second), 0, 0),
        (rejected, TopicStatus.REJECTED, 0, 0, 0),
        (elsewhere, TopicStatus.APPROVED, 0, 0, 0),
    ]
