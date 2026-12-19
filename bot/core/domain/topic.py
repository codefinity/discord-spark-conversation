"""The conversation topic, and the rules for its text and its review."""

from dataclasses import dataclass, replace
from enum import StrEnum

from bot.core.domain.errors import InvalidTopic, TopicNotPending

# The topic is shown as a Discord embed's description, which allows 4096
# characters. A conversation starter is read out in a voice channel, so it is
# kept much shorter than that.
TOPIC_MAX_LENGTH = 1000


class TopicStatus(StrEnum):
    """Where a topic is in its review. Only approved topics are sparked."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Reaction(StrEnum):
    """What a member thought of a topic."""

    LIKE = "like"
    DISLIKE = "dislike"


class Verdict(StrEnum):
    """An admin's decision about a pending topic."""

    APPROVE = "approve"
    REJECT = "reject"


@dataclass(frozen=True)
class NewTopic:
    """A topic as submitted, before the repository gives it an ID. It starts pending."""

    guild_id: int
    """The server the topic was submitted in. Its admins review it, and it is sparked only there."""
    subject: str
    """What the topic is about, such as Psychology. It is sparked in every channel of the subject."""
    text: str
    submitted_by: int


@dataclass(frozen=True)
class Topic:
    """A conversation topic, grouped by its subject in its server."""

    topic_id: int
    guild_id: int
    subject: str
    text: str
    submitted_by: int
    status: TopicStatus
    reviewed_by: int | None

    def review(self, verdict: Verdict, reviewer_id: int) -> "Topic":
        """Return the topic approved or rejected by the reviewer, or raise TopicNotPending.

        A review is final: an approved topic may already have been sparked, and
        a rejected one is not offered again.
        """
        if self.status is not TopicStatus.PENDING:
            raise TopicNotPending(self.status)
        status = TopicStatus.APPROVED if verdict is Verdict.APPROVE else TopicStatus.REJECTED
        return replace(self, status=status, reviewed_by=reviewer_id)


def clean_text(raw: str) -> str:
    """Return the topic without surrounding blank space, or raise InvalidTopic.

    Line breaks inside the topic are kept: Discord shows them, and Markdown too,
    so a topic can be a short list such as "Would you rather: ...".
    """
    text = raw.strip()
    if not 1 <= len(text) <= TOPIC_MAX_LENGTH:
        raise InvalidTopic
    return text
