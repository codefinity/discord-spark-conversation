"""Curation: members submit topics, and admins (who see the admin channel, or Manage Server) review them."""

import asyncio
from dataclasses import replace

import pytest

from bot.core.domain.errors import (
    CannotViewChannel,
    InvalidTopic,
    NotAConversationChannel,
    NotAnAdmin,
    TopicNotFound,
    TopicNotPending,
)
from bot.core.domain.topic import Topic, TopicStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewTopicRequest, SubmitTopicRequest
from bot.core.ports.driving.queries.curation import GetReviewCardRequest, ListChannelTopicsRequest, ListMyTopicsRequest
from bot.core.use_cases.commands.review_topic import ReviewTopic
from bot.core.use_cases.commands.submit_topic import SubmitTopic
from bot.core.use_cases.queries.get_review_card import GetReviewCard
from bot.core.use_cases.queries.list_channel_topics import ListChannelTopics
from bot.core.use_cases.queries.list_my_topics import ListMyTopics
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    CHANNEL_ID,
    ELSEWHERE_ADMIN_CHANNEL_ID,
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
    OTHER_MANAGER_ID,
    OTHER_MEMBER_ID,
    PHILOSOPHY,
    PLAIN_VOICE_CHANNEL_ID,
    PSYCHOLOGY,
    SAME_SUBJECT_CHANNEL_ID,
    STRANGER_ID,
    SUBJECTS,
    TEXT_CHANNEL_ID,
    add_topic,
)


def submit(platform, store, *, actor_id=MEMBER_ID, channel_id=CHANNEL_ID, text="Cats or dogs?"):
    use_case = SubmitTopic(platform=platform, topics=store, subjects=SUBJECTS)
    return asyncio.run(use_case.execute(SubmitTopicRequest(actor_id=actor_id, channel_id=channel_id, text=text)))


def review(platform, store, topic_id, verdict=Verdict.APPROVE, *, actor_id=MANAGER_ID, admin_channel_ids=ADMIN_CHANNEL_IDS):
    use_case = ReviewTopic(platform=platform, topics=store, admin_channel_ids=admin_channel_ids)
    asyncio.run(use_case.execute(ReviewTopicRequest(actor_id=actor_id, topic_id=topic_id, verdict=verdict)))


def list_channel(platform, store, *, actor_id=MANAGER_ID, channel_id=CHANNEL_ID, status=None):
    use_case = ListChannelTopics(platform=platform, reader=store, subjects=SUBJECTS, admin_channel_ids=ADMIN_CHANNEL_IDS)
    request = ListChannelTopicsRequest(actor_id=actor_id, channel_id=channel_id, status=status)
    return asyncio.run(use_case.execute(request))


def review_card(platform, store, topic_id, *, actor_id=MEMBER_ID, admin_channel_ids=ADMIN_CHANNEL_IDS):
    use_case = GetReviewCard(platform=platform, reader=store, admin_channel_ids=admin_channel_ids)
    return asyncio.run(use_case.execute(GetReviewCardRequest(actor_id=actor_id, topic_id=topic_id)))


def list_mine(store, *, actor_id=MEMBER_ID):
    return asyncio.run(ListMyTopics(reader=store).execute(ListMyTopicsRequest(actor_id=actor_id)))


def ids(topics):
    return [topic.topic_id for topic in topics]


# --- SubmitTopic --------------------------------------------------------------


def test_a_submitted_topic_waits_for_review(platform, store):
    topic_id = submit(platform, store, text="\n  Would you rather:\n- fly\n- be invisible \n")

    assert store.topics[topic_id] == Topic(
        topic_id=topic_id,
        guild_id=GUILD_ID,
        subject=PSYCHOLOGY,
        text="Would you rather:\n- fly\n- be invisible",
        submitted_by=MEMBER_ID,
        status=TopicStatus.PENDING,
        reviewed_by=None,
    )


@pytest.mark.parametrize(
    ("channel_id", "subject", "guild_id"),
    [
        (SAME_SUBJECT_CHANNEL_ID, PSYCHOLOGY, GUILD_ID),
        (OTHER_CHANNEL_ID, PHILOSOPHY, GUILD_ID),
        (ELSEWHERE_CHANNEL_ID, PSYCHOLOGY, OTHER_GUILD_ID),
    ],
)
def test_a_topic_is_for_the_subject_of_its_channel_in_its_server(platform, store, channel_id, subject, guild_id):
    topic_id = submit(platform, store, channel_id=channel_id)
    assert (store.topics[topic_id].subject, store.topics[topic_id].guild_id) == (subject, guild_id)


