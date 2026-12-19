"""The topic card and its buttons, and the messages for every refusal (no connection to Discord)."""

import asyncio

import discord
import pytest
from discord import app_commands

from bot.adapters.driving.api.errors import describe
from bot.adapters.driving.discord.ui.add_topic import add_topic_command
from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.spark import (
    ReactionButton,
    SparkButton,
    spark_command,
    topic_embed,
    topic_view,
)
from bot.core.domain import errors
from bot.core.domain.errors import DomainError, TopicNotPending
from bot.core.domain.topic import Reaction, TopicStatus
from bot.core.ports.driving.queries.conversation import TopicCard

CHANNEL_ID = 1234567890123456789
CARD = TopicCard(
    topic_id=7,
    guild_id=1,
    subject="Psychology",
    text="Mountains or sea?",
    submitted_by=987654321098765432,
    likes=3,
    dislikes=1,
)


def parse(button_class, custom_id):
    """What a click on a button with this custom ID acts on, as discord.py rebuilds it after a restart."""
    match = button_class.__discord_ui_compiled_template__.fullmatch(custom_id)
    assert match is not None, custom_id
    return asyncio.run(button_class.from_custom_id(None, None, match))


def test_the_commands_are_named_as_asked_and_take_no_options():
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))

    for command, name in [(spark_command, "sparkconversation"), (add_topic_command, "addtopic")]:
        payload = command.to_dict(tree)
        assert (payload["name"], payload["options"]) == (name, [])
        assert command.guild_only is True


def test_a_new_topic_button_carries_its_channel():
    assert parse(SparkButton, SparkButton(1234567890123456789).custom_id).channel_id == 1234567890123456789


@pytest.mark.parametrize("reaction", list(Reaction))
def test_a_reaction_button_carries_its_topic_and_reaction(reaction):
    button = parse(ReactionButton, ReactionButton(7, reaction, count=5).custom_id)
    assert (button.topic_id, button.reaction) == (7, reaction)


def test_the_card_shows_the_topic_its_subject_and_who_suggested_it():
    embed = topic_embed(CARD)

    assert embed.description == "Mountains or sea?"
    assert "talk about" in embed.title
    assert [(field.name, field.value) for field in embed.fields] == [
        ("Subject", "Psychology"),
        ("Suggested by", "<@987654321098765432>"),
    ]
    assert "New topic" in embed.footer.text


def test_the_card_has_like_and_dislike_icons_with_their_counts_and_a_new_topic_button():
    like, dislike, new_topic = topic_view(CARD, CHANNEL_ID).children

    assert (str(like.item.emoji), like.item.label, like.custom_id) == ("\N{THUMBS UP SIGN}", "3", "spark:react:7:like")
    assert (str(dislike.item.emoji), dislike.item.label, dislike.custom_id) == (
        "\N{THUMBS DOWN SIGN}",
        "1",
        "spark:react:7:dislike",
    )
    assert (new_topic.item.label, new_topic.custom_id) == ("New topic", f"spark:new:{CHANNEL_ID}")


def domain_errors():
    for name in dir(errors):
        value = getattr(errors, name)
        if isinstance(value, type) and issubclass(value, DomainError) and value is not DomainError:
            yield value(TopicStatus.APPROVED) if value is TopicNotPending else value()


@pytest.mark.parametrize("error", list(domain_errors()), ids=lambda error: type(error).__name__)
def test_every_refusal_has_its_own_message_in_discord_and_in_the_api(error):
    assert explain(error) != explain(DomainError())
    status, detail = describe(error)
    assert (status, detail) != describe(DomainError())
    assert 400 <= status < 500


def test_discord_says_accepted_where_the_api_says_approved():
    error = TopicNotPending(TopicStatus.APPROVED)

    assert explain(error) == "That topic has already been accepted."
    assert describe(error)[1] == "That topic has already been approved."
    assert explain(TopicNotPending(TopicStatus.REJECTED)) == "That topic has already been rejected."
