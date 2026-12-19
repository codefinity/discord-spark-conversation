"""The review card in the admin channel: posting it, Accept and Reject, and the setup check (no Discord)."""

import asyncio
import logging
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.review import (
    ReviewButton,
    check_admin_channels,
    review,
    review_embed,
    review_message,
    review_view,
)
from bot.core.domain.errors import NotAnAdmin, TopicNotPending
from bot.core.domain.subject import Subjects
from bot.core.domain.topic import TopicStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewTopicRequest, SubmitTopicRequest
from bot.core.ports.driving.queries.curation import ReviewCard, TopicSummary
from tests.discord_fakes import FakeClient, FakeInteraction, FakeTextChannel, FakeVoiceChannel, connect, fake_guild
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    ADMIN_ID,
    CHANNEL_ID,
    MANAGER_ID,
    MEMBER_ID,
    PSYCHOLOGY,
    REVIEWED_AT,
    SUBMITTED_AT,
)


def summary(status=TopicStatus.PENDING, reviewed_by=None) -> TopicSummary:
    return TopicSummary(
        topic_id=7,
        guild_id=1,
        subject=PSYCHOLOGY,
        text="Mountains or sea?",
        status=status,
        submitted_by=MEMBER_ID,
        submitted_at=SUBMITTED_AT,
        reviewed_by=reviewed_by,
        reviewed_at=REVIEWED_AT if reviewed_by is not None else None,
        sparks=0,
        likes=0,
        dislikes=0,
    )


def fields(embed):
    return {field.name: field.value for field in embed.fields}


def submit(client, text="Mountains or sea?"):
    request = SubmitTopicRequest(actor_id=MEMBER_ID, channel_id=CHANNEL_ID, text=text)
    return asyncio.run(client.use_cases.submit_topic.execute(request))


def click(client, topic_id, verdict, user_id):
    interaction = FakeInteraction(client, user_id)
    asyncio.run(review(interaction, topic_id, verdict))
    return interaction


# --- The card ------------------------------------------------------------------


def test_a_review_button_carries_its_topic_and_verdict():
    for verdict in Verdict:
        custom_id = ReviewButton(7, verdict).custom_id
        match = ReviewButton.__discord_ui_compiled_template__.fullmatch(custom_id)
        button = asyncio.run(ReviewButton.from_custom_id(None, None, match))
        assert (button.topic_id, button.verdict) == (7, verdict)


def test_a_pending_card_shows_the_topic_and_offers_accept_and_reject():
    card = ReviewCard(topic=summary(), admin_channel_id=ADMIN_CHANNEL_ID)

    embed = review_embed(card)
    accept, reject = review_view(card).children

    assert (embed.description, embed.timestamp) == ("Mountains or sea?", SUBMITTED_AT)
    assert fields(embed) == {"Subject": "Psychology", "Suggested by": f"<@{MEMBER_ID}>"}
    assert review_message(card) == "A topic about **Psychology** is waiting for review."
    assert (accept.item.label, accept.custom_id, accept.item.style) == (
        "Accept",
        "spark:review:7:approve",
        discord.ButtonStyle.success,
    )
    assert (reject.item.label, reject.custom_id, reject.item.style) == (
        "Reject",
        "spark:review:7:reject",
        discord.ButtonStyle.danger,
    )


@pytest.mark.parametrize(
    ("status", "field", "word", "colour"),
    [
        (TopicStatus.APPROVED, "Accepted by", "accepted", discord.Colour.green()),
        (TopicStatus.REJECTED, "Rejected by", "rejected", discord.Colour.red()),
    ],
)
def test_a_reviewed_card_shows_who_reviewed_it_and_has_no_buttons(status, field, word, colour):
    card = ReviewCard(topic=summary(status, reviewed_by=MANAGER_ID), admin_channel_id=ADMIN_CHANNEL_ID)

    embed = review_embed(card)

    assert fields(embed)[field] == f"<@{MANAGER_ID}>"
    assert embed.colour == colour
    assert review_message(card) == f"A topic about **Psychology** was {word}."
    assert review_view(card) is None


# --- Posting the card ----------------------------------------------------------


def test_a_submitted_topic_gets_a_review_card_in_its_servers_admin_channel(platform, store):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    client = connect(platform, store, admins)

    topic_id = submit(client)

    [message] = admins.sent
    assert message.content == "A topic about **Psychology** is waiting for review."
    assert message.embed.description == "Mountains or sea?"
    assert [button.custom_id for button in message.view.children] == [
        f"spark:review:{topic_id}:approve",
        f"spark:review:{topic_id}:reject",
    ]
    mentions = message.allowed_mentions
    assert (mentions.everyone, mentions.users, mentions.roles) == (False, False, False)


def test_without_an_admin_channel_the_topic_waits_without_a_card(platform, store, caplog):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    client = connect(platform, store, admins, admin_channel_ids=frozenset())

    topic_id = submit(client)

    assert admins.sent == []
    assert store.topics[topic_id].status is TopicStatus.PENDING
    assert "its server has no admin channel" in caplog.text


