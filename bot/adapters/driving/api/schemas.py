"""The API's request and response bodies.

Discord IDs (snowflakes) go out as strings, as Discord's own API sends them:
they can exceed the largest integer JavaScript represents exactly. They come
in as strings or numbers.
"""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, PlainSerializer

from bot.core.domain.topic import TOPIC_MAX_LENGTH, TopicStatus
from bot.core.ports.driving.queries.conversation import ConversationChannel
from bot.core.ports.driving.queries.curation import TopicSummary

# Discord IDs and the database's integers are signed 64-bit.
MAX_ID = 2**63 - 1

Snowflake = Annotated[int, Field(gt=0, le=MAX_ID), PlainSerializer(str, return_type=str, when_used="json")]


class SubmitTopicBody(BaseModel):
    channel_id: Snowflake = Field(
        description="A conversation (voice) channel: the topic is for its subject, and can be sparked in every "
        "channel of that subject in its server."
    )
    text: str = Field(
        description=f"The topic: 1 to {TOPIC_MAX_LENGTH} characters. Discord Markdown and line breaks are kept."
    )


class SubmittedTopic(BaseModel):
    id: int
    status: TopicStatus


class ReviewedTopic(BaseModel):
    id: int
    status: TopicStatus


class Channel(BaseModel):
    id: Snowflake
    guild_id: Snowflake
    name: str
    subject: str = Field(description="What the channel's topics are about, such as Psychology.")

    @classmethod
    def of(cls, channel: ConversationChannel) -> "Channel":
        return cls(id=channel.channel_id, guild_id=channel.guild_id, name=channel.name, subject=channel.subject)


class Topic(BaseModel):
    id: int
    guild_id: Snowflake
    subject: str
    text: str
    status: TopicStatus
    submitted_by: Snowflake
    submitted_at: datetime
    reviewed_by: Snowflake | None
    reviewed_at: datetime | None
    sparks: int = Field(description="How many times it was sparked.")
    likes: int
    dislikes: int

    @classmethod
    def of(cls, topic: TopicSummary) -> "Topic":
        return cls(
            id=topic.topic_id,
            guild_id=topic.guild_id,
            subject=topic.subject,
            text=topic.text,
            status=topic.status,
            submitted_by=topic.submitted_by,
            submitted_at=topic.submitted_at,
            reviewed_by=topic.reviewed_by,
            reviewed_at=topic.reviewed_at,
            sparks=topic.sparks,
            likes=topic.likes,
            dislikes=topic.dislikes,
        )


class Problem(BaseModel):
    """The body of every refusal."""

    detail: str
    error: str | None = Field(default=None, description="The refusal's name, such as NotAnAdmin.")
