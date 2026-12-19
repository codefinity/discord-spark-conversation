"""Errors for requests the bot refuses because they break a business rule.

The driving adapters turn each of these into a reply: the Discord adapter into
a message for the member, the API into an HTTP status and a message.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.core.domain.topic import TopicStatus


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class InvalidTopic(DomainError):
    """The topic's text is blank or too long."""


class NotAConversationChannel(DomainError):
    """The channel is not a conversation channel (a voice channel in SUBJECTS), or the bot cannot see it."""


class CannotViewChannel(DomainError):
    """The member is not in the channel's server, or cannot see the channel (for a topic: any channel of its subject)."""


class NotAnAdmin(DomainError):
    """Only an admin may review topics: a member who can see the server's admin channel, or has Manage Server."""


class TopicNotFound(DomainError):
    """There is no topic with this ID (or, for a member, no approved topic of a subject they can see)."""


class TopicNotPending(DomainError):
    """The topic has already been approved or rejected, and a review is final."""

    def __init__(self, status: "TopicStatus") -> None:
        super().__init__(status)
        self.status = status
