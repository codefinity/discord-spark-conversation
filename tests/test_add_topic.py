"""/addtopic: the private card with Add Topic, Submit Topic and Dismiss, and its pop-up form (no Discord)."""

import asyncio

import discord
import pytest

from bot.adapters.driving.discord.ui.add_topic import (
    DISMISSED,
    MODAL_TIMEOUT,
    Action,
    AddTopicModal,
    CardButton,
    Draft,
    SentDrafts,
    add_topic_command,
    card_embed,
    sent_message,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain.errors import CannotViewChannel, NotAConversationChannel
from bot.core.domain.topic import TOPIC_MAX_LENGTH, TopicStatus
from tests.discord_fakes import FakeInteraction, FakeMessage, FakeTextChannel, connect
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    PSYCHOLOGY,
    TEXT_CHANNEL_ID,
)

DRAFT = Draft(text="Would you rather:\n- fly\n- be invisible")


def use_add_topic(client, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=channel_id)
    asyncio.run(add_topic_command.callback(interaction))
    return interaction


def card(draft=Draft(), message_id=5000):
    """The card as Discord hands it back with a click on one of its buttons."""
    return FakeMessage(message_id, embeds=[card_embed(draft)])


def buttons(view):
    return {button.action: button for button in view.children}


def click(client, action, message, *, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=channel_id, message=message)
    asyncio.run(CardButton(channel_id, action).callback(interaction))
    return interaction


def send_form(client, message, text):
    async def run():
        modal = AddTopicModal(CHANNEL_ID, Draft.of(message))
        modal.text_input._value = text  # discord.py fills the input from the member's answer.
        await modal.on_submit(interaction)

    interaction = FakeInteraction(client, MEMBER_ID, channel_id=CHANNEL_ID, message=message)
    asyncio.run(run())
    return interaction


# --- /addtopic: the card -------------------------------------------------------


def test_add_topic_outside_a_conversation_channel_is_refused(platform, store):
    interaction = use_add_topic(connect(platform, store), TEXT_CHANNEL_ID)

    assert interaction.response.sent == [(explain(NotAConversationChannel()), {"ephemeral": True})]


def test_add_topic_shows_a_private_card_with_add_topic_submit_topic_and_dismiss(platform, store):
    [(content, options)] = use_add_topic(connect(platform, store)).response.sent

    assert options["ephemeral"] is True
    assert "Suggest a conversation topic about **Psychology**." in content
    embed = options["embed"]
    assert embed.description is None
    assert [(field.name, field.value) for field in embed.fields] == [("Still to write", "The topic: click **Add Topic**.")]
    found = buttons(options["view"])
    assert [(action, button.item.label) for action, button in found.items()] == [
        (Action.ADD, "Add Topic"),
        (Action.SUBMIT, "Submit Topic"),
        (Action.DISMISS, "Dismiss"),
    ]
    assert [button.custom_id for button in found.values()] == [
        f"spark:addtopic:{CHANNEL_ID}:{action}" for action in Action
    ]
    assert found[Action.SUBMIT].item.disabled is True  # Nothing to submit yet.
    assert store.topics == {}


def test_the_card_names_the_subject_of_its_channel(platform, store):
    [(content, _)] = use_add_topic(connect(platform, store), OTHER_CHANNEL_ID).response.sent

    assert "about **Philosophy**" in content


# --- Add Topic: the pop-up form ------------------------------------------------


def test_add_topic_opens_a_form_for_the_topic(platform, store):
    client = connect(platform, store)

    modal = click(client, Action.ADD, card()).response.modal
    another = click(client, Action.ADD, card()).response.modal

    assert isinstance(modal, AddTopicModal)
    assert (modal.channel_id, modal.title, modal.timeout) == (CHANNEL_ID, "Add a conversation topic", MODAL_TIMEOUT)
    assert [label.text for label in modal.children] == ["Topic"]
    assert (modal.text_input.min_length, modal.text_input.max_length) == (1, TOPIC_MAX_LENGTH)
    assert modal.text_input.style is discord.TextStyle.paragraph  # line breaks allowed
    assert modal.text_input.default is None
    # discord.py keeps open forms by custom ID, so two forms must not share one.
    assert modal.custom_id != another.custom_id


def test_the_form_opens_with_what_the_card_shows(platform, store):
    modal = click(connect(platform, store), Action.ADD, card(DRAFT)).response.modal

    assert modal.text_input.default == DRAFT.text


def test_sending_the_form_puts_the_topic_on_the_card_and_saves_nothing_yet(platform, store):
    interaction = send_form(connect(platform, store), card(), "  Mountains or sea?\n")

    edited = interaction.response.edited
    assert (edited["embed"].description, edited["embed"].fields) == ("Mountains or sea?", [])
    assert buttons(edited["view"])[Action.SUBMIT].item.disabled is False
    assert store.topics == {}


