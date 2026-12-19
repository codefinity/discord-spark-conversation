"""Sparking a conversation in a voice channel from its subject's topics, reacting to a topic, and the topic card (features 1 to 7)."""

import asyncio

import pytest

from bot.core.domain.errors import CannotViewChannel, NotAConversationChannel, TopicNotFound
from bot.core.domain.topic import Reaction, TopicStatus
from bot.core.ports.driving.commands.conversation import ReactToTopicRequest, SparkConversationRequest
from bot.core.ports.driving.queries.conversation import (
    ConversationChannel,
    GetTopicCardRequest,
    ListConversationChannelsRequest,
    TopicCard,
)
from bot.core.use_cases.commands.react_to_topic import ReactToTopic
from bot.core.use_cases.commands.spark_conversation import SparkConversation
from bot.core.use_cases.queries.get_topic_card import GetTopicCard
from bot.core.use_cases.queries.list_conversation_channels import ListConversationChannels
from tests.fakes import (
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    LISTED_TEXT_CHANNEL_ID,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_ADMIN_ID,
    OTHER_CHANNEL_ID,
    OTHER_GUILD_ID,
    OTHER_MEMBER_ID,
    PHILOSOPHY,
    PLAIN_VOICE_CHANNEL_ID,
    PSYCHOLOGY,
    SAME_SUBJECT_CHANNEL_ID,
    STAFF_TALK,
    STRANGER_ID,
    SUBJECTS,
    TEXT_CHANNEL_ID,
    add_topic,
)


class Chooser:
    """Picks the first candidate, and remembers what it was offered, in place of random.choice."""

    def __init__(self) -> None:
        self.offered: list[list[int]] = []

    def __call__(self, candidates):
        self.offered.append(list(candidates))
        return candidates[0]


def spark(platform, store, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID, choose=None):
    use_case = SparkConversation(
        platform=platform,
        topics=store,
        sparks=store,
        subjects=SUBJECTS,
        **({"choose": choose} if choose is not None else {}),
    )
    return asyncio.run(use_case.execute(SparkConversationRequest(user_id=user_id, channel_id=channel_id)))


def react(platform, store, topic_id, reaction=Reaction.LIKE, *, user_id=MEMBER_ID):
    use_case = ReactToTopic(platform=platform, topics=store, reactions=store, subjects=SUBJECTS)
    asyncio.run(use_case.execute(ReactToTopicRequest(user_id=user_id, topic_id=topic_id, reaction=reaction)))


def card(platform, store, topic_id, *, user_id=MEMBER_ID):
    use_case = GetTopicCard(platform=platform, reader=store, subjects=SUBJECTS)
    return asyncio.run(use_case.execute(GetTopicCardRequest(user_id=user_id, topic_id=topic_id)))


def list_channels(platform, *, user_id=MEMBER_ID, guild_id=None):
    use_case = ListConversationChannels(platform=platform, subjects=SUBJECTS)
    return asyncio.run(use_case.execute(ListConversationChannelsRequest(user_id=user_id, guild_id=guild_id)))


# --- SparkConversation --------------------------------------------------------


def test_a_spark_picks_at_random_among_the_approved_topics_of_the_channels_subject_only(platform, store):
    first = add_topic(store)
    second = add_topic(store)
    add_topic(store, status=TopicStatus.PENDING)
    add_topic(store, status=TopicStatus.REJECTED)
    add_topic(store, subject=PHILOSOPHY)
    chooser = Chooser()

    topic_id = spark(platform, store, choose=chooser)

    assert chooser.offered == [[first, second]]
    assert topic_id == first


def test_every_channel_of_a_subject_sparks_its_topics(platform, store):
    topic_id = add_topic(store, subject=PSYCHOLOGY, text="How do you deal with sadness?")

    assert spark(platform, store, channel_id=CHANNEL_ID) == topic_id
    assert spark(platform, store, channel_id=SAME_SUBJECT_CHANNEL_ID) == topic_id
    assert spark(platform, store, channel_id=OTHER_CHANNEL_ID) is None  # Philosophy has no topics yet.