@pytest.mark.parametrize(
    "channel_id", [PLAIN_VOICE_CHANNEL_ID, TEXT_CHANNEL_ID, LISTED_TEXT_CHANNEL_ID, GONE_CHANNEL_ID, 12345]
)
def test_submitting_to_a_channel_that_is_not_a_conversation_channel_is_refused(platform, store, channel_id):
    with pytest.raises(NotAConversationChannel):
        submit(platform, store, channel_id=channel_id)
    assert store.topics == {}


@pytest.mark.parametrize(("actor_id", "channel_id"), [(MEMBER_ID, HIDDEN_CHANNEL_ID), (STRANGER_ID, CHANNEL_ID)])
def test_submitting_to_a_channel_the_member_cannot_see_is_refused(platform, store, actor_id, channel_id):
    with pytest.raises(CannotViewChannel):
        submit(platform, store, actor_id=actor_id, channel_id=channel_id)
    assert store.topics == {}


@pytest.mark.parametrize("text", ["", "  \n ", "x" * 1001])
def test_a_blank_or_too_long_topic_is_refused(platform, store, text):
    with pytest.raises(InvalidTopic):
        submit(platform, store, text=text)
    assert store.topics == {}


# --- ReviewTopic --------------------------------------------------------------


@pytest.mark.parametrize("admin_id", [ADMIN_ID, MANAGER_ID])
@pytest.mark.parametrize(("verdict", "status"), [(Verdict.APPROVE, TopicStatus.APPROVED), (Verdict.REJECT, TopicStatus.REJECTED)])
def test_an_admin_reviews_a_topic(platform, store, admin_id, verdict, status):
    topic_id = submit(platform, store)

    review(platform, store, topic_id, verdict, actor_id=admin_id)

    assert (store.topics[topic_id].status, store.topics[topic_id].reviewed_by) == (status, admin_id)


@pytest.mark.parametrize("actor_id", [MEMBER_ID, OTHER_MEMBER_ID, OTHER_ADMIN_ID, OTHER_MANAGER_ID, STRANGER_ID])
def test_only_an_admin_of_the_topics_server_may_review_it(platform, store, actor_id):
    topic_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, topic_id, actor_id=actor_id)
    assert store.topics[topic_id].status is TopicStatus.PENDING


def test_an_admin_channel_everyone_can_see_makes_no_one_an_admin(platform, store):
    platform.channels[ADMIN_CHANNEL_ID] = replace(platform.channels[ADMIN_CHANNEL_ID], everyone_can_view=True)
    topic_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, topic_id, actor_id=ADMIN_ID)
    review(platform, store, topic_id, actor_id=MANAGER_ID)  # Manage Server still counts.


def test_without_an_admin_channel_only_members_who_manage_the_server_review(platform, store):
    topic_id = submit(platform, store)

    with pytest.raises(NotAnAdmin):
        review(platform, store, topic_id, actor_id=ADMIN_ID, admin_channel_ids=frozenset())
    review(platform, store, topic_id, actor_id=MANAGER_ID, admin_channel_ids=frozenset())


def test_the_topics_server_decides_even_if_its_subjects_channels_are_gone(platform, store):
    topic_id = submit(platform, store)
    del platform.channels[CHANNEL_ID], platform.channels[SAME_SUBJECT_CHANNEL_ID]

    review(platform, store, topic_id, actor_id=ADMIN_ID)

    assert store.topics[topic_id].status is TopicStatus.APPROVED


def test_reviewing_an_unknown_topic_is_refused(platform, store):
    with pytest.raises(TopicNotFound):
        review(platform, store, 404)


def test_a_review_is_final(platform, store):
    topic_id = submit(platform, store)
    review(platform, store, topic_id, Verdict.REJECT)

    with pytest.raises(TopicNotPending) as raised:
        review(platform, store, topic_id, Verdict.APPROVE, actor_id=ADMIN_ID)
    assert raised.value.status is TopicStatus.REJECTED


