"""Port for what the core needs to know from Discord: its channels, and what members may do there.

Discord owns channels, servers, members and permissions, so the core asks for
them each time instead of keeping a copy (see docs/Architecture.md).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum


class ChannelKind(StrEnum):
    TEXT = "text"
    """A text channel: where the admins review topics."""
    VOICE = "voice"
    """A voice channel: where members spark conversations, in its built-in chat."""


@dataclass(frozen=True)
class ChannelInfo:
    """A text or voice channel the bot can see."""

    channel_id: int
    guild_id: int
    name: str
    kind: ChannelKind
    everyone_can_view: bool
    """Every member of the server can see it (the @everyone role has View Channel)."""


@dataclass(frozen=True)
class MemberAccess:
    """What a user may do in one channel of a server."""

    can_view_channel: bool
    """The user is in the server and can see the channel."""
    can_manage_server: bool
    """The user has the Manage Server permission (or Administrator) in the server."""


NO_ACCESS = MemberAccess(can_view_channel=False, can_manage_server=False)


class ChatPlatform(ABC):
    @abstractmethod
    async def get_channel(self, channel_id: int) -> ChannelInfo | None:
        """Return the channel, or None if it is not a text or voice channel the bot can see."""

    @abstractmethod
    async def member_access(self, *, guild_id: int, channel_id: int | None, user_id: int) -> MemberAccess:
        """Return what the user may do in the channel, or in the server alone if channel_id is None.

        A user who is not in the server, or a server the bot is not in, gets
        NO_ACCESS. The server's permissions still apply if the channel is gone,
        or none is given; can_view_channel is then False.
        """
