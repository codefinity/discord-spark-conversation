"""The database schema, as SQLAlchemy ORM models (write side).

The write side owns the schema: Database.open creates any missing table from
these models each time the bot starts. The read side (adapters/driven/sqlite/)
reads the same tables with plain SQL, so a change here must be made there too;
tests/test_sqlite_topic_reader.py runs that SQL against these tables.

Discord IDs (snowflakes) are BIGINT: they fit in a signed 64-bit integer,
which is what both SQLite and Postgres use for BIGINT. Times are UTC, set by
the database with CURRENT_TIMESTAMP so they all have the same format.
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.core.domain.subject import SUBJECT_MAX_LENGTH
from bot.core.domain.topic import TOPIC_MAX_LENGTH, Reaction, TopicStatus


def _one_of(column: str, values: type[TopicStatus] | type[Reaction]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


class Base(DeclarativeBase):
    pass


class TopicRow(Base):
    """One row for each topic submitted, whatever its review."""

    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)  # the server it was submitted in, whose admins review it
    # Its subject's name, as in SUBJECTS: the topic is sparked in every channel of the subject.
    subject: Mapped[str] = mapped_column(String(SUBJECT_MAX_LENGTH))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))  # a TopicStatus value
    submitted_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID
    submitted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)  # Discord user ID of the admin
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(_one_of("status", TopicStatus), name="ck_topics_status"),
        CheckConstraint(f"length(subject) BETWEEN 1 AND {SUBJECT_MAX_LENGTH}", name="ck_topics_subject"),
        CheckConstraint(f"length(text) BETWEEN 1 AND {TOPIC_MAX_LENGTH}", name="ck_topics_text"),
        # A topic has a reviewer and a review time exactly when it is no longer pending.
        CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)"
            " OR (status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_topics_review",
        ),
        # Picking a subject's approved topics in a server, and listing them by status.
        Index("ix_topics_guild_id_subject_status", "guild_id", "subject", "status"),
        # Listing a submitter's topics.
        Index("ix_topics_submitted_by", "submitted_by"),
    )


class TopicSparkRow(Base):
    """One row each time a topic is sparked: which topic, in which channel, by whom, and when."""

    __tablename__ = "topic_sparks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"))
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the voice channel it was sparked in
    sparked_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID
    sparked_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        # Counting a topic's sparks.
        Index("ix_topic_sparks_topic_id", "topic_id"),
        # The newest spark of a channel: its highest ID.
        Index("ix_topic_sparks_channel_id_id", "channel_id", "id"),
    )


class TopicReactionRow(Base):
    """A member's like or dislike of a topic. A new reaction replaces the old one."""

    __tablename__ = "topic_reactions"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), primary_key=True)
    reaction: Mapped[str] = mapped_column(String(16))  # a Reaction value
    reacted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        CheckConstraint(_one_of("reaction", Reaction), name="ck_topic_reactions_reaction"),
        # Counting a topic's likes and dislikes.
        Index("ix_topic_reactions_topic_id", "topic_id"),
    )
