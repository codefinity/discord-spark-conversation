"""The read side (plain SQL) against tables that the write side (SQLAlchemy) created and filled.

This also checks that the read side's SQL still matches the schema in
adapters/driven/sqlalchemy/models.py.
"""

import asyncio
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.topic_reactions import SqlAlchemyTopicReactions
from bot.adapters.driven.sqlalchemy.topic_repository import SqlAlchemyTopicRepository
from bot.adapters.driven.sqlalchemy.topic_sparks import SqlAlchemyTopicSparks
from bot.adapters.driven.sqlite.topic_reader import SqliteTopicReader
from bot.core.domain.topic import NewTopic, Reaction, TopicStatus
from bot.core.ports.driving.queries.conversation import TopicCard
from bot.core.ports.driving.queries.curation import TopicSummary

GUILD_ID = 1234567890123456789
OTHER_GUILD_ID = 1234567890123456780
CHANNEL_ID = 1234567890123456790
SUBJECT = "Psychology"
SUBMITTER_ID = 1234567890123456792
MEMBER_ID = 1234567890123456793
OTHER_MEMBER_ID = 1234567890123456794
ADMIN_ID = 1234567890123456795


def run_with_reader(path, steps):
    """Fill the database through the write side, then run steps(write, reader)."""

    async def run():
        database = await Database.open(path)
        reader = await SqliteTopicReader.open(path)
        try:
            return await steps(Write(database), reader)
        finally:
            await reader.close()
            await database.close()

    return asyncio.run(run())


class Write:
    def __init__(self, database: Database) -> None:
        self.topics = SqlAlchemyTopicRepository(database.sessions)
        self.sparks = SqlAlchemyTopicSparks(database.sessions)
        self.reactions = SqlAlchemyTopicReactions(database.sessions)

    async def submit(
        self, *, subject=SUBJECT, text="Cats or dogs?\nWhy?", submitted_by=SUBMITTER_ID, guild_id=GUILD_ID
    ) -> int:
        return await self.topics.add(NewTopic(guild_id=guild_id, subject=subject, text=text, submitted_by=submitted_by))

    async def review(self, topic_id: int, status: TopicStatus) -> None:
        topic = await self.topics.get(topic_id)
        await self.topics.save_review(replace(topic, status=status, reviewed_by=ADMIN_ID))

    async def react(self, user_id: int, topic_id: int, reaction: Reaction) -> None:
        await self.reactions.record_reaction(user_id=user_id, topic_id=topic_id, reaction=reaction)


def test_get_card_shows_an_approved_topic_with_its_likes_and_dislikes(tmp_path):
    async def steps(write, reader):
        topic_id = await write.submit()
        pending = await reader.get_card(topic_id)
        await write.review(topic_id, TopicStatus.APPROVED)
        fresh = await reader.get_card(topic_id)
        await write.react(MEMBER_ID, topic_id, Reaction.LIKE)
        await write.react(OTHER_MEMBER_ID, topic_id, Reaction.DISLIKE)
        await write.react(ADMIN_ID, topic_id, Reaction.LIKE)
        reacted = await reader.get_card(topic_id)
        return topic_id, pending, fresh, reacted, await reader.get_card(404)

    topic_id, pending, fresh, reacted, unknown = run_with_reader(tmp_path / "bot.db", steps)

    assert (pending, unknown) == (None, None)
    assert fresh == TopicCard(
        topic_id=topic_id,
        guild_id=GUILD_ID,
        subject=SUBJECT,
        text="Cats or dogs?\nWhy?",
        submitted_by=SUBMITTER_ID,
        likes=0,
        dislikes=0,
    )
    assert (reacted.likes, reacted.dislikes) == (2, 1)


def test_a_rejected_topic_has_no_card(tmp_path):
    async def steps(write, reader):
        topic_id = await write.submit()
        await write.review(topic_id, TopicStatus.REJECTED)
        return await reader.get_card(topic_id)

    assert run_with_reader(tmp_path / "bot.db", steps) is None


def list_subject(reader, status=None, *, subject=SUBJECT, guild_id=GUILD_ID):
    return reader.list_for_subject(guild_id=guild_id, subject=subject, status=status)


