"""Adds the topics in a JSON file to the database, already approved, so /sparkconversation can pick them at once.

    uv run python -m scripts.seed_topics                                  # every subject in SUBJECTS the file has
    uv run python -m scripts.seed_topics --subject Psychology             # only the subjects named
    uv run python -m scripts.seed_topics other.json
    uv run python -m scripts.seed_topics --guild-id 789 --author-id 456   # without asking Discord
    uv run python -m scripts.seed_topics --profile dev

This is an operator's tool and, like main.py, a composition root of its own. It
writes through the write side's repository rather than the use cases, because
no member's permission is involved, and approves each topic with the domain's
own rule (Topic.review). The topics are recorded as submitted and approved by
the bot itself (its Discord user ID) unless --author-id says otherwise.

The file groups topics by subject. Each group is added to the subject of the
same name in SUBJECTS (ignoring case), in the server of each of that subject's
channels, which Discord is asked for with DISCORD_TOKEN unless --guild-id is
given. A group whose subject SUBJECTS doesn't list is left out, and the script
says so. --subject adds only the subjects named. A topic its subject already
has in a server (pending, approved or rejected) is skipped, so running the
script again adds only the new ones.

The settings come from .env, or from .env.<profile> with --profile, as for
main.py.

The file is a list of groups: {"subject": "...", "topics": ["...", ...]}.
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
from bot.core.domain.subject import Subjects
from bot.core.domain.topic import TOPIC_MAX_LENGTH, NewTopic, Verdict, clean_text
from main import check_separate, default_database_path, env_file, parse_subjects, read_env

DEFAULT_FILE = Path(__file__).with_name("topics.json")
DISCORD_API = "https://discord.com/api/v10"
VOICE_CHANNEL_TYPE = 2  # Discord's channel type for a guild voice channel


class SeedError(Exception):
    """A problem the person running the script has to fix. main() prints it and stops."""


@dataclass(frozen=True)
class SeedGroup:
    subject: str
    topics: tuple[str, ...]


@dataclass(frozen=True)
class SeedTarget:
    """A group's topics, to add to its subject in one server."""

    subject: str
    guild_id: int
    topics: tuple[str, ...]


def load_seed_file(path: Path) -> list[SeedGroup]:
    """Read and check the file. Topics are cleaned as if they had been submitted."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SeedError(f"Could not read {path}: {error}") from None

    groups = []
    for entry in entries:
        subject = entry["subject"]
        topics = []
        for raw in entry["topics"]:
            try:
                topics.append(clean_text(raw))
            except DomainError:
                raise SeedError(f"{subject}: {raw!r} must be 1 to {TOPIC_MAX_LENGTH} characters long.") from None
        if len(set(topics)) != len(topics):
            raise SeedError(f"{subject}: two topics are the same.")
        groups.append(SeedGroup(subject=subject, topics=tuple(topics)))
    return groups


def choose_groups(
    groups: list[SeedGroup], subjects: Subjects, only: list[str] | None = None
) -> tuple[list[SeedGroup], list[str]]:
    """The groups to add, each named as its subject is in SUBJECTS, and the file's subjects left out.

    Names are matched ignoring case. With only, just those subjects are added,
    and each must be both in the file and in SUBJECTS.
    """
    in_file = {group.subject.casefold(): group for group in groups}
    if only is not None:
        chosen = []
        for name in only:
            group = in_file.get(name.casefold())
            if group is None:
                listed = ", ".join(group.subject for group in groups)
                raise SeedError(f"The file has no topics about {name!r}. Its subjects are: {listed}.")
            subject = subjects.find(name)
            if subject is None:
                raise SeedError(f"{group.subject!r} is not a subject in SUBJECTS: {', '.join(subjects.names)}.")
            chosen.append(SeedGroup(subject=subject, topics=group.topics))
        return chosen, []

    chosen, left_out = [], []
    for group in groups:
        subject = subjects.find(group.subject)
        if subject is None:
            left_out.append(group.subject)
        else:
            chosen.append(SeedGroup(subject=subject, topics=group.topics))
    if not chosen:
        raise SeedError(
            f"None of the file's subjects ({', '.join(left_out)}) is in SUBJECTS ({', '.join(subjects.names)}). "
            "Name a subject the same in both."
        )
    return chosen, left_out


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


def targets_for(groups: list[SeedGroup], subjects: Subjects, guild_of: dict[int, int]) -> list[SeedTarget]:
    """Each group once for each server its subject has channels in."""
    return [
        SeedTarget(subject=group.subject, guild_id=guild_id, topics=group.topics)
        for group in groups
        for guild_id in sorted({guild_of[channel_id] for channel_id in subjects.channels_of(group.subject)})
    ]


async def seed(database_path: Path, targets: list[SeedTarget], *, author_id: int) -> list[int]:
    """Add the topics each subject does not have yet in its server, approved. Return how many were added, target by target."""
    database = await Database.open(database_path)  # Creates the tables if they don't exist yet.
    try:
        reader = await SqliteTopicReader.open(database_path)
        try:
            topics = SqlAlchemyTopicRepository(database.sessions)
            added = []
            for target in targets:
                existing = {
                    topic.text
                    for topic in await reader.list_for_subject(guild_id=target.guild_id, subject=target.subject)
                }
                added.append(0)
                for text in target.topics:
                    if text in existing:
                        continue
                    topic_id = await topics.add(
                        NewTopic(guild_id=target.guild_id, subject=target.subject, text=text, submitted_by=author_id)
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
        description="Add the topics in a JSON file to the database, already approved, for the subjects in SUBJECTS.",
    )
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE, help="default: scripts/topics.json")
    parser.add_argument("--profile", help="read the settings in .env.PROFILE instead of .env, such as dev")
    parser.add_argument(
        "--subject",
        action="append",
        metavar="SUBJECT",
        help="add only this subject's topics; repeat for each subject (default: every subject in SUBJECTS)",
    )
    parser.add_argument("--guild-id", type=int, help="the server of every subject, instead of asking Discord")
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
        try:
            subjects = parse_subjects(settings.get("SUBJECTS", ""))
        except ValueError as error:
            raise SeedError(
                f"The topics go to the subjects in SUBJECTS, in {settings_file}: {error} See docs/Configure.md."
            ) from None
        groups, left_out = choose_groups(load_seed_file(args.file), subjects, args.subject)
        channel_ids = [channel_id for group in groups for channel_id in subjects.channels_of(group.subject)]
        guild_of, author_id = asyncio.run(
            resolve_ids(
                channel_ids, token=token, guild_id=args.guild_id, author_id=args.author_id, settings_file=settings_file
            )
        )
        targets = targets_for(groups, subjects, guild_of)
        added = asyncio.run(seed(database_path, targets, author_id=author_id))
    except SeedError as error:
        raise SystemExit(str(error)) from None

    for target, new in zip(targets, added, strict=True):
        print(
            f"{target.subject}: added {new} topic(s) in server {target.guild_id}; "
            f"{len(target.topics) - new} were already there."
        )
    for subject in left_out:
        print(f"{subject}: left out, because it is not a subject in SUBJECTS in {settings_file}.")
    print(f"Database: {database_path.resolve()}")


if __name__ == "__main__":
    main()
