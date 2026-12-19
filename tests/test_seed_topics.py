"""The seed script: the shipped topics, adding them approved, and looking up IDs in Discord."""

import argparse
import asyncio
import json

import httpx
import pytest

from bot.adapters.driven.sqlite.topic_reader import SqliteTopicReader
from bot.core.domain.topic import TopicStatus
from scripts.seed_topics import (
    DEFAULT_FILE,
    SeedError,
    assign_channels,
    load_seed_file,
    parse_channel_option,
    resolve_ids,
    seed,
)

LOUNGE_ID = 1583410980711305226
GAMES_ID = 1583411250690523136
GUILD_ID = 1234567890123456789
BOT_ID = 1111111111111111111


def read_channel(path, channel_id):
    async def run():
        reader = await SqliteTopicReader.open(path)
        try:
            return await reader.list_for_channel(channel_id)
        finally:
            await reader.close()

    return asyncio.run(run())


def test_the_shipped_file_has_ten_valid_topics_for_each_label():
    groups = load_seed_file(DEFAULT_FILE)

    assert [(group.label, len(group.topics)) for group in groups] == [
        ("Icebreakers", 10),
        ("Deep talk", 10),
        ("Would you rather", 10),
    ]


def test_labels_are_assigned_to_channels_ignoring_case():
    groups = load_seed_file(DEFAULT_FILE)

    channels = assign_channels(groups, [("icebreakers", LOUNGE_ID), ("Would You Rather", LOUNGE_ID), ("Deep talk", GAMES_ID)])

    assert [(c.label, c.channel_id, len(c.topics)) for c in channels] == [
        ("Icebreakers", LOUNGE_ID, 10),
        ("Would you rather", LOUNGE_ID, 10),
        ("Deep talk", GAMES_ID, 10),
    ]


def test_an_unknown_label_is_refused():
    with pytest.raises(SeedError, match="no topics labelled 'Music'. Its labels are: Icebreakers, Deep talk"):
        assign_channels(load_seed_file(DEFAULT_FILE), [("Music", LOUNGE_ID)])


@pytest.mark.parametrize("raw", ["Icebreakers", "=123", "Icebreakers=abc", "Icebreakers="])
def test_a_channel_option_needs_a_label_and_an_id(raw):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_channel_option(raw)


def test_a_channel_option_may_have_spaces_in_its_label():
    assert parse_channel_option(" Deep talk =123") == ("Deep talk", 123)


def test_seeding_adds_approved_topics_once(tmp_path):
    path = tmp_path / "bot.db"
    channels = assign_channels(load_seed_file(DEFAULT_FILE), [("Icebreakers", LOUNGE_ID), ("Deep talk", LOUNGE_ID)])
    guild_of = {LOUNGE_ID: GUILD_ID}

    first = asyncio.run(seed(path, channels, guild_of=guild_of, author_id=BOT_ID))
    again = asyncio.run(seed(path, channels, guild_of=guild_of, author_id=BOT_ID))

    assert (first, again) == ([10, 10], [0, 0])
    topics = read_channel(path, LOUNGE_ID)
    assert len(topics) == 20
    assert {(t.status, t.submitted_by, t.reviewed_by, t.guild_id) for t in topics} == {
        (TopicStatus.APPROVED, BOT_ID, BOT_ID, GUILD_ID)
    }


def test_a_file_with_a_blank_or_repeated_topic_is_refused(tmp_path):
    for topics, message in [([" "], "must be 1 to 1000"), (["Same?", " Same? "], "two topics are the same")]:
        path = tmp_path / "topics.json"
        path.write_text(json.dumps([{"label": "Mine", "topics": topics}]), encoding="utf-8")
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
