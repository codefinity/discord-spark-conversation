"""/sparkconversation, New topic, and Like and Dislike on the topic card (no Discord)."""

import asyncio

from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.spark import (
    ReactionButton,
    SparkButton,
    no_topics_message,
    reacted_message,
    spark_command,
)
from bot.core.domain.errors import CannotViewChannel, NotAConversationChannel
from bot.core.domain.topic import Reaction, TopicStatus
from tests.discord_fakes import FakeInteraction, FakeMessage, connect
from tests.fakes import (
    CHANNEL_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_MEMBER_ID,
    PHILOSOPHY,
    PLAIN_VOICE_CHANNEL_ID,
    PSYCHOLOGY,
    SAME_SUBJECT_CHANNEL_ID,
    STAFF_TALK,
    TEXT_CHANNEL_ID,
    add_topic,
)


def use_spark(client, channel_id=CHANNEL_ID, user_id=MEMBER_ID):
    interaction = FakeInteraction(client, user_id, channel_id=channel_id)
    asyncio.run(spark_command.callback(interaction))
    return interaction


def click_new_topic(client, channel_id=CHANNEL_ID, user_id=MEMBER_ID):
    interaction = FakeInteraction(client, user_id, channel_id=channel_id, message=FakeMessage())
    asyncio.run(SparkButton(channel_id).callback(interaction))
    return interaction


def click_reaction(client, topic_id, reaction, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, user_id, channel_id=channel_id, message=FakeMessage())
    asyncio.run(ReactionButton(topic_id, reaction).callback(interaction))
    return interaction


def labels(view):
    return [button.item.label for button in view.children]


# --- /sparkconversation -------------------------------------------------------


def test_spark_posts_the_card_of_one_of_the_subjects_topics_for_everyone(platform, store):
    topic_id = add_topic(store, text="How do you deal with sadness?")
    add_topic(store, subject=PHILOSOPHY, text="Is it ever right to break a promise?")

    interaction = use_spark(connect(platform, store), SAME_SUBJECT_CHANNEL_ID)

    assert interaction.response.deferred == {"thinking": True}  # public: not ephemeral
    [(content, options)] = interaction.followup.sent
    assert content is None
    assert "ephemeral" not in options
    assert options["embed"].description == "How do you deal with sadness?"
    assert labels(options["view"]) == ["0", "0", "New topic"]
    # New topic sparks again where the card is, whichever channel of the subject that is.
    assert options["view"].children[2].channel_id == SAME_SUBJECT_CHANNEL_ID
    assert store.sparks == [(topic_id, SAME_SUBJECT_CHANNEL_ID, MEMBER_ID)]


def test_spark_for_a_subject_without_topics_says_how_to_add_one(platform, store):
    add_topic(store, status=TopicStatus.PENDING)

    interaction = use_spark(connect(platform, store))

    assert interaction.followup.sent == [(no_topics_message(PSYCHOLOGY), {})]
    assert "**Psychology**" in no_topics_message(PSYCHOLOGY)
    assert "/addtopic" in no_topics_message(PSYCHOLOGY)


def test_spark_outside_a_conversation_channel_is_refused_only_to_the_member(platform, store):
    for channel_id in (TEXT_CHANNEL_ID, PLAIN_VOICE_CHANNEL_ID):
        interaction = use_spark(connect(platform, store), channel_id)

        assert interaction.response.deferred is None
        assert interaction.response.sent == [(explain(NotAConversationChannel()), {"ephemeral": True})]


def test_new_topic_posts_another_card_of_the_same_subject(platform, store):
    first = add_topic(store, text="First")
    second = add_topic(store, text="Second")
    client = connect(platform, store)

    use_spark(client)
    interaction = click_new_topic(client)

    [(_, options)] = interaction.followup.sent
    assert [topic_id for topic_id, _, _ in store.sparks] in ([first, second], [second, first])
    assert options["embed"].description == store.topics[store.sparks[1][0]].text


def test_new_topic_is_refused_to_a_member_who_cannot_see_the_channel(platform, store):
    add_topic(store, subject=STAFF_TALK)

    interaction = click_new_topic(connect(platform, store), HIDDEN_CHANNEL_ID)

    assert interaction.followup.sent == [(explain(CannotViewChannel()), {"ephemeral": True})]
    assert store.sparks == []


# --- Like and Dislike ---------------------------------------------------------


def test_a_reaction_redraws_the_card_with_the_new_counts_and_tells_the_member(platform, store):
    topic_id = add_topic(store)
    client = connect(platform, store)
    click_reaction(client, topic_id, Reaction.LIKE, user_id=OTHER_MEMBER_ID)

    interaction = click_reaction(client, topic_id, Reaction.DISLIKE, channel_id=SAME_SUBJECT_CHANNEL_ID)

    assert store.reactions[(MEMBER_ID, topic_id)] is Reaction.DISLIKE
    [edit] = interaction.edits
    assert labels(edit["view"]) == ["1", "1", "New topic"]
    assert edit["view"].children[2].channel_id == SAME_SUBJECT_CHANNEL_ID  # the card's own channel
    assert interaction.followup.sent == [(reacted_message(Reaction.DISLIKE), {"ephemeral": True})]


def test_changing_ones_mind_moves_the_count(platform, store):
    topic_id = add_topic(store)
    client = connect(platform, store)
    click_reaction(client, topic_id, Reaction.LIKE)

    interaction = click_reaction(client, topic_id, Reaction.DISLIKE)

    assert labels(interaction.edits[0]["view"])[:2] == ["0", "1"]


def test_a_reaction_from_a_member_who_cannot_see_the_channel_is_refused(platform, store):
    topic_id = add_topic(store, subject=STAFF_TALK)

    interaction = click_reaction(connect(platform, store), topic_id, Reaction.LIKE, channel_id=HIDDEN_CHANNEL_ID)

    assert interaction.edits == []
    assert interaction.followup.sent == [(explain(CannotViewChannel()), {"ephemeral": True})]
    assert store.reactions == {}
