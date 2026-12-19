"""Replies and error handling shared by the Discord UI."""

import logging
from typing import TYPE_CHECKING, cast

import discord

from bot.core.domain.errors import (
    CannotViewChannel,
    DomainError,
    InvalidTopic,
    NotAConversationChannel,
    NotAnAdmin,
    TopicNotFound,
    TopicNotPending,
)
from bot.core.domain.topic import TOPIC_MAX_LENGTH, TopicStatus

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import SparkClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "SparkClient":
    return cast("SparkClient", interaction.client)


def reviewed_word(status: TopicStatus) -> str:
    """How Discord's cards name a review: admins Accept or Reject a topic (the API says approve)."""
    return "accepted" if status is TopicStatus.APPROVED else str(status)


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case NotAConversationChannel():
            return (
                "This isn't one of the conversation channels. Open the chat of a conversation voice "
                "channel (the speech bubble next to its name) and use `/sparkconversation` or "
                "`/addtopic` there."
            )
        case CannotViewChannel():
            return "You can't see that voice channel any more, so I can't spark or add to its topics for you."
        case TopicNotFound():
            return "I couldn't find that topic."
        case InvalidTopic():
            return f"The topic must be 1 to {TOPIC_MAX_LENGTH} characters long, and not only spaces."
        case NotAnAdmin():
            return (
                "Only admins can review topics: members who can see this server's admin channel, "
                "or who have the Manage Server permission."
            )
        case TopicNotPending(status=status):
            return f"That topic has already been {reviewed_word(status)}."
        case _:
            return "I couldn't do that."


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet.

    After a public defer (/sparkconversation's), Discord shows the first
    follow-up to everyone, as the deferred answer.
    """
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    try:
        await reply(interaction, "Something went wrong. Please try again.")
    except discord.HTTPException:
        log.warning("Could not tell the member that something went wrong", exc_info=True)
