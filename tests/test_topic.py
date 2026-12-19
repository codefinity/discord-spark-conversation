"""The topic's rules: its text, and its review."""

import pytest

from bot.core.domain.errors import InvalidTopic, TopicNotPending
from bot.core.domain.topic import TOPIC_MAX_LENGTH, Topic, TopicStatus, Verdict, clean_text

PENDING = Topic(
    topic_id=1,
    guild_id=1,
    subject="Psychology",
    text="Why?",
    submitted_by=100,
    status=TopicStatus.PENDING,
    reviewed_by=None,
)


def test_a_topic_loses_surrounding_space_and_keeps_its_line_breaks():
    assert clean_text("\n  Would you rather:\n- fly\n- be invisible  \n") == "Would you rather:\n- fly\n- be invisible"


@pytest.mark.parametrize("raw", ["", "   ", "\n\t", "x" * (TOPIC_MAX_LENGTH + 1)])
def test_a_blank_or_too_long_topic_is_refused(raw):
    with pytest.raises(InvalidTopic):
        clean_text(raw)


def test_the_longest_topic_is_accepted():
    assert len(clean_text("x" * TOPIC_MAX_LENGTH)) == TOPIC_MAX_LENGTH


@pytest.mark.parametrize(("verdict", "status"), [(Verdict.APPROVE, TopicStatus.APPROVED), (Verdict.REJECT, TopicStatus.REJECTED)])
def test_a_review_records_the_verdict_and_the_reviewer(verdict, status):
    reviewed = PENDING.review(verdict, 900)

    assert (reviewed.status, reviewed.reviewed_by) == (status, 900)
    assert PENDING.status is TopicStatus.PENDING  # Topics are values: the original is unchanged.


def test_a_review_is_final():
    approved = PENDING.review(Verdict.APPROVE, 900)

    with pytest.raises(TopicNotPending) as raised:
        approved.review(Verdict.REJECT, 901)
    assert raised.value.status is TopicStatus.APPROVED
