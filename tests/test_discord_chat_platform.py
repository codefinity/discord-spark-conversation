"""The ChatPlatform adapter over discord.py's objects, faked: which channels count, and what members may do."""

import asyncio
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChannelKind, MemberAccess

GUILD_ID = 1
VOICE_ID, TEXT_ID, STAGE_ID, PRIVATE_ID = 10, 20, 30, 40
MEMBER_ID, MANAGER_ID, NEWCOMER_ID, STRANGER_ID = 100, 900, 300, 999


class Member:
    def __init__(self, member_id: int, *, manage_guild: bool = False) -> None:
        self.id = member_id
        self.guild_permissions = discord.Permissions(manage_guild=manage_guild)


class Seen:
    """permissions_for() for a channel: View Channel for everyone, or for the members named."""

    def __init__(self, *, viewers: set[int] | None = None) -> None:
        self.viewers = viewers

    def permissions_for(self, obj):
        if self.viewers is None:
            return discord.Permissions(view_channel=True)
        return discord.Permissions(view_channel=getattr(obj, "id", None) in self.viewers)


class FakeVoice(Seen, discord.VoiceChannel):
    def __init__(self, channel_id, name, guild, **kwargs) -> None:
        Seen.__init__(self, **kwargs)
        self.id, self.name, self.guild = channel_id, name, guild


class FakeText(Seen, discord.TextChannel):
    def __init__(self, channel_id, name, guild, **kwargs) -> None:
        Seen.__init__(self, **kwargs)
        self.id, self.name, self.guild = channel_id, name, guild


class FakeStage(Seen, discord.StageChannel):
    def __init__(self, channel_id, name, guild, **kwargs) -> None:
        Seen.__init__(self, **kwargs)
        self.id, self.name, self.guild = channel_id, name, guild


class FakeGuild:
    def __init__(self) -> None:
        self.id = GUILD_ID
        self.default_role = SimpleNamespace(id=GUILD_ID)  # @everyone has the server's ID
        self.cached = {MEMBER_ID: Member(MEMBER_ID), MANAGER_ID: Member(MANAGER_ID, manage_guild=True)}
        self.fetchable = {NEWCOMER_ID: Member(NEWCOMER_ID)}  # not in the cache yet
        self.channels = {
            VOICE_ID: FakeVoice(VOICE_ID, "Lounge", self),
            TEXT_ID: FakeText(TEXT_ID, "general", self),
            STAGE_ID: FakeStage(STAGE_ID, "Town hall", self),
            PRIVATE_ID: FakeText(PRIVATE_ID, "admins", self, viewers={MANAGER_ID}),
        }

    def get_member(self, user_id):
        return self.cached.get(user_id)

    async def fetch_member(self, user_id):
        if user_id not in self.fetchable:
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Member")
        return self.fetchable[user_id]

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


class FakeClient:
    def __init__(self, guild: FakeGuild) -> None:
        self.guild = guild

    def get_channel(self, channel_id):
        return self.guild.get_channel(channel_id)

    def get_guild(self, guild_id):
        return self.guild if guild_id == self.guild.id else None


@pytest.fixture
def platform():
    return DiscordChatPlatform(FakeClient(FakeGuild()))


def test_voice_and_text_channels_are_known_by_their_kind(platform):
    assert asyncio.run(platform.get_channel(VOICE_ID)) == ChannelInfo(
        VOICE_ID, GUILD_ID, "Lounge", ChannelKind.VOICE, everyone_can_view=True
    )
    assert asyncio.run(platform.get_channel(TEXT_ID)).kind is ChannelKind.TEXT
    assert asyncio.run(platform.get_channel(PRIVATE_ID)).everyone_can_view is False


def test_other_channels_are_not_known(platform):
    assert asyncio.run(platform.get_channel(STAGE_ID)) is None
    assert asyncio.run(platform.get_channel(404)) is None


@pytest.mark.parametrize(
    ("user_id", "channel_id", "expected"),
    [
        (MEMBER_ID, VOICE_ID, MemberAccess(can_view_channel=True, can_manage_server=False)),
        (MEMBER_ID, PRIVATE_ID, MemberAccess(can_view_channel=False, can_manage_server=False)),
        (MANAGER_ID, PRIVATE_ID, MemberAccess(can_view_channel=True, can_manage_server=True)),
        (MEMBER_ID, STAGE_ID, MemberAccess(can_view_channel=False, can_manage_server=False)),
        (MANAGER_ID, 404, MemberAccess(can_view_channel=False, can_manage_server=True)),  # channel gone
        (MANAGER_ID, None, MemberAccess(can_view_channel=False, can_manage_server=True)),  # the server alone
        (MEMBER_ID, None, MemberAccess(can_view_channel=False, can_manage_server=False)),
        (NEWCOMER_ID, VOICE_ID, MemberAccess(can_view_channel=True, can_manage_server=False)),  # asked Discord
        (STRANGER_ID, VOICE_ID, NO_ACCESS),
    ],
)
def test_member_access(platform, user_id, channel_id, expected):
    assert asyncio.run(platform.member_access(guild_id=GUILD_ID, channel_id=channel_id, user_id=user_id)) == expected


def test_a_server_the_bot_is_not_in_gives_no_access(platform):
    assert asyncio.run(platform.member_access(guild_id=2, channel_id=VOICE_ID, user_id=MEMBER_ID)) == NO_ACCESS
