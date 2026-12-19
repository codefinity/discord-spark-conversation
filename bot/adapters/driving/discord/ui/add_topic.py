"""Discord UI for /addtopic: a private card where a member writes a topic, and submits it for review.

/addtopic, in a conversation channel's chat, answers with a card that only the
member sees (an ephemeral message), with three buttons:

- Add Topic opens a pop-up form (a modal) with the topic, filled with what the
  card shows. Sending the form puts the topic on the card, as members will see
  it. (Discord can't show a text box inside a message, so the typing happens
  in the pop-up.)
- Submit Topic, once the topic is written, saves it as pending. Its review card
  appears in the admin channel of the server (review.py), and the card says it
  was sent.
- Dismiss throws the draft away.

The draft is kept in the card itself, as its embed's description, so nothing
is stored before Submit Topic, and the card's buttons, which are DynamicItems,
keep working after a restart. The form is not a DynamicItem: discord.py keeps
it in memory, under a random custom ID, for MODAL_TIMEOUT. A form left open
longer than that, or across a restart, can't be sent; the card keeps the
draft, and Add Topic opens a new form.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.adapters.driving.discord.ui.spark import channel_of
from bot.core.domain.errors import DomainError, NotAConversationChannel
from bot.core.domain.topic import TOPIC_MAX_LENGTH
from bot.core.ports.driving.commands.curation import SubmitTopicRequest

MODAL_TIMEOUT = 60 * 60  # seconds: how long a member has to fill in the form
FORGET_AFTER = 10_000  # how many submitted cards SentDrafts remembers

ADD_EMOJI = "\N{MEMO}"
SUBMIT_EMOJI = "\N{INCOMING ENVELOPE}"
DISMISSED = "You dismissed this topic. Use `/addtopic` to write another."


class Action(StrEnum):
    """What a button on the card does."""

    ADD = "add"
    SUBMIT = "submit"
    DISMISS = "dismiss"


@dataclass(frozen=True)
class Draft:
    """What the member has written so far. An empty string while the topic is still to write."""

    text: str = ""

    @classmethod
    def written(cls, text: str) -> Self:
        """The draft as the member wrote it, cleaned as SubmitTopic will clean it."""
        return cls(text=text.strip())

    @classmethod
    def of(cls, message: discord.Message | None) -> Self:
        """The draft a card shows: its embed's description."""
        if message is None or not message.embeds:
            return cls()
        return cls(text=message.embeds[0].description or "")

    @property
    def complete(self) -> bool:
        return bool(self.text)


# --- /addtopic -------------------------------------------------------------------


@app_commands.command(
    name="addtopic",
    description="Suggest a conversation topic for this voice channel. An admin reviews it first.",
)
@app_commands.guild_only()
async def add_topic_command(interaction: discord.Interaction) -> None:
    channel_id = channel_of(interaction)
    # Check the channel before the member writes their topic, not after.
    # SubmitTopic checks again, with the member's access.
    if channel_id not in client_of(interaction).conversation_channel_ids:
        await refuse(interaction, NotAConversationChannel())
        return
    draft = Draft()
    await interaction.response.send_message(
        card_message(channel_id), embed=card_embed(draft), view=card_view(channel_id, draft), ephemeral=True
    )


# --- The card --------------------------------------------------------------------


def card_message(channel_id: int) -> str:
    return (
        f"Suggest a conversation topic for <#{channel_id}>. Click **Add Topic** to write it, then "
        "**Submit Topic** to send it to the admins for review. Only you can see this card."
    )


def card_embed(draft: Draft) -> discord.Embed:
    """The topic as members will see it, or what is still to write."""
    embed = discord.Embed(title="Your topic", description=draft.text or None, colour=discord.Colour.blurple())
    if not draft.complete:
        embed.add_field(name="Still to write", value="The topic: click **Add Topic**.", inline=False)
    embed.set_footer(text="An admin reviews it before /sparkconversation can pick it.")
    return embed


def card_view(channel_id: int, draft: Draft) -> discord.ui.View:
    """Add Topic, Submit Topic (once the topic is written) and Dismiss."""
    view = discord.ui.View(timeout=None)
    view.add_item(CardButton(channel_id, Action.ADD))
    view.add_item(CardButton(channel_id, Action.SUBMIT, disabled=not draft.complete))
    view.add_item(CardButton(channel_id, Action.DISMISS))
    return view


