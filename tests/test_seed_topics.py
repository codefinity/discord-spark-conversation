"""The seed script: the shipped topics, choosing them by subject, adding them approved, and looking up IDs in Discord."""

import asyncio
import json

import httpx
import pytest

from bot.adapters.driven.sqlite.topic_reader import SqliteTopicReader
from bot.core.domain.subject import Subjects
from bot.core.domain.topic import TopicStatus
from scripts.seed_topics import (
    DEFAULT_FILE,
    SeedError,
    SeedGroup,
    SeedTarget,
    choose_groups,
    load_seed_file,
    resolve_ids,
    seed,
    targets_for,
)

LOUNGE_ID = 1583410980711305226
CALM_ID = 1583410980711305227
STAGE_ID = 1583411250690523136
GUILD_ID = 1234567890123456789
OTHER_GUILD_ID = 1234567890123456780
BOT_ID = 1111111111111111111

SUBJECTS = Subjects({"Psychology": [LOUNGE_ID, CALM_ID], "public speaking": [STAGE_ID]})


def read_subject(path, subject, guild_id=GUILD_ID):
    async def run():
        reader = await SqliteTopicReader.open(path)
        try:
            return await reader.list_for_subject(guild_id=guild_id, subject=subject)
        finally:
            await reader.close()

    return asyncio.run(run())


def test_the_shipped_file_has_ten_valid_topics_for_each_subject():
    groups = load_seed_file(DEFAULT_FILE)

    assert [(group.subject, len(group.topics)) for group in groups] == [
        ("Psychology", 10),
        ("Philosophy", 10),
        ("Public Speaking", 10),
    ]
    assert "How do you deal with sadness?" in groups[0].topics


def test_every_subject_in_subjects_that_the_file_has_is_chosen_named_as_in_subjects():
    groups, left_out = choose_groups(load_seed_file(DEFAULT_FILE), SUBJECTS)

    assert [(group.subject, len(group.topics)) for group in groups] == [("Psychology", 10), ("public speaking", 10)]
    assert left_out == ["Philosophy"]


def test_only_the_subjects_named_are_chosen_ignoring_case():
    groups, left_out = choose_groups(load_seed_file(DEFAULT_FILE), SUBJECTS, ["PUBLIC SPEAKING"])

    assert ([group.subject for group in groups], left_out) == (["public speaking"], [])


@pytest.mark.parametrize(
    ("only", "message"),
    [
        (["Music"], "The file has no topics about 'Music'. Its subjects are: Psychology, Philosophy"),
        (["Philosophy"], "'Philosophy' is not a subject in SUBJECTS: Psychology, public speaking"),
    ],
)
def test_a_subject_named_must_be_in_the_file_and_in_subjects(only, message):
    with pytest.raises(SeedError, match=message):
        choose_groups(load_seed_file(DEFAULT_FILE), SUBJECTS, only)


def test_a_file_without_any_subject_in_subjects_is_refused():
    with pytest.raises(SeedError, match="None of the file's subjects"):
        choose_groups(load_seed_file(DEFAULT_FILE), Subjects({"Astronomy": [LOUNGE_ID]}))


def test_a_subject_with_channels_in_two_servers_is_seeded_in_each():
    group = SeedGroup(subject="Psychology", topics=("Why?",))
    guild_of = {LOUNGE_ID: GUILD_ID, CALM_ID: OTHER_GUILD_ID}

    assert targets_for([group], SUBJECTS, guild_of) == [
        SeedTarget(subject="Psychology", guild_id=OTHER_GUILD_ID, topics=("Why?",)),
        SeedTarget(subject="Psychology", guild_id=GUILD_ID, topics=("Why?",)),
    ]


def test_seeding_adds_approved_topics_once(tmp_path):
    path = tmp_path / "bot.db"
    groups, _ = choose_groups(load_seed_file(DEFAULT_FILE), SUBJECTS)
    targets = targets_for(groups, SUBJECTS, {LOUNGE_ID: GUILD_ID, CALM_ID: GUILD_ID, STAGE_ID: GUILD_ID})

    first = asyncio.run(seed(path, targets, author_id=BOT_ID))
    again = asyncio.run(seed(path, targets, author_id=BOT_ID))

    assert (first, again) == ([10, 10], [0, 0])
    topics = read_subject(path, "Psychology")
    assert len(topics) == 10
    assert {(t.status, t.submitted_by, t.reviewed_by, t.guild_id) for t in topics} == {
        (TopicStatus.APPROVED, BOT_ID, BOT_ID, GUILD_ID)
    }
    assert len(read_subject(path, "public speaking")) == 10


def test_a_file_with_a_blank_or_repeated_topic_is_refused(tmp_path):
    for topics, message in [([" "], "must be 1 to 1000"), (["Same?", " Same? "], "two topics are the same")]:
        path = tmp_path / "topics.json"
        path.write_text(json.dumps([{"subject": "Mine", "topics": topics}]), encoding="utf-8")
        with pytest.raises(SeedError, match=message):
            load_seed_file(path)


def discord_api(channels: dict[int, dict], *, me_status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bot token"
        if request.url.path.endswith("/users/@me"):
            return httpx.Response(me_status, json={"id": str(BOT_ID)})
        channel_id = int(request.url.path.rsplit("/", 1)[1])
        if channel_id not in channels:
            return httpx.Response(404)
        return httpx.Response(200, json=channels[channel_id])

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def resolve(channel_ids, http, **options):
    return asyncio.run(
        resolve_ids(channel_ids, token="token", guild_id=options.get("guild_id"), author_id=options.get("author_id"), http=http)
    )


def test_discord_says_each_channels_server_and_who_the_bot_is():
    http = discord_api({LOUNGE_ID: {"guild_id": str(GUILD_ID), "type": 2, "name": "Lounge"}})

    assert resolve([LOUNGE_ID], http) == ({LOUNGE_ID: GUILD_ID}, BOT_ID)


@pytest.mark.parametrize(
    ("channels", "message"),
    [
        ({}, "can't see channel"),
        ({LOUNGE_ID: {"guild_id": str(GUILD_ID), "type": 0, "name": "general"}}, "'general'\\) is not a voice channel"),
        ({LOUNGE_ID: {"type": 1}}, "not a channel in a server"),
    ],
)
def test_a_channel_that_is_not_a_voice_channel_of_a_server_is_refused(channels, message):
    with pytest.raises(SeedError, match=message):
        resolve([LOUNGE_ID], discord_api(channels))


def test_a_refused_token_is_explained():
    with pytest.raises(SeedError, match="Discord refused the token"):
        resolve([LOUNGE_ID], discord_api({}, me_status=401))


def test_ids_given_as_options_need_no_discord():
    assert asyncio.run(resolve_ids([LOUNGE_ID], token="", guild_id=GUILD_ID, author_id=5)) == ({LOUNGE_ID: GUILD_ID}, 5)
    with pytest.raises(SeedError, match="DISCORD_TOKEN is not set"):
        asyncio.run(resolve_ids([LOUNGE_ID], token="", guild_id=GUILD_ID, author_id=None))
