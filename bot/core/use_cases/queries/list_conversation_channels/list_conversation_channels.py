"""Feature 7 and the API: the conversation channels a member can see, and their subjects, so they know where to submit topics."""

from bot.core.domain.subject import Subjects
from bot.core.ports.driven.chat_platform import ChannelKind, ChatPlatform
from bot.core.ports.driving.queries.conversation import (
    ConversationChannel,
    ListConversationChannelsRequest,
    ListConversationChannelsUseCase,
)


class ListConversationChannels(ListConversationChannelsUseCase):
    def __init__(self, *, platform: ChatPlatform, subjects: Subjects) -> None:
        self._platform = platform
        self._subjects = subjects

    async def execute(self, request: ListConversationChannelsRequest) -> list[ConversationChannel]:
        channels = []
        for subject in self._subjects.names:
            for channel_id in self._subjects.channels_of(subject):
                channel = await self._platform.get_channel(channel_id)
                if channel is None or channel.kind is not ChannelKind.VOICE:
                    continue  # Deleted, or not a voice channel: the client logs it at start-up.
                if request.guild_id is not None and channel.guild_id != request.guild_id:
                    continue
                access = await self._platform.member_access(
                    guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=request.user_id
                )
                if access.can_view_channel:
                    channels.append(
                        ConversationChannel(
                            channel_id=channel.channel_id, guild_id=channel.guild_id, name=channel.name, subject=subject
                        )
                    )
        channels.sort(key=lambda channel: (channel.name.casefold(), channel.channel_id))
        return channels
