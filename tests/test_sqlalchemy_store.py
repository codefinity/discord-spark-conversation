"""The write side (SQLAlchemy) against a real SQLite file."""

import asyncio
import sqlite3
from dataclasses import replace

import pytest
from sqlalchemy.exc import IntegrityError

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.topic_reactions import SqlAlchemyTopicReactions
from bot.adapters.driven.sqlalchemy.topic_repository import SqlAlchemyTopicRepository
from bot.adapters.driven.sqlalchemy.topic_sparks import SqlAlchemyTopicSparks
from bot.core.domain.topic import NewTopic, Reaction, Topic, TopicStatus

GUILD_ID = 1234567890123456789  # realistic 19-digit Discord IDs
OTHER_GUILD_ID = 1234567890123456780
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
MEMBER_ID = 1234567890123456792
OTHER_MEMBER_ID = 1234567890123456793
ADMIN_ID = 1234567890123456794
SUBJECT = "Psychology"


def new_topic(subject=SUBJECT, text="Cats or dogs?", guild_id=GUILD_ID):
    return NewTopic(guild_id=guild_id, subject=subject, text=text, submitted_by=MEMBER_ID)


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


class Store:
    """The write side's three repositories over one database, as main.py wires them."""

    def __init__(self, database: Database) -> None:
        self.topics = SqlAlchemyTopicRepository(database.sessions)
        self.sparks = SqlAlchemyTopicSparks(database.sessions)
        self.reactions = SqlAlchemyTopicReactions(database.sessions)

    async def approve(self, topic_id: int) -> None:
        topic = await self.topics.get(topic_id)
        assert topic is not None
        assert await self.topics.save_review(replace(topic, status=TopicStatus.APPROVED, reviewed_by=ADMIN_ID))


def scenario(path, steps):
    """Run steps(store) against the database file, and return what it returns."""

    async def run():
        database = await Database.open(path)
        try:
            return await steps(Store(database))
        finally:
            await database.close()

    return asyncio.run(run())