def test_a_card_that_cannot_be_posted_does_not_fail_the_submission(platform, store, caplog):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    admins.fail_with = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
    client = connect(platform, store, admins)

    topic_id = submit(client)

    assert store.topics[topic_id].status is TopicStatus.PENDING
    assert f"Topic {topic_id} has no review card: Discord refused" in caplog.text
    assert "Traceback" not in caplog.text


def test_a_private_channel_the_bot_was_not_added_to_gets_no_card_and_a_clear_warning(platform, store, caplog):
    # Discord tells the bot about the channel, as ___hidden___, but would refuse the message.
    admins = FakeTextChannel(ADMIN_CHANNEL_ID, name="___hidden___", granted=())
    admins.fail_with = AssertionError("the bot must not try to post")
    client = connect(platform, store, admins)

    topic_id = submit(client)

    assert store.topics[topic_id].status is TopicStatus.PENDING
    assert (
        f"Topic {topic_id} has no review card: the bot lacks View Channels, Send Messages, Embed Links in "
        f"admin channel {ADMIN_CHANNEL_ID} ('___hidden___') in 'Hangout Club'. Add the bot's role"
    ) in caplog.text


# --- Accept and Reject ---------------------------------------------------------


@pytest.mark.parametrize("admin_id", [ADMIN_ID, MANAGER_ID])
@pytest.mark.parametrize(
    ("verdict", "status", "field"),
    [(Verdict.APPROVE, TopicStatus.APPROVED, "Accepted by"), (Verdict.REJECT, TopicStatus.REJECTED, "Rejected by")],
)
def test_an_admin_reviews_a_topic_from_its_card(platform, store, admin_id, verdict, status, field):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    topic_id = submit(client)

    interaction = click(client, topic_id, verdict, admin_id)

    assert (store.topics[topic_id].status, store.topics[topic_id].reviewed_by) == (status, admin_id)
    [edit] = interaction.edits
    assert edit["view"] is None  # The buttons go.
    assert fields(edit["embed"])[field] == f"<@{admin_id}>"
    assert interaction.followup.sent == []


def test_a_member_who_is_not_an_admin_cannot_review_and_the_card_stays(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    topic_id = submit(client)

    interaction = click(client, topic_id, Verdict.APPROVE, MEMBER_ID)  # its submitter

    assert store.topics[topic_id].status is TopicStatus.PENDING
    assert interaction.edits == []
    assert interaction.followup.sent == [(explain(NotAnAdmin()), {"ephemeral": True})]


def test_a_card_reviewed_elsewhere_shows_that_review_once_clicked(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    topic_id = submit(client)
    # Another admin, or the API, rejects it first.
    request = ReviewTopicRequest(actor_id=MANAGER_ID, topic_id=topic_id, verdict=Verdict.REJECT)
    asyncio.run(client.use_cases.review_topic.execute(request))

    interaction = click(client, topic_id, Verdict.APPROVE, ADMIN_ID)

    assert store.topics[topic_id].status is TopicStatus.REJECTED
    [edit] = interaction.edits
    assert (edit["view"], fields(edit["embed"])["Rejected by"]) == (None, f"<@{MANAGER_ID}>")
    assert interaction.followup.sent == [(explain(TopicNotPending(TopicStatus.REJECTED)), {"ephemeral": True})]


# --- Checking the setup --------------------------------------------------------


def test_the_setup_check_reports_each_problem_with_the_admin_channels(caplog):
    club, other, third = fake_guild(1, "Hangout Club"), fake_guild(2, "Other"), fake_guild(3, "Third")
    channels = [
        FakeVoiceChannel(10, guild=club),
        FakeVoiceChannel(30, guild=other),
        FakeTextChannel(40, name="admins", guild=club),
        FakeTextChannel(45, name="admins-2", guild=club),
        FakeTextChannel(41, name="open", guild=other, everyone_can_view=True),
        FakeTextChannel(42, name="quiet", guild=third, granted=("view_channel",)),
        FakeVoiceChannel(43, name="a voice channel", guild=third),
    ]
    client = FakeClient(
        channels, subjects=Subjects({"Psychology": [10, 30]}), admin_channel_ids=frozenset({40, 41, 42, 43, 45, 99})
    )

    with caplog.at_level(logging.INFO):
        check_admin_channels(client)

    assert "Admins review topics in 'admins' in 'Hangout Club'" in caplog.text
    assert "'Hangout Club' has more than one admin channel: the bot uses 'admins', and ignores 'admins-2'" in caplog.text
    assert "Admin channel 'open' in 'Other' is visible to @everyone, so the bot ignores it" in caplog.text
    assert "the bot lacks Send Messages, Embed Links in admin channel 42 ('quiet') in 'Third'" in caplog.text
    assert "Admin channel 43 in ADMIN_CHANNEL_IDS is not a text channel the bot can see" in caplog.text
    assert "Admin channel 99 in ADMIN_CHANNEL_IDS is not a text channel the bot can see" in caplog.text
    assert "'Other' has no admin channel" in caplog.text
    assert "'Hangout Club' has no admin channel" not in caplog.text
