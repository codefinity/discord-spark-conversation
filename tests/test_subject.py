"""Subjects: a subject has one or many voice channels, and a channel has one subject."""

import pytest

from bot.core.domain.subject import SUBJECT_MAX_LENGTH, Subjects, clean_subject

SUBJECTS = Subjects({"Psychology": [10, 11], "Philosophy": [20], "Would you rather": [30]})


def test_a_subject_may_have_many_channels():
    assert SUBJECTS.channels_of("Psychology") == [10, 11]
    assert SUBJECTS.channels_of("Philosophy") == [20]
    assert SUBJECTS.channel_ids == {10, 11, 20, 30}


def test_each_channel_has_its_subject():
    assert [SUBJECTS.subject_of(channel_id) for channel_id in (10, 11, 20, 99)] == [
        "Psychology",
        "Psychology",
        "Philosophy",
        None,
    ]


def test_names_keep_their_order_and_are_found_ignoring_case_and_spaces():
    assert SUBJECTS.names == ["Psychology", "Philosophy", "Would you rather"]
    assert SUBJECTS.find(" would  YOU rather ") == "Would you rather"
    assert SUBJECTS.find("Astronomy") is None


def test_a_subject_that_is_not_listed_has_no_channels():
    # Topics keep their subject's name, so a renamed subject's topics have no channel.
    assert SUBJECTS.channels_of("psychology") == []


def test_a_name_loses_extra_spaces():
    assert clean_subject("  Deep \t talk ") == "Deep talk"
    assert Subjects([("  Deep   talk ", [1])]).names == ["Deep talk"]


@pytest.mark.parametrize(
    ("subjects", "message"),
    [
        ([("Psychology", [1]), ("psychology", [2])], "'psychology' is listed twice"),
        ([("Psychology", [1]), ("Philosophy", [1])], "Channel 1 is in two subjects, 'Psychology' and 'Philosophy'"),
        ([("Psychology", [])], "'Psychology' has no channels"),
        ([("  ", [1])], "must be 1 to 100 characters"),
        ([("x" * (SUBJECT_MAX_LENGTH + 1), [1])], "must be 1 to 100 characters"),
    ],
)
def test_refuses_subjects_that_break_the_rules(subjects, message):
    with pytest.raises(ValueError, match=message):
        Subjects(subjects)


def test_a_channel_listed_twice_for_one_subject_is_fine():
    assert Subjects([("Psychology", [1, 1])]).channels_of("Psychology") == [1]