def sent_message(channel_id: int) -> str:
    return (
        "Thanks! Your topic was sent to the admins for review. Once they accept it, "
        f"`/sparkconversation` can pick it in <#{channel_id}>."
    )


def sent_embed(draft: Draft) -> discord.Embed:
    embed = discord.Embed(title="Your topic", description=draft.text, colour=discord.Colour.green())
    embed.set_footer(text="Sent for review.")
    return embed


BUTTONS: dict[Action, tuple[str, str | None, discord.ButtonStyle]] = {  # label, emoji, style
    Action.ADD: ("Add Topic", ADD_EMOJI, discord.ButtonStyle.primary),
    Action.SUBMIT: ("Submit Topic", SUBMIT_EMOJI, discord.ButtonStyle.success),
    Action.DISMISS: ("Dismiss", None, discord.ButtonStyle.secondary),
}


class CardButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"spark:addtopic:(?P<channel_id>[0-9]+):(?P<action>add|submit|dismiss)",
):
    """A button on the /addtopic card. Its custom ID carries the channel the topic is for."""

    def __init__(self, channel_id: int, action: Action, *, disabled: bool = False) -> None:
        label, emoji, style = BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                disabled=disabled,
                custom_id=f"spark:addtopic:{channel_id}:{action.value}",
            )
        )
        self.channel_id = channel_id
        self.action = action

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["channel_id"]), Action(match["action"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            match self.action:
                case Action.ADD:
                    draft = Draft.of(interaction.message)
                    await interaction.response.send_modal(AddTopicModal(self.channel_id, draft))
                case Action.SUBMIT:
                    await submit(interaction, self.channel_id)
                case Action.DISMISS:
                    await interaction.response.edit_message(content=DISMISSED, embed=None, view=None)
        except Exception as error:
            await report_failure(interaction, error)


# --- The form --------------------------------------------------------------------


class AddTopicModal(discord.ui.Modal, title="Add a conversation topic"):
    """The pop-up form: the topic, filled with the card's draft."""

    def __init__(self, channel_id: int, draft: Draft) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            default=draft.text or None,
            placeholder="Such as: What's a small thing that made your week better?",
            min_length=1,
            max_length=TOPIC_MAX_LENGTH,
        )
        self.add_item(
            discord.ui.Label(
                text="Topic",
                description="A question or prompt that gets everyone in the channel talking.",
                component=self.text_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # The form was opened from the card, so this edits the card.
        try:
            draft = Draft.written(self.text_input.value)
            await interaction.response.edit_message(
                content=card_message(self.channel_id),
                embed=card_embed(draft),
                view=card_view(self.channel_id, draft),
            )
        except Exception as error:
            await report_failure(interaction, error)


# --- Submit Topic ----------------------------------------------------------------


class SentDrafts:
    """The cards whose Submit Topic was clicked, so that a second click doesn't submit the topic twice.

    Discord lets a member click again while the first click is handled. A card
    is claimed before its topic is saved, and released only if saving fails.
    It remembers the last FORGET_AFTER cards; by then they have no buttons.
    """

    def __init__(self, forget_after: int = FORGET_AFTER) -> None:
        self._forget_after = forget_after
        self._message_ids: dict[int, None] = {}  # oldest first

    def claim(self, message_id: int) -> bool:
        """Claim the card for submitting. False if it was claimed already."""
        if message_id in self._message_ids:
            return False
        self._message_ids[message_id] = None
        if len(self._message_ids) > self._forget_after:
            del self._message_ids[next(iter(self._message_ids))]
        return True

    def release(self, message_id: int) -> None:
        self._message_ids.pop(message_id, None)


async def submit(interaction: discord.Interaction, channel_id: int) -> None:
    """Submit the card's topic for review, then show on the card that it was sent."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    message = interaction.message
    sent_drafts = client_of(interaction).sent_drafts
    if message is None or not sent_drafts.claim(message.id):
        return  # Another click is submitting it, or has submitted it.
    draft = Draft.of(message)
    try:
        # main.py's PostReviewCards posts the review card too.
        await client_of(interaction).use_cases.submit_topic.execute(
            SubmitTopicRequest(actor_id=interaction.user.id, channel_id=channel_id, text=draft.text)
        )
    except DomainError as error:
        sent_drafts.release(message.id)
        await refuse(interaction, error)  # The card keeps the draft, to fix and submit again.
        return
    except BaseException:
        sent_drafts.release(message.id)
        raise
    await interaction.edit_original_response(content=sent_message(channel_id), embed=sent_embed(draft), view=None)