def test_once_the_topic_is_written_add_topic_reads_edit_topic(platform, store):
    edited = send_form(connect(platform, store), card(), "Mountains or sea?").response.edited

    found = buttons(edited["view"])
    assert [(action, button.item.label) for action, button in found.items()] == [
        (Action.ADD, "Edit Topic"),
        (Action.SUBMIT, "Submit Topic"),
        (Action.DISMISS, "Dismiss"),
    ]
    # The same button as Add Topic: the same custom ID, so the same handler.
    assert found[Action.ADD].custom_id == f"spark:addtopic:{CHANNEL_ID}:add"
    assert "**Edit Topic** to change it" in edited["content"]
    assert "**Add Topic**" not in edited["content"]


def test_edit_topic_opens_the_form_with_the_topic(platform, store):
    client = connect(platform, store)
    edited = send_form(client, card(), "Mountains or sea?").response.edited
    message = FakeMessage(5000, embeds=[edited["embed"]])

    modal = click(client, Action.ADD, message).response.modal

    assert modal.text_input.default == "Mountains or sea?"


def test_a_topic_of_only_spaces_stays_to_write(platform, store):
    edited = send_form(connect(platform, store), card(), "   ").response.edited

    assert edited["embed"].description is None
    assert buttons(edited["view"])[Action.SUBMIT].item.disabled is True
    assert buttons(edited["view"])[Action.ADD].item.label == "Add Topic"


# --- Submit Topic and Dismiss --------------------------------------------------


def test_submit_topic_saves_the_topic_and_posts_its_review_card(platform, store):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    client = connect(platform, store, admins)

    interaction = click(client, Action.SUBMIT, card(DRAFT))

    [topic] = store.topics.values()
    assert (topic.guild_id, topic.subject, topic.submitted_by) == (GUILD_ID, PSYCHOLOGY, MEMBER_ID)
    assert (topic.text, topic.status) == (DRAFT.text, TopicStatus.PENDING)
    [review_card] = admins.sent
    assert review_card.embed.description == DRAFT.text
    [edit] = interaction.edits
    assert (edit["content"], edit["view"]) == (sent_message(PSYCHOLOGY), None)  # No more buttons.
    assert "in every channel about **Psychology**" in edit["content"]
    assert (edit["embed"].description, edit["embed"].colour) == (DRAFT.text, discord.Colour.green())
    assert interaction.followup.sent == []


def test_a_refused_topic_stays_on_the_card_to_submit_again(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    draft_card = card(DRAFT)

    refused = click(client, Action.SUBMIT, draft_card, channel_id=HIDDEN_CHANNEL_ID)  # MEMBER can't see it.

    assert store.topics == {}
    assert refused.edits == []  # The card keeps the draft.
    assert refused.followup.sent == [(explain(CannotViewChannel()), {"ephemeral": True})]

    platform.hidden_from.clear()  # Now they can.
    click(client, Action.SUBMIT, draft_card, channel_id=HIDDEN_CHANNEL_ID)
    assert len(store.topics) == 1


def test_a_second_click_on_submit_topic_does_not_submit_it_twice(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    draft_card = card(DRAFT)

    first = click(client, Action.SUBMIT, draft_card)
    second = click(client, Action.SUBMIT, draft_card)

    assert len(store.topics) == 1
    assert (len(first.edits), second.edits, second.followup.sent) == (1, [], [])


def test_dismiss_throws_the_draft_away(platform, store):
    interaction = click(connect(platform, store), Action.DISMISS, card(DRAFT))

    assert interaction.response.edited == {"content": DISMISSED, "embed": None, "view": None}
    assert store.topics == {}


def test_sent_drafts_forget_the_oldest():
    sent = SentDrafts(forget_after=2)

    assert [sent.claim(1), sent.claim(1), sent.claim(2), sent.claim(3)] == [True, False, True, True]
    assert sent.claim(1) is True  # Forgotten: by then its card has no buttons.
    sent.release(3)
    assert sent.claim(3) is True


# --- The card's buttons and draft ----------------------------------------------


@pytest.mark.parametrize("action", list(Action))
def test_a_card_button_carries_its_channel_and_action(action):
    custom_id = CardButton(CHANNEL_ID, action).custom_id
    match = CardButton.__discord_ui_compiled_template__.fullmatch(custom_id)

    button = asyncio.run(CardButton.from_custom_id(None, None, match))

    assert (button.channel_id, button.action) == (CHANNEL_ID, action)


def test_a_card_holds_its_draft():
    assert Draft.of(card(DRAFT)) == DRAFT
    assert Draft.of(card()) == Draft()
    assert Draft.of(None) == Draft()