def test_the_default_choice_is_random_over_every_approved_topic(platform, store):
    topic_ids = {add_topic(store) for _ in range(3)}

    picked = {spark(platform, store) for _ in range(60)}

    assert picked == topic_ids


def test_a_spark_records_who_sparked_which_topic_and_where(platform, store):
    topic_id = add_topic(store)

    spark(platform, store, user_id=OTHER_MEMBER_ID, channel_id=SAME_SUBJECT_CHANNEL_ID)

    assert store.sparks == [(topic_id, SAME_SUBJECT_CHANNEL_ID, OTHER_MEMBER_ID)]


def test_the_topic_sparked_last_in_the_channel_is_not_picked_again_straight_away(platform, store):
    first, second, third = add_topic(store), add_topic(store), add_topic(store)
    chooser = Chooser()

    picks = [spark(platform, store, choose=chooser) for _ in range(3)]

    assert picks == [first, second, first]
    assert chooser.offered == [[first, second, third], [second, third], [first, third]]


def test_the_last_topic_of_another_channel_does_not_count_even_of_the_same_subject(platform, store):
    first, second = add_topic(store), add_topic(store)
    spark(platform, store, channel_id=SAME_SUBJECT_CHANNEL_ID, choose=Chooser())  # sparks first there
    chooser = Chooser()

    spark(platform, store, choose=chooser)

    assert store.sparks[0][:2] == (first, SAME_SUBJECT_CHANNEL_ID)
    assert chooser.offered == [[first, second]]


def test_a_subjects_only_topic_is_sparked_every_time(platform, store):
    topic_id = add_topic(store)

    assert [spark(platform, store) for _ in range(3)] == [topic_id] * 3


def test_a_subject_without_approved_topics_sparks_nothing(platform, store):
    add_topic(store, status=TopicStatus.PENDING)
    add_topic(store, subject=PHILOSOPHY)

    assert spark(platform, store) is None
    assert store.sparks == []


@pytest.mark.parametrize(
    "channel_id", [PLAIN_VOICE_CHANNEL_ID, TEXT_CHANNEL_ID, LISTED_TEXT_CHANNEL_ID, GONE_CHANNEL_ID, 12345]
)
def test_a_spark_outside_a_conversation_channel_is_refused(platform, store, channel_id):
    add_topic(store)

    with pytest.raises(NotAConversationChannel):
        spark(platform, store, channel_id=channel_id)


@pytest.mark.parametrize(("user_id", "channel_id"), [(MEMBER_ID, HIDDEN_CHANNEL_ID), (STRANGER_ID, CHANNEL_ID)])
def test_a_member_who_cannot_see_the_channel_cannot_spark_in_it(platform, store, user_id, channel_id):
    add_topic(store, subject=STAFF_TALK)
    add_topic(store)

    with pytest.raises(CannotViewChannel):
        spark(platform, store, user_id=user_id, channel_id=channel_id)
    assert store.sparks == []


def test_each_server_has_its_own_topics_of_a_subject(platform, store):
    elsewhere = add_topic(store, guild_id=OTHER_GUILD_ID)

    assert spark(platform, store, channel_id=ELSEWHERE_CHANNEL_ID) == elsewhere
    assert spark(platform, store) is None


# --- ReactToTopic -------------------------------------------------------------


def test_a_reaction_is_recorded_and_a_new_one_replaces_it(platform, store):
    topic_id = add_topic(store)

    react(platform, store, topic_id, Reaction.LIKE)
    react(platform, store, topic_id, Reaction.DISLIKE)
    react(platform, store, topic_id, Reaction.LIKE, user_id=OTHER_MEMBER_ID)

    assert store.reactions == {(MEMBER_ID, topic_id): Reaction.DISLIKE, (OTHER_MEMBER_ID, topic_id): Reaction.LIKE}


