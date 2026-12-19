"""Adds the topics in a JSON file to the database, already approved, so /sparkconversation can pick them at once.

    uv run python -m scripts.seed_topics --channel Icebreakers=123456789012345678
    uv run python -m scripts.seed_topics --channel Icebreakers=123 --channel "Deep talk"=456
    uv run python -m scripts.seed_topics other.json --channel General=123
    uv run python -m scripts.seed_topics --channel Icebreakers=123 --guild-id 789 --author-id 456   # without asking Discord
    uv run python -m scripts.seed_topics --profile dev --channel Icebreakers=123

This is an operator's tool and, like main.py, a composition root of its own. It
writes through the write side's repository rather than the use cases, because
no member's permission is involved, and approves each topic with the domain's
own rule (Topic.review). The topics are recorded as submitted and approved by
the bot itself (its Discord user ID) unless --author-id says otherwise. Each
channel's server is looked up in Discord with DISCORD_TOKEN, unless --guild-id
is given.

The file groups topics under labels, such as "Icebreakers". --channel
LABEL=CHANNEL_ID adds a label's topics to a voice channel; only the labels
named are added, and several labels may go to the same channel. A topic its
channel already has (pending, approved or rejected) is skipped, so running the
script again adds only the new ones.

The settings come from .env, or from .env.<profile> with --profile, as for
main.py.

The file is a list of groups: {"label": "...", "topics": ["...", ...]}.
"""

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

import httpx

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.topic_repository import SqlAlchemyTopicRepository
from bot.adapters.driven.sqlite.topic_reader import SqliteTopicReader
from bot.core.domain.errors import DomainError
from bot.core.domain.topic import TOPIC_MAX_LENGTH, NewTopic, Verdict, clean_text
from main import check_separate, default_database_path, env_file, parse_channel_ids, read_env

DEFAULT_FILE = Path(__file__).with_name("topics.json")
DISCORD_API = "https://discord.com/api/v10"
VOICE_CHANNEL_TYPE = 2  # Discord's channel type for a guild voice channel


class SeedError(Exception):
    """A problem the person running the script has to fix. main() prints it and stops."""


@dataclass(frozen=True)
class SeedGroup:
    label: str
    topics: tuple[str, ...]


@dataclass(frozen=True)
class SeedChannel:
    channel_id: int
    label: str
    topics: tuple[str, ...]