def test_list_for_subject_counts_sparks_likes_and_dislikes(tmp_path):
    async def steps(write, reader):
        popular = await write.submit(text="Popular")
        pending = await write.submit(text="Pending")
        await write.submit(subject="Philosophy", text="Other subject")
        await write.submit(guild_id=OTHER_GUILD_ID, text="Other server")
        await write.review(popular, TopicStatus.APPROVED)
        for user_id in (MEMBER_ID, MEMBER_ID, OTHER_MEMBER_ID):
            await write.sparks.record_spark(topic_id=popular, channel_id=CHANNEL_ID, user_id=user_id)
        await write.react(MEMBER_ID, popular, Reaction.LIKE)
        await write.react(OTHER_MEMBER_ID, popular, Reaction.DISLIKE)
        return popular, pending, await list_subject(reader)

    popular, pending, topics = run_with_reader(tmp_path / "bot.db", steps)

    assert [t.topic_id for t in topics] == [popular, pending]
    assert {(t.guild_id, t.subject) for t in topics} == {(GUILD_ID, SUBJECT)}
    first, second = topics
    assert (first.status, first.sparks, first.likes, first.dislikes) == (TopicStatus.APPROVED, 3, 1, 1)
    assert (second.status, second.sparks, second.likes, second.dislikes) == (TopicStatus.PENDING, 0, 0, 0)
    assert (first.reviewed_by, second.reviewed_by, second.reviewed_at) == (ADMIN_ID, None, None)


def test_list_for_subject_filters_by_status(tmp_path):
    async def steps(write, reader):
        approved, rejected, pending = await write.submit(), await write.submit(), await write.submit()
        await write.review(approved, TopicStatus.APPROVED)
        await write.review(rejected, TopicStatus.REJECTED)
        by_status = {
            status: [t.topic_id for t in await list_subject(reader, status)] for status in TopicStatus
        }
        return (approved, rejected, pending), by_status

    (approved, rejected, pending), by_status = run_with_reader(tmp_path / "bot.db", steps)

    assert by_status == {
        TopicStatus.APPROVED: [approved],
        TopicStatus.REJECTED: [rejected],
        TopicStatus.PENDING: [pending],
    }


def test_list_submitted_by_returns_the_submitters_topics_of_every_subject(tmp_path):
    async def steps(write, reader):
        mine = await write.submit()
        await write.submit(submitted_by=MEMBER_ID)
        mine_elsewhere = await write.submit(subject="Philosophy")
        return [mine, mine_elsewhere], await reader.list_submitted_by(SUBMITTER_ID)

    expected, topics = run_with_reader(tmp_path / "bot.db", steps)

    assert [t.topic_id for t in topics] == expected
    assert {t.submitted_by for t in topics} == {SUBMITTER_ID}


def test_get_summary_returns_one_topic_with_its_review_and_reactions(tmp_path):
    async def steps(write, reader):
        await write.submit(text="Before")
        topic_id = await write.submit(text="This one")
        await write.review(topic_id, TopicStatus.APPROVED)
        await write.react(MEMBER_ID, topic_id, Reaction.DISLIKE)
        [listed] = [t for t in await list_subject(reader) if t.topic_id == topic_id]
        return listed, await reader.get_summary(topic_id), await reader.get_summary(404)

    listed, topic, missing = run_with_reader(tmp_path / "bot.db", steps)

    assert topic == listed
    assert (topic.text, topic.status, topic.reviewed_by, topic.dislikes) == ("This one", TopicStatus.APPROVED, ADMIN_ID, 1)
    assert missing is None


def test_times_are_read_as_utc(tmp_path):
    async def steps(write, reader):
        topic_id = await write.submit()
        await write.review(topic_id, TopicStatus.APPROVED)
        [topic] = await list_subject(reader)
        return topic

    before = datetime.now(UTC).replace(microsecond=0)
    topic: TopicSummary = run_with_reader(tmp_path / "bot.db", steps)
    after = datetime.now(UTC) + timedelta(seconds=1)

    assert topic.submitted_at.tzinfo is UTC
    assert before <= topic.submitted_at <= topic.reviewed_at <= after


def test_the_read_side_cannot_write(tmp_path):
    async def steps(write, reader):
        await write.submit()
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await reader._db.execute("DELETE FROM topics")
        return await list_subject(reader)

    assert len(run_with_reader(tmp_path / "bot.db", steps)) == 1