@pytest.mark.parametrize("status", [TopicStatus.PENDING, TopicStatus.REJECTED])
def test_only_approved_topics_take_reactions(platform, store, status):
    topic_id = add_topic(store, status=status)

    with pytest.raises(TopicNotFound):
        react(platform, store, topic_id)
    with pytest.raises(TopicNotFound):
        react(platform, store, 404)
    assert store.reactions == {}


@pytest.mark.parametrize(
    ("user_id", "subject"),
    [
        (MEMBER_ID, STAFF_TALK),  # its only channel is hidden from them
        (STRANGER_ID, PSYCHOLOGY),  # not in the server
        (OTHER_ADMIN_ID, PSYCHOLOGY),  # sees Psychology's channel in the other server only
    ],
)
def test_a_member_who_cannot_see_a_channel_of_the_topics_subject_cannot_react(platform, store, user_id, subject):
    topic_id = add_topic(store, subject=subject)

    with pytest.raises(CannotViewChannel):
        react(platform, store, topic_id, user_id=user_id)
    assert store.reactions == {}


def test_one_voice_channel_of_the_subject_is_enough_to_react(platform, store):
    topic_id = add_topic(store)
    platform.hidden_from[CHANNEL_ID] = {MEMBER_ID}

    react(platform, store, topic_id)  # They still see Calm corner.

    platform.hidden_from[SAME_SUBJECT_CHANNEL_ID] = {MEMBER_ID}
    with pytest.raises(CannotViewChannel):  # A text channel listed by mistake doesn't count.
        react(platform, store, topic_id, Reaction.DISLIKE)
    assert store.reactions == {(MEMBER_ID, topic_id): Reaction.LIKE}


# --- GetTopicCard -------------------------------------------------------------


def test_the_card_shows_the_topic_its_subject_who_suggested_it_and_its_likes_and_dislikes(platform, store):
    topic_id = add_topic(store, text="How do you deal with sadness?", submitted_by=OTHER_MEMBER_ID)
    react(platform, store, topic_id, Reaction.LIKE)
    react(platform, store, topic_id, Reaction.LIKE, user_id=MANAGER_ID)
    react(platform, store, topic_id, Reaction.DISLIKE, user_id=OTHER_MEMBER_ID)

    assert card(platform, store, topic_id) == TopicCard(
        topic_id=topic_id,
        guild_id=GUILD_ID,
        subject=PSYCHOLOGY,
        text="How do you deal with sadness?",
        submitted_by=OTHER_MEMBER_ID,
        likes=2,
        dislikes=1,
    )


def test_there_is_no_card_for_a_topic_members_may_not_see(platform, store):
    pending = add_topic(store, status=TopicStatus.PENDING)
    hidden = add_topic(store, subject=STAFF_TALK)
    unlisted = add_topic(store, subject="Astronomy")  # no longer in SUBJECTS

    for topic_id in (pending, hidden, unlisted, 404):
        with pytest.raises(TopicNotFound):
            card(platform, store, topic_id)


# --- ListConversationChannels -------------------------------------------------


def test_lists_the_voice_channels_the_member_can_see_by_name_with_their_subjects(platform):
    assert list_channels(platform) == [
        ConversationChannel(channel_id=SAME_SUBJECT_CHANNEL_ID, guild_id=GUILD_ID, name="Calm corner", subject=PSYCHOLOGY),
        ConversationChannel(channel_id=OTHER_CHANNEL_ID, guild_id=GUILD_ID, name="games night", subject=PHILOSOPHY),
        ConversationChannel(channel_id=ELSEWHERE_CHANNEL_ID, guild_id=OTHER_GUILD_ID, name="hangout", subject=PSYCHOLOGY),
        ConversationChannel(channel_id=CHANNEL_ID, guild_id=GUILD_ID, name="Lounge", subject=PSYCHOLOGY),
    ]


def test_lists_one_servers_channels(platform):
    assert [c.channel_id for c in list_channels(platform, guild_id=OTHER_GUILD_ID)] == [ELSEWHERE_CHANNEL_ID]


def test_a_stranger_sees_no_channels(platform):
    assert list_channels(platform, user_id=STRANGER_ID) == []