def load_seed_file(path: Path) -> list[SeedGroup]:
    """Read and check the file. Topics are cleaned as if they had been submitted."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SeedError(f"Could not read {path}: {error}") from None

    groups = []
    for entry in entries:
        label = entry["label"]
        topics = []
        for raw in entry["topics"]:
            try:
                topics.append(clean_text(raw))
            except DomainError:
                raise SeedError(f"{label}: {raw!r} must be 1 to {TOPIC_MAX_LENGTH} characters long.") from None
        if len(set(topics)) != len(topics):
            raise SeedError(f"{label}: two topics are the same.")
        groups.append(SeedGroup(label=label, topics=tuple(topics)))
    return groups


def parse_channel_option(raw: str) -> tuple[str, int]:
    """Parse --channel LABEL=CHANNEL_ID."""
    label, equals, channel_id = raw.partition("=")
    if not equals or not label.strip() or not channel_id.strip().isdecimal():
        raise argparse.ArgumentTypeError(
            f"expected LABEL=CHANNEL_ID, such as Icebreakers=123456789012345678, not {raw!r}"
        )
    return label.strip(), int(channel_id)


def assign_channels(groups: list[SeedGroup], targets: list[tuple[str, int]]) -> list[SeedChannel]:
    """The groups whose labels are given, each with the voice channel given for it.

    Labels are matched ignoring case. Several labels may name the same channel.
    """
    by_label = {group.label.casefold(): group for group in groups}
    channels = []
    for label, channel_id in targets:
        group = by_label.get(label.casefold())
        if group is None:
            labels = ", ".join(group.label for group in groups)
            raise SeedError(f"The file has no topics labelled {label!r}. Its labels are: {labels}.")
        channels.append(SeedChannel(channel_id=channel_id, label=group.label, topics=group.topics))
    return channels


async def look_up_in_discord(http: httpx.AsyncClient, token: str, channel_ids: list[int]) -> tuple[dict[int, int], int]:
    """Return each channel's server ID, and the bot's own user ID, as Discord knows them."""
    headers = {"Authorization": f"Bot {token}"}
    me = await http.get(f"{DISCORD_API}/users/@me", headers=headers)
    if me.status_code == httpx.codes.UNAUTHORIZED:
        raise SeedError("Discord refused the token in DISCORD_TOKEN.")
    me.raise_for_status()

    guild_of = {}
    for channel_id in channel_ids:
        response = await http.get(f"{DISCORD_API}/channels/{channel_id}", headers=headers)
        if response.status_code in (httpx.codes.FORBIDDEN, httpx.codes.NOT_FOUND):
            raise SeedError(f"The bot can't see channel {channel_id}. Check the ID, and that the bot is in its server.")
        response.raise_for_status()
        channel = response.json()
        if channel.get("guild_id") is None:
            raise SeedError(f"Channel {channel_id} is not a channel in a server.")
        if channel.get("type") != VOICE_CHANNEL_TYPE:
            raise SeedError(f"Channel {channel_id} ({channel.get('name')!r}) is not a voice channel.")
        guild_of[channel_id] = int(channel["guild_id"])
    return guild_of, int(me.json()["id"])


async def resolve_ids(
    channel_ids: list[int],
    *,
    token: str,
    guild_id: int | None,
    author_id: int | None,
    http: httpx.AsyncClient | None = None,
    settings_file: str = ".env",
) -> tuple[dict[int, int], int]:
    """Each channel's server ID and the author's ID: from the options, or else from Discord."""
    if guild_id is not None and author_id is not None:
        return {channel_id: guild_id for channel_id in channel_ids}, author_id
    if not token:
        raise SeedError(
            "DISCORD_TOKEN is not set, so the channels' server can't be looked up. "
            f"Add the bot's token to {settings_file}, or pass both --guild-id and --author-id."
        )
    client = http if http is not None else httpx.AsyncClient(timeout=10.0)
    try:
        guild_of, bot_id = await look_up_in_discord(client, token, list(dict.fromkeys(channel_ids)))
    except httpx.HTTPError as error:
        raise SeedError(f"Could not ask Discord: {error}") from None
    finally:
        if http is None:
            await client.aclose()
    if guild_id is not None:
        guild_of = {channel_id: guild_id for channel_id in channel_ids}
    return guild_of, author_id if author_id is not None else bot_id


async def seed(
    database_path: Path, channels: list[SeedChannel], *, guild_of: dict[int, int], author_id: int
) -> list[int]:
    """Add each channel's topics that it does not have yet, approved. Return how many were added, channel by channel."""
    database = await Database.open(database_path)  # Creates the tables if they don't exist yet.
    try:
        reader = await SqliteTopicReader.open(database_path)
        try:
            topics = SqlAlchemyTopicRepository(database.sessions)
            added = []
            for channel in channels:
                existing = {topic.text for topic in await reader.list_for_channel(channel.channel_id)}
                added.append(0)
                for text in channel.topics:
                    if text in existing:
                        continue
                    topic_id = await topics.add(
                        NewTopic(
                            guild_id=guild_of[channel.channel_id],
                            channel_id=channel.channel_id,
                            text=text,
                            submitted_by=author_id,
                        )
                    )
                    pending = await topics.get(topic_id)
                    assert pending is not None
                    await topics.save_review(pending.review(Verdict.APPROVE, author_id))
                    existing.add(text)
                    added[-1] += 1
            return added
        finally:
            await reader.close()
    finally:
        await database.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed_topics",
        description="Add the topics in a JSON file to the database, already approved.",
    )
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE, help="default: scripts/topics.json")
    parser.add_argument("--profile", help="read the settings in .env.PROFILE instead of .env, such as dev")
    parser.add_argument(
        "--channel",
        type=parse_channel_option,
        action="append",
        required=True,
        metavar="LABEL=CHANNEL_ID",
        help="add the topics labelled LABEL to this voice channel; repeat for each label to add",
    )
    parser.add_argument("--guild-id", type=int, help="the server of every channel named, instead of asking Discord")
    parser.add_argument(
        "--author-id", type=int, help="the Discord user ID to record as submitter and approver, instead of the bot's"
    )
    args = parser.parse_args(argv)

    settings = read_env(args.profile)
    settings_file = env_file(args.profile).name
    token = settings.get("DISCORD_TOKEN", "").strip()
    database_path = Path(settings.get("DATABASE_PATH", "").strip() or default_database_path(args.profile))
    if args.profile is not None:
        check_separate(args.profile, database_path=database_path)
    try:
        channels = assign_channels(load_seed_file(args.file), args.channel)
        guild_of, author_id = asyncio.run(
            resolve_ids(
                [channel.channel_id for channel in channels],
                token=token,
                guild_id=args.guild_id,
                author_id=args.author_id,
                settings_file=settings_file,
            )
        )
        added = asyncio.run(seed(database_path, channels, guild_of=guild_of, author_id=author_id))
    except SeedError as error:
        raise SystemExit(str(error)) from None

    for channel, new in zip(channels, added, strict=True):
        print(
            f"{channel.label}: added {new} topic(s) to channel {channel.channel_id}; "
            f"{len(channel.topics) - new} were already there."
        )
    print(f"Database: {database_path.resolve()}")

    try:
        conversation_channel_ids = parse_channel_ids(settings.get("CONVERSATION_CHANNEL_IDS", ""))
    except ValueError:
        conversation_channel_ids = frozenset()
    for channel_id in dict.fromkeys(channel.channel_id for channel in channels):
        if channel_id not in conversation_channel_ids:
            print(
                f"Note: channel {channel_id} is not in CONVERSATION_CHANNEL_IDS, so /sparkconversation "
                f"won't work there until you add it to {settings_file} and restart the bot."
            )


if __name__ == "__main__":
    main()