def test_add_saves_a_pending_topic_with_a_submission_time(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        first = await store.topics.add(new_topic())
        second = await store.topics.add(new_topic())
        return first, second, await store.topics.get(first)

    first, second, saved = scenario(path, steps)

    assert second > first
    assert saved == Topic(
        topic_id=first,
        guild_id=GUILD_ID,
        subject=SUBJECT,
        text="Cats or dogs?",
        submitted_by=MEMBER_ID,
        status=TopicStatus.PENDING,
        reviewed_by=None,
    )
    [(status, submitted_at, reviewed_at)] = rows(path, f"SELECT status, submitted_at, reviewed_at FROM topics WHERE id = {first}")
    assert (status, reviewed_at) == ("pending", None)
    assert submitted_at is not None


def test_get_returns_none_for_an_unknown_topic(tmp_path):
    async def steps(store):
        return await store.topics.get(404)

    assert scenario(tmp_path / "bot.db", steps) is None


def test_save_review_records_the_reviewer_and_time_once(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        topic_id = await store.topics.add(new_topic())
        pending = await store.topics.get(topic_id)
        first = await store.topics.save_review(replace(pending, status=TopicStatus.APPROVED, reviewed_by=ADMIN_ID))
        second = await store.topics.save_review(
            replace(pending, status=TopicStatus.REJECTED, reviewed_by=OTHER_MEMBER_ID)
        )
        return topic_id, first, second, await store.topics.get(topic_id)

    topic_id, first, second, saved = scenario(path, steps)

    assert (first, second) == (True, False)
    assert (saved.status, saved.reviewed_by) == (TopicStatus.APPROVED, ADMIN_ID)
    [(reviewed_at,)] = rows(path, f"SELECT reviewed_at FROM topics WHERE id = {topic_id}")
    assert reviewed_at is not None


def test_approved_ids_gives_only_the_subjects_approved_topics_in_the_server(tmp_path):
    async def steps(store):
        await store.topics.add(new_topic())  # pending
        first = await store.topics.add(new_topic())
        other_subject = await store.topics.add(new_topic(subject="Philosophy"))
        other_server = await store.topics.add(new_topic(guild_id=OTHER_GUILD_ID))
        second = await store.topics.add(new_topic())
        for topic_id in (first, other_subject, other_server, second):
            await store.approve(topic_id)
        return (
            [first, second],
            await store.topics.approved_ids(guild_id=GUILD_ID, subject=SUBJECT),
            await store.topics.approved_ids(guild_id=GUILD_ID, subject="Astronomy"),
        )

    expected, approved, none = scenario(tmp_path / "bot.db", steps)

    assert (approved, none) == (expected, [])


def test_last_sparked_is_the_newest_spark_in_the_channel(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        # Both channels have the same subject, so they spark the same topics.
        first = await store.topics.add(new_topic())
        second = await store.topics.add(new_topic())
        before = await store.sparks.last_sparked(CHANNEL_ID)
        await store.sparks.record_spark(topic_id=second, channel_id=CHANNEL_ID, user_id=MEMBER_ID)
        await store.sparks.record_spark(topic_id=first, channel_id=CHANNEL_ID, user_id=OTHER_MEMBER_ID)
        await store.sparks.record_spark(topic_id=second, channel_id=OTHER_CHANNEL_ID, user_id=MEMBER_ID)
        return (
            (first, second),
            before,
            await store.sparks.last_sparked(CHANNEL_ID),
            await store.sparks.last_sparked(OTHER_CHANNEL_ID),
        )

    (first, second), before, here, there = scenario(path, steps)

    assert (before, here, there) == (None, first, second)
    assert rows(path, "SELECT channel_id, sparked_by FROM topic_sparks ORDER BY id") == [
        (CHANNEL_ID, MEMBER_ID),
        (CHANNEL_ID, OTHER_MEMBER_ID),
        (OTHER_CHANNEL_ID, MEMBER_ID),
    ]


def test_the_database_refuses_a_spark_of_an_unknown_topic(tmp_path):
    async def steps(store):
        with pytest.raises(IntegrityError):
            await store.sparks.record_spark(topic_id=404, channel_id=CHANNEL_ID, user_id=MEMBER_ID)

    scenario(tmp_path / "bot.db", steps)


def test_record_reaction_keeps_one_reaction_per_member_and_topic(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        topic_id = await store.topics.add(new_topic())
        await store.reactions.record_reaction(user_id=MEMBER_ID, topic_id=topic_id, reaction=Reaction.LIKE)
        await store.reactions.record_reaction(user_id=MEMBER_ID, topic_id=topic_id, reaction=Reaction.DISLIKE)
        await store.reactions.record_reaction(user_id=OTHER_MEMBER_ID, topic_id=topic_id, reaction=Reaction.LIKE)

    scenario(path, steps)

    reactions = rows(path, "SELECT user_id, reaction, reacted_at FROM topic_reactions ORDER BY user_id")
    assert [(user_id, reaction) for user_id, reaction, _ in reactions] == [
        (MEMBER_ID, "dislike"),
        (OTHER_MEMBER_ID, "like"),
    ]
    assert all(reacted_at is not None for _, _, reacted_at in reactions)


def test_clicks_at_once_by_one_member_leave_one_reaction(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        topic_id = await store.topics.add(new_topic())
        await asyncio.gather(
            *(
                store.reactions.record_reaction(user_id=MEMBER_ID, topic_id=topic_id, reaction=reaction)
                for reaction in [Reaction.LIKE, Reaction.DISLIKE] * 3
            )
        )

    scenario(path, steps)

    assert rows(path, "SELECT COUNT(*) FROM topic_reactions") == [(1,)]


def test_the_database_refuses_a_reaction_to_an_unknown_topic(tmp_path):
    async def steps(store):
        with pytest.raises(IntegrityError):
            await store.reactions.record_reaction(user_id=MEMBER_ID, topic_id=404, reaction=Reaction.LIKE)

    scenario(tmp_path / "bot.db", steps)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE topics SET status = 'approved'",  # a review without a reviewer
        "UPDATE topics SET status = 'maybe'",
        "UPDATE topics SET text = ''",
        "UPDATE topics SET subject = ''",
    ],
)
def test_the_database_refuses_a_topic_that_breaks_its_rules(tmp_path, sql):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.topics.add(new_topic()))

    with pytest.raises(sqlite3.IntegrityError), sqlite3.connect(path) as db:
        db.execute(sql)


def test_opening_an_existing_database_keeps_its_rows(tmp_path):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.topics.add(new_topic()))
    scenario(path, lambda store: store.topics.add(new_topic()))

    assert rows(path, "SELECT COUNT(*) FROM topics") == [(2,)]
