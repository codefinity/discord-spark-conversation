"""Discord UI for features 1 to 7: /sparkconversation, the topic card, and its Like and Dislike buttons.

/sparkconversation is used in the built-in chat of a voice channel (Discord's
"text in voice"), so the channel it is used in is the voice channel itself.
The bot picks one of the topics of that channel's subject at random, and posts
its card there, for everyone in the call to see: the point is to talk about it
together. The card shows the topic, its subject, who suggested it, and three
buttons: Like and Dislike, each an icon with how many members chose it, and
New topic for another card.

Every button is a DynamicItem whose custom ID carries what it acts on: the
topic and the reaction for Like and Dislike, the channel for New topic. A
subject's topics are sparked in all its channels, so the card's New topic
button names the channel the card is in, not one the topic belongs to.
setup_hook registers them, so the buttons keep working after a restart. Do not
call stop() on these views after sending them: discord.py's view store keeps
no view made only of DynamicItems, and removing one can unregister its
DynamicItems for every message.
"""

import re
from typing import Any, Self, cast

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError, NotAConversationChannel
from bot.core.domain.topic import Reaction
from bot.core.ports.driving.commands.conversation import ReactToTopicRequest, SparkConversationRequest
from bot.core.ports.driving.queries.conversation import GetTopicCardRequest, TopicCard

TOPIC_EMOJI = "\N{SPEECH BALLOON}"
LIKE_EMOJI = "\N{THUMBS UP SIGN}"
DISLIKE_EMOJI = "\N{THUMBS DOWN SIGN}"
NEW_TOPIC_EMOJI = "\N{TWISTED RIGHTWARDS ARROWS}"


# --- /sparkconversation and New topic ----------------------------------------


@app_commands.command(
    name="sparkconversation",
    description="Show everyone in this voice channel a random topic to talk about.",
)
@app_commands.guild_only()
async def spark_command(interaction: discord.Interaction) -> None:
    channel_id = channel_of(interaction)
    # Checked before the answer, which is public, so that only the member sees
    # this refusal. SparkConversation checks again, with the member's access.
    if client_of(interaction).subjects.subject_of(channel_id) is None:
        await refuse(interaction, NotAConversationChannel())
        return
    await spark(interaction, channel_id)


def channel_of(interaction: discord.Interaction) -> int:
    """The channel a command was used in: for a voice channel's chat, the voice channel."""
    return cast(int, interaction.channel_id)


def new_topic_custom_id(channel_id: int) -> str:
    """The custom ID of a New topic button for the channel, which SparkButton's template matches."""
    return f"spark:new:{channel_id}"


class SparkButton(discord.ui.DynamicItem[discord.ui.Button], template=r"spark:new:(?P<channel_id>[0-9]+)"):
    """New topic: sparks another topic of the same channel, on a new card."""

    def __init__(self, channel_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="New topic",
                emoji=NEW_TOPIC_EMOJI,
                style=discord.ButtonStyle.primary,
                custom_id=new_topic_custom_id(channel_id),
            )
        )
        self.channel_id = channel_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            await spark(interaction, self.channel_id)
        except Exception as error:
            await report_failure(interaction, error)


async def spark(interaction: discord.Interaction, channel_id: int) -> None:
    """Pick a random topic of the channel's subject, and post its card in the channel's chat for everyone."""
    # Recording the spark and reading the card are two database steps, and the
    # bot may ask Discord about the member: that can take more than the 3
    # seconds Discord allows for an answer. The answer is public.
    await interaction.response.defer(thinking=True)
    use_cases = client_of(interaction).use_cases
    try:
        topic_id = await use_cases.spark_conversation.execute(
            SparkConversationRequest(user_id=interaction.user.id, channel_id=channel_id)
        )
        card = (
            None
            if topic_id is None
            else await use_cases.get_topic_card.execute(
                GetTopicCardRequest(user_id=interaction.user.id, topic_id=topic_id)
            )
        )
    except DomainError as error:
        await refuse(interaction, error)
        return

    if card is None:
        subject = client_of(interaction).subjects.subject_of(channel_id)
        assert subject is not None  # SparkConversation found the channel's subject.
        await interaction.followup.send(no_topics_message(subject))
        return
    await interaction.followup.send(embed=topic_embed(card), view=topic_view(card, channel_id))


def no_topics_message(subject: str) -> str:
    """For a subject with no approved topic yet."""
    return (
        f"There are no conversation topics about **{subject}** yet. Suggest one with `/addtopic`: "
        "once an admin accepts it, `/sparkconversation` can pick it."
    )


# --- The topic card, with Like and Dislike ------------------------------------


def topic_embed(card: TopicCard) -> discord.Embed:
    """The topic, its subject, and who suggested it.

    The suggester is a mention of their user ID, which Discord shows as their
    name. A mention in an embed never notifies anyone.
    """
    embed = discord.Embed(
        title=f"{TOPIC_EMOJI} Let's talk about…", description=card.text, colour=discord.Colour.blurple()
    )
    embed.add_field(name="Subject", value=card.subject)
    embed.add_field(name="Suggested by", value=f"<@{card.submitted_by}>")
    embed.set_footer(text="Like or dislike this topic, or click New topic for another one.")
    return embed


def topic_view(card: TopicCard, channel_id: int) -> discord.ui.View:
    """Like and Dislike, each with how many members chose it, and New topic for the channel the card is in."""
    view = discord.ui.View(timeout=None)
    view.add_item(ReactionButton(card.topic_id, Reaction.LIKE, count=card.likes))
    view.add_item(ReactionButton(card.topic_id, Reaction.DISLIKE, count=card.dislikes))
    view.add_item(SparkButton(channel_id))
    return view


class ReactionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"spark:react:(?P<topic_id>[0-9]+):(?P<reaction>like|dislike)",
):
    """Records the member's Like or Dislike of a topic, and redraws its card with the new counts."""

    def __init__(self, topic_id: int, reaction: Reaction, *, count: int = 0) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(count),
                emoji=LIKE_EMOJI if reaction is Reaction.LIKE else DISLIKE_EMOJI,
                style=discord.ButtonStyle.secondary,
                custom_id=f"spark:react:{topic_id}:{reaction.value}",
            )
        )
        self.topic_id = topic_id
        self.reaction = reaction

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["topic_id"]), Reaction(match["reaction"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            await react(interaction, self.topic_id, self.reaction)
        except Exception as error:
            await report_failure(interaction, error)


async def react(interaction: discord.Interaction, topic_id: int, reaction: Reaction) -> None:
    """Record the member's reaction, redraw the card with the new counts, and tell the member what they chose."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    use_cases = client_of(interaction).use_cases
    try:
        await use_cases.react_to_topic.execute(
            ReactToTopicRequest(user_id=interaction.user.id, topic_id=topic_id, reaction=reaction)
        )
        card = await use_cases.get_topic_card.execute(
            GetTopicCardRequest(user_id=interaction.user.id, topic_id=topic_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    # The card is in the channel the click came from.
    await interaction.edit_original_response(embed=topic_embed(card), view=topic_view(card, channel_of(interaction)))
    # The card is the same for everyone, so it can't show whose reaction is
    # whose; this note, which only the member sees, does.
    await interaction.followup.send(reacted_message(reaction), ephemeral=True)


def reacted_message(reaction: Reaction) -> str:
    if reaction is Reaction.LIKE:
        return f"You liked this topic {LIKE_EMOJI}. Click {DISLIKE_EMOJI} to change your mind."
    return f"You disliked this topic {DISLIKE_EMOJI}. Click {LIKE_EMOJI} to change your mind."
