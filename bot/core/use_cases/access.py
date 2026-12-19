"""Checks shared by the use cases: which channels spark topics, and who may see or review them.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels and permissions. The checks live here, in the core,
and not in the driving adapters: a button or an API route alone proves nothing.
"""

from bot.core.domain.errors import CannotViewChannel, NotAConversationChannel, NotAnAdmin
from bot.core.domain.subject import Subjects
from bot.core.ports.driven.chat_platform import ChannelInfo, ChannelKind, ChatPlatform


async def admin_channel(platform: ChatPlatform, admin_channel_ids: frozenset[int], guild_id: int) -> ChannelInfo | None:
    """Return the server's admin channel, or None if it has none.

    That is the first, by ID, of the channels in ADMIN_CHANNEL_IDS that is a
    text channel in the server, that the bot can see, and that @everyone cannot
    see. An admin channel every member can see is ignored: otherwise a mistake
    in its permissions would let every member accept topics.
    """
    for channel_id in sorted(admin_channel_ids):
        channel = await platform.get_channel(channel_id)
        if (
            channel is not None
            and channel.kind is ChannelKind.TEXT
            and channel.guild_id == guild_id
            and not channel.everyone_can_view
        ):
            return channel
    return None


async def is_admin(platform: ChatPlatform, admin_channel_ids: frozenset[int], *, guild_id: int, user_id: int) -> bool:
    """Whether the user may review the server's topics (the user's "admin").

    Admins are the members who can see the server's admin channel, where the
    review cards are, and the members with the Manage Server permission.
    """
    access = await platform.member_access(guild_id=guild_id, channel_id=None, user_id=user_id)
    if access.can_manage_server:
        return True
    admins = await admin_channel(platform, admin_channel_ids, guild_id)
    if admins is None:
        return False
    access = await platform.member_access(guild_id=guild_id, channel_id=admins.channel_id, user_id=user_id)
    return access.can_view_channel


async def require_conversation_channel(
    platform: ChatPlatform, subjects: Subjects, channel_id: int
) -> tuple[ChannelInfo, str]:
    """Return the channel and its subject, or raise NotAConversationChannel.

    A conversation channel is a channel in SUBJECTS that is a voice channel the bot can see.
    """
    subject = subjects.subject_of(channel_id)
    if subject is None:
        raise NotAConversationChannel
    channel = await platform.get_channel(channel_id)
    if channel is None or channel.kind is not ChannelKind.VOICE:
        raise NotAConversationChannel
    return channel, subject


async def can_see_subject(
    platform: ChatPlatform, subjects: Subjects, *, guild_id: int, subject: str, user_id: int
) -> bool:
    """Whether the user can see one of the subject's conversation channels in the server.

    The subject's topics there are then theirs to see and react to: its cards
    are posted in those channels.
    """
    for channel_id in subjects.channels_of(subject):
        channel = await platform.get_channel(channel_id)
        if channel is None or channel.kind is not ChannelKind.VOICE or channel.guild_id != guild_id:
            continue
        access = await platform.member_access(guild_id=guild_id, channel_id=channel_id, user_id=user_id)
        if access.can_view_channel:
            return True
    return False


async def require_viewer(platform: ChatPlatform, *, guild_id: int, channel_id: int, user_id: int) -> None:
    """Raise CannotViewChannel unless the user is in the channel's server and can see it."""
    access = await platform.member_access(guild_id=guild_id, channel_id=channel_id, user_id=user_id)
    if not access.can_view_channel:
        raise CannotViewChannel


async def require_admin(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], *, guild_id: int, user_id: int
) -> None:
    """Raise NotAnAdmin unless the user may review the server's topics (see is_admin)."""
    if not await is_admin(platform, admin_channel_ids, guild_id=guild_id, user_id=user_id):
        raise NotAnAdmin