def test_of_two_admins_reviewing_at_once_the_first_wins(platform, store):
    topic_id = submit(platform, store)

    def another_admin_rejects_first(topic):
        store.topics[topic_id] = replace(store.topics[topic_id], status=TopicStatus.REJECTED, reviewed_by=ADMIN_ID)

    store.before_save_review = another_admin_rejects_first

    with pytest.raises(TopicNotPending) as raised:
        review(platform, store, topic_id, Verdict.APPROVE)
    assert raised.value.status is TopicStatus.REJECTED
    assert store.topics[topic_id].reviewed_by == ADMIN_ID


# --- GetReviewCard ------------------------------------------------------------


@pytest.mark.parametrize("actor_id", [MEMBER_ID, ADMIN_ID, MANAGER_ID])
def test_the_review_card_is_for_the_submitter_and_the_admins(platform, store, actor_id):
    topic_id = submit(platform, store)

    card = review_card(platform, store, topic_id, actor_id=actor_id)

    assert (card.topic.topic_id, card.topic.status, card.admin_channel_id) == (
        topic_id,
        TopicStatus.PENDING,
        ADMIN_CHANNEL_ID,
    )


@pytest.mark.parametrize("actor_id", [OTHER_MEMBER_ID, OTHER_ADMIN_ID, STRANGER_ID])
def test_anyone_else_is_told_there_is_no_such_topic(platform, store, actor_id):
    topic_id = submit(platform, store)

    with pytest.raises(TopicNotFound):
        review_card(platform, store, topic_id, actor_id=actor_id)
    with pytest.raises(TopicNotFound):
        review_card(platform, store, 404)


def test_the_review_card_goes_to_the_admin_channel_of_the_topics_server(platform, store):
    topic_id = submit(platform, store, channel_id=ELSEWHERE_CHANNEL_ID)

    assert review_card(platform, store, topic_id).admin_channel_id == ELSEWHERE_ADMIN_CHANNEL_ID


def test_a_server_without_a_usable_admin_channel_gets_no_review_card(platform, store):
    topic_id = submit(platform, store)
    platform.channels[ADMIN_CHANNEL_ID] = replace(platform.channels[ADMIN_CHANNEL_ID], everyone_can_view=True)

    assert review_card(platform, store, topic_id).admin_channel_id is None
    assert review_card(platform, store, topic_id, admin_channel_ids=frozenset()).admin_channel_id is None


def test_a_voice_channel_cannot_be_an_admin_channel(platform, store):
    topic_id = submit(platform, store)

    card = review_card(platform, store, topic_id, admin_channel_ids=frozenset({OTHER_CHANNEL_ID, HIDDEN_CHANNEL_ID}))

    assert card.admin_channel_id is None


# --- ListChannelTopics and ListMyTopics ---------------------------------------


def test_an_admin_lists_the_topics_of_a_channels_subject_by_status(platform, store):
    pending = add_topic(store, status=TopicStatus.PENDING)
    approved = add_topic(store)
    add_topic(store, subject=PHILOSOPHY, status=TopicStatus.PENDING)
    add_topic(store, guild_id=OTHER_GUILD_ID, status=TopicStatus.PENDING)

    assert ids(list_channel(platform, store)) == [pending, approved]
    assert ids(list_channel(platform, store, channel_id=SAME_SUBJECT_CHANNEL_ID)) == [pending, approved]
    assert ids(list_channel(platform, store, status=TopicStatus.PENDING, actor_id=ADMIN_ID)) == [pending]


def test_a_member_who_is_not_an_admin_cannot_list_a_channels_topics(platform, store):
    with pytest.raises(NotAnAdmin):
        list_channel(platform, store, actor_id=MEMBER_ID)


def test_listing_a_channel_that_is_not_a_conversation_channel_is_refused(platform, store):
    with pytest.raises(NotAConversationChannel):
        list_channel(platform, store, channel_id=TEXT_CHANNEL_ID)


def test_a_member_lists_the_topics_they_submitted_of_every_subject(platform, store):
    mine = submit(platform, store)
    submit(platform, store, actor_id=OTHER_MEMBER_ID)
    mine_on_philosophy = submit(platform, store, channel_id=OTHER_CHANNEL_ID)
    mine_elsewhere = submit(platform, store, channel_id=ELSEWHERE_CHANNEL_ID)

    assert ids(list_mine(store)) == [mine, mine_on_philosophy, mine_elsewhere]
