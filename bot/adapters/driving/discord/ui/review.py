"""Discord UI for reviewing topics: the review card in each server's admin channel.

Every submitted topic, from /addtopic or from the API, gets a review card in
the admin channel of its server (ADMIN_CHANNEL_IDS), a text channel that only
the server's admins can see. Its Accept and Reject buttons review the topic;
the card then shows who reviewed it, and loses its buttons. The core decides
which channel that is and who may review (use_cases/access.py): the members
who can see the admin channel, and those with Manage Server.

main.py wraps SubmitTopic in PostReviewCards, for /addtopic and the API alike.
The card is Discord's business, so the core's SubmitTopic doesn't post it. A
topic reviewed through the API keeps its buttons until someone clicks one: the
click then redraws the card with the review that was made.
"""

import logging
import re
from typing import TYPE_CHECKING, Any, Self

import discord

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError, TopicNotPending
from bot.core.domain.topic import TopicStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewTopicRequest, SubmitTopicRequest, SubmitTopicUseCase
from bot.core.ports.driving.queries.curation import GetReviewCardRequest, ReviewCard

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import SparkClient

log = logging.getLogger(__name__)

ACCEPT_EMOJI = "\N{WHITE HEAVY CHECK MARK}"
REJECT_EMOJI = "\N{CROSS MARK}"

# To post the review cards. A click on their buttons edits them, which needs none.
ADMIN_CHANNEL_PERMISSIONS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
}


def missing_permissions(channel: discord.TextChannel, needed: dict[str, str] = ADMIN_CHANNEL_PERMISSIONS) -> list[str]:
    """The permissions the bot lacks in the channel to post there."""
    granted = channel.permissions_for(channel.guild.me)
    return [name for flag, name in needed.items() if not getattr(granted, flag)]


# --- The card ------------------------------------------------------------------


def review_message(card: ReviewCard) -> str:
    """The line above the card, which also shows in notifications."""
    channel = f"<#{card.topic.channel_id}>"
    match card.topic.status:
        case TopicStatus.APPROVED:
            return f"A topic for {channel} was accepted."
        case TopicStatus.REJECTED:
            return f"A topic for {channel} was rejected."
        case _:
            return f"A topic for {channel} is waiting for review."


def review_embed(card: ReviewCard) -> discord.Embed:
    """The topic, who suggested it and, once reviewed, who accepted or rejected it."""
    topic = card.topic
    match topic.status:
        case TopicStatus.APPROVED:
            colour, reviewed, footer = (
                discord.Colour.green(),
                "Accepted by",
                "Accepted: /sparkconversation can now pick it.",
            )
        case TopicStatus.REJECTED:
            colour, reviewed, footer = (discord.Colour.red(), "Rejected by", "Rejected: it will never be sparked.")
        case _:
            colour, reviewed, footer = (
                discord.Colour.gold(),
                None,
                "Accept to add it to the channel's topics, or reject it. A review is final.",
            )
    embed = discord.Embed(title="Suggested topic", description=topic.text, colour=colour, timestamp=topic.submitted_at)
    embed.add_field(name="Channel", value=f"<#{topic.channel_id}>")
    embed.add_field(name="Suggested by", value=f"<@{topic.submitted_by}>")
    if reviewed is not None and topic.reviewed_by is not None:
        embed.add_field(name=reviewed, value=f"<@{topic.reviewed_by}>")
    embed.set_footer(text=f"Topic {topic.topic_id} · {footer}")
    return embed


def review_view(card: ReviewCard) -> discord.ui.View | None:
    """Accept and Reject while the topic waits for review; no buttons once it has been reviewed."""
    if card.topic.status is not TopicStatus.PENDING:
        return None
    view = discord.ui.View(timeout=None)
    view.add_item(ReviewButton(card.topic.topic_id, Verdict.APPROVE))
    view.add_item(ReviewButton(card.topic.topic_id, Verdict.REJECT))
    return view


class ReviewButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"spark:review:(?P<topic_id>[0-9]+):(?P<verdict>approve|reject)",
):
    """Accepts (approves) or rejects a topic, then redraws its review card."""

    def __init__(self, topic_id: int, verdict: Verdict) -> None:
        accept = verdict is Verdict.APPROVE
        super().__init__(
            discord.ui.Button(
                label="Accept" if accept else "Reject",
                emoji=ACCEPT_EMOJI if accept else REJECT_EMOJI,
                style=discord.ButtonStyle.success if accept else discord.ButtonStyle.danger,
                custom_id=f"spark:review:{topic_id}:{verdict.value}",
            )
        )
        self.topic_id = topic_id
        self.verdict = verdict

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["topic_id"]), Verdict(match["verdict"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the admin here.
        try:
            await review(interaction, self.topic_id, self.verdict)
        except Exception as error:
            await report_failure(interaction, error)


async def review(interaction: discord.Interaction, topic_id: int, verdict: Verdict) -> None:
    """Record the admin's review, then redraw the card they clicked to show it."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    use_cases = client_of(interaction).use_cases
    already_reviewed: TopicNotPending | None = None
    try:
        await use_cases.review_topic.execute(
            ReviewTopicRequest(actor_id=interaction.user.id, topic_id=topic_id, verdict=verdict)
        )
    except TopicNotPending as error:
        # Another admin, or the API, reviewed it first: the card shows their review.
        already_reviewed = error
    except DomainError as error:
        await refuse(interaction, error)
        return
    try:
        card = await use_cases.get_review_card.execute(
            GetReviewCardRequest(actor_id=interaction.user.id, topic_id=topic_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.edit_original_response(
        content=review_message(card), embed=review_embed(card), view=review_view(card)
    )
    if already_reviewed is not None:
        await refuse(interaction, already_reviewed)


# --- Posting the card ----------------------------------------------------------


async def post_review_card(client: "SparkClient", *, topic_id: int, submitter_id: int) -> None:
    """Post the topic's review card in the admin channel of its server.

    A failure is logged, not raised: the topic is saved either way, and still
    waits for review (through the API, without a card).
    """
    try:
        card = await client.use_cases.get_review_card.execute(
            GetReviewCardRequest(actor_id=submitter_id, topic_id=topic_id)
        )
    except Exception:
        log.exception("Could not read topic %s to post its review card", topic_id)
        return
    if card.admin_channel_id is None:
        log.warning(
            "Topic %s has no review card: its server has no admin channel (see ADMIN_CHANNEL_IDS). "
            "It waits for review through the API.",
            topic_id,
        )
        return
    channel = client.get_channel(card.admin_channel_id)
    if not isinstance(channel, discord.TextChannel):
        log.error("Admin channel %s is not a text channel the bot can see", card.admin_channel_id)
        return
    # Discord tells the bot about a private channel it isn't allowed into,
    # but refuses to let it post there (403 Missing Access).
    missing = missing_permissions(channel)
    if missing:
        log.warning(
            "Topic %s has no review card: %s. It waits for review through the API.",
            topic_id,
            lacks_access(channel, missing),
        )
        return
    try:
        await channel.send(
            review_message(card),
            embed=review_embed(card),
            view=review_view(card),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.Forbidden:
        log.warning(
            "Topic %s has no review card: Discord refused to let the bot post in admin channel %s. "
            "Check the bot's permissions there. It waits for review through the API.",
            topic_id,
            channel.id,
        )
    except discord.HTTPException:
        log.warning(
            "Could not post the review card of topic %s in admin channel %s; it waits for review through the API",
            topic_id,
            channel.id,
            exc_info=True,
        )


def lacks_access(channel: discord.TextChannel, missing: list[str]) -> str:
    """What to do when the bot lacks permissions in an admin channel.

    A private channel the bot isn't allowed into reaches it with the name
    ___hidden___, so the message gives the channel's ID too.
    """
    return (
        f"the bot lacks {', '.join(missing)} in admin channel {channel.id} ({channel.name!r}) in "
        f"{channel.guild.name!r}. Add the bot's role to that channel, with these permissions "
        "(Edit Channel > Permissions)"
    )


class PostReviewCards(SubmitTopicUseCase):
    """Submits the topic, then posts its review card in the admin channel of its server."""

    def __init__(self, submit: SubmitTopicUseCase, client: "SparkClient") -> None:
        self._submit = submit
        self._client = client

    async def execute(self, request: SubmitTopicRequest) -> int:
        topic_id = await self._submit.execute(request)
        await post_review_card(self._client, topic_id=topic_id, submitter_id=request.actor_id)
        return topic_id


# --- Checking the setup --------------------------------------------------------


def check_admin_channels(client: "SparkClient") -> None:
    """Log what keeps the admin channels from working. on_ready runs it.

    It follows the core's rule (use_cases/access.admin_channel): each server
    uses the first of its text channels, by ID, that the bot can see and
    @everyone can't.
    """
    used: dict[int, discord.TextChannel] = {}  # server ID -> its admin channel
    for channel_id in sorted(client.admin_channel_ids):
        channel = client.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            log.error(
                "Admin channel %s in ADMIN_CHANNEL_IDS is not a text channel the bot can see. "
                "Let the bot's role see the channel.",
                channel_id,
            )
            continue
        guild = channel.guild
        if channel.permissions_for(guild.default_role).view_channel:
            log.error(
                "Admin channel %r in %r is visible to @everyone, so the bot ignores it: every member who "
                "can see it could accept topics. Hide it from @everyone.",
                channel.name,
                guild.name,
            )
            continue
        if guild.id in used:
            log.warning(
                "%r has more than one admin channel: the bot uses %r, and ignores %r",
                guild.name,
                used[guild.id].name,
                channel.name,
            )
            continue
        used[guild.id] = channel
        missing = missing_permissions(channel)
        if missing:
            log.warning("The bot can't post review cards: %s.", lacks_access(channel, missing))
        else:
            log.info("Admins review topics in %r in %r", channel.name, guild.name)

    conversation_guilds = {  # server ID -> server
        channel.guild.id: channel.guild
        for channel in map(client.get_channel, client.conversation_channel_ids)
        if isinstance(channel, discord.VoiceChannel)
    }
    for guild_id, guild in sorted(conversation_guilds.items()):
        if guild_id not in used:
            log.warning(
                "%r has no admin channel, so topics suggested for its conversation channels get no "
                "review card and wait for review through the API (see ADMIN_CHANNEL_IDS)",
                guild.name,
            )
