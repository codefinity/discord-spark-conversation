"""Fake driven ports, for testing use cases without Discord or a database."""

from collections.abc import Callable
from datetime import UTC, datetime

from bot.core.domain.subject import Subjects
from bot.core.domain.topic import NewTopic, Reaction, Topic, TopicStatus
from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChannelKind, ChatPlatform, MemberAccess
from bot.core.ports.driven.topic_reactions import TopicReactions
from bot.core.ports.driven.topic_reader import TopicReader
from bot.core.ports.driven.topic_repository import TopicRepository
from bot.core.ports.driven.topic_sparks import TopicSparks
from bot.core.ports.driving.queries.conversation import TopicCard
from bot.core.ports.driving.queries.curation import TopicSummary

VOICE, TEXT = ChannelKind.VOICE, ChannelKind.TEXT

GUILD_ID = 1
OTHER_GUILD_ID = 2
CHANNEL_ID = 10  # a conversation (voice) channel about PSYCHOLOGY that everyone can see
OTHER_CHANNEL_ID = 11  # a conversation channel about PHILOSOPHY in the same server
HIDDEN_CHANNEL_ID = 12  # the only channel about STAFF_TALK: MEMBER and OTHER_MEMBER cannot see it
GONE_CHANNEL_ID = 13  # about PSYCHOLOGY in SUBJECTS, but the bot cannot see it (deleted)
LISTED_TEXT_CHANNEL_ID = 14  # about PSYCHOLOGY in SUBJECTS by mistake: a text channel
SAME_SUBJECT_CHANNEL_ID = 15  # a second conversation channel about PSYCHOLOGY in the same server
PLAIN_VOICE_CHANNEL_ID = 20  # a voice channel that is not a conversation channel
TEXT_CHANNEL_ID = 21  # a text channel, such as #general
ELSEWHERE_CHANNEL_ID = 30  # a conversation channel about PSYCHOLOGY in OTHER_GUILD

PSYCHOLOGY = "Psychology"
PHILOSOPHY = "Philosophy"
STAFF_TALK = "Staff talk"
SUBJECTS = Subjects(
    {
        PSYCHOLOGY: [CHANNEL_ID, SAME_SUBJECT_CHANNEL_ID, GONE_CHANNEL_ID, LISTED_TEXT_CHANNEL_ID, ELSEWHERE_CHANNEL_ID],
        PHILOSOPHY: [OTHER_CHANNEL_ID],
        STAFF_TALK: [HIDDEN_CHANNEL_ID],
    }
)
ADMIN_CHANNEL_ID = 40  # GUILD's admin channel: only ADMIN (and the bot) can see it
ELSEWHERE_ADMIN_CHANNEL_ID = 41  # OTHER_GUILD's admin channel: only OTHER_ADMIN can see it
ADMIN_CHANNEL_IDS = frozenset({ADMIN_CHANNEL_ID, ELSEWHERE_ADMIN_CHANNEL_ID})

MEMBER_ID = 100
OTHER_MEMBER_ID = 101
ADMIN_ID = 500  # can see GUILD's admin channel, without Manage Server
OTHER_ADMIN_ID = 501  # can see OTHER_GUILD's admin channel only
MANAGER_ID = 900  # has Manage Server in GUILD
OTHER_MANAGER_ID = 901  # has Manage Server in OTHER_GUILD only
STRANGER_ID = 999  # in no server the bot is in

SUBMITTED_AT = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
REVIEWED_AT = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the channels the bot sees, who is in each server, and who sees what."""

    def __init__(self) -> None:
        self.channels: dict[int, ChannelInfo] = {
            CHANNEL_ID: ChannelInfo(CHANNEL_ID, GUILD_ID, "Lounge", VOICE, everyone_can_view=True),
            OTHER_CHANNEL_ID: ChannelInfo(OTHER_CHANNEL_ID, GUILD_ID, "games night", VOICE, everyone_can_view=True),
            HIDDEN_CHANNEL_ID: ChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "staff-room", VOICE, everyone_can_view=False),
            SAME_SUBJECT_CHANNEL_ID: ChannelInfo(
                SAME_SUBJECT_CHANNEL_ID, GUILD_ID, "Calm corner", VOICE, everyone_can_view=True
            ),
            LISTED_TEXT_CHANNEL_ID: ChannelInfo(LISTED_TEXT_CHANNEL_ID, GUILD_ID, "chat", TEXT, everyone_can_view=True),
            PLAIN_VOICE_CHANNEL_ID: ChannelInfo(PLAIN_VOICE_CHANNEL_ID, GUILD_ID, "music", VOICE, everyone_can_view=True),
            TEXT_CHANNEL_ID: ChannelInfo(TEXT_CHANNEL_ID, GUILD_ID, "general", TEXT, everyone_can_view=True),
            ELSEWHERE_CHANNEL_ID: ChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "hangout", VOICE, everyone_can_view=True),
            ADMIN_CHANNEL_ID: ChannelInfo(ADMIN_CHANNEL_ID, GUILD_ID, "admins", TEXT, everyone_can_view=False),
            ELSEWHERE_ADMIN_CHANNEL_ID: ChannelInfo(
                ELSEWHERE_ADMIN_CHANNEL_ID, OTHER_GUILD_ID, "mods", TEXT, everyone_can_view=False
            ),
        }
        self.members: dict[int, set[int]] = {  # server ID -> its members
            GUILD_ID: {MEMBER_ID, OTHER_MEMBER_ID, ADMIN_ID, MANAGER_ID},
            OTHER_GUILD_ID: {MEMBER_ID, OTHER_ADMIN_ID, OTHER_MANAGER_ID},
        }
        self.hidden_from: dict[int, set[int]] = {  # channel ID -> members who cannot see it
            HIDDEN_CHANNEL_ID: {MEMBER_ID, OTHER_MEMBER_ID},
        }
        self.only_for: dict[int, set[int]] = {  # channel ID -> the only members who can see it
            ADMIN_CHANNEL_ID: {ADMIN_ID},
            ELSEWHERE_ADMIN_CHANNEL_ID: {OTHER_ADMIN_ID},
        }
        self.server_managers: set[tuple[int, int]] = {(GUILD_ID, MANAGER_ID), (OTHER_GUILD_ID, OTHER_MANAGER_ID)}

    async def get_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def member_access(self, *, guild_id, channel_id, user_id):
        if user_id not in self.members.get(guild_id, set()):
            return NO_ACCESS
        channel = self.channels.get(channel_id) if channel_id is not None else None
        return MemberAccess(
            can_view_channel=(
                channel is not None
                and channel.guild_id == guild_id
                and user_id not in self.hidden_from.get(channel_id, set())
                and user_id in self.only_for.get(channel_id, {user_id})
            ),
            can_manage_server=(guild_id, user_id) in self.server_managers,
        )


class FakeStore(TopicRepository, TopicSparks, TopicReactions, TopicReader):
    """The database as dictionaries, behind both the write side's ports and the read side's."""

    def __init__(self) -> None:
        self.topics: dict[int, Topic] = {}
        self.sparks: list[tuple[int, int, int]] = []  # (topic ID, channel ID, user ID), oldest first
        self.reactions: dict[tuple[int, int], Reaction] = {}  # (user ID, topic ID) -> reaction
        # Let a test act just before a step, as another request would.
        self.before_save_review: Callable[[Topic], None] = lambda topic: None
        self._last_id = 0

    # --- Write side ---

    async def add(self, topic: NewTopic) -> int:
        self._last_id += 1
        self.topics[self._last_id] = Topic(
            topic_id=self._last_id,
            guild_id=topic.guild_id,
            subject=topic.subject,
            text=topic.text,
            submitted_by=topic.submitted_by,
            status=TopicStatus.PENDING,
            reviewed_by=None,
        )
        return self._last_id

    async def get(self, topic_id):
        return self.topics.get(topic_id)

    async def save_review(self, topic):
        self.before_save_review(topic)
        if self.topics[topic.topic_id].status is not TopicStatus.PENDING:
            return False
        self.topics[topic.topic_id] = topic
        return True

    async def approved_ids(self, *, guild_id, subject):
        return [
            topic_id
            for topic_id, topic in sorted(self.topics.items())
            if (topic.guild_id, topic.subject, topic.status) == (guild_id, subject, TopicStatus.APPROVED)
        ]

    async def record_spark(self, *, topic_id, channel_id, user_id):
        assert topic_id in self.topics, "the database refuses a spark of a topic that doesn't exist"
        self.sparks.append((topic_id, channel_id, user_id))

    async def last_sparked(self, channel_id):
        for topic_id, sparked_in, _ in reversed(self.sparks):
            if sparked_in == channel_id:
                return topic_id
        return None

    async def record_reaction(self, *, user_id, topic_id, reaction):
        assert topic_id in self.topics, "the database refuses a reaction to a topic that doesn't exist"
        self.reactions[(user_id, topic_id)] = reaction

    # --- Read side ---

    def _counts(self, topic_id: int) -> tuple[int, int]:
        reactions = [r for (_, t), r in self.reactions.items() if t == topic_id]
        return reactions.count(Reaction.LIKE), reactions.count(Reaction.DISLIKE)

    async def get_card(self, topic_id):
        topic = self.topics.get(topic_id)
        if topic is None or topic.status is not TopicStatus.APPROVED:
            return None
        likes, dislikes = self._counts(topic_id)
        return TopicCard(
            topic_id=topic_id,
            guild_id=topic.guild_id,
            subject=topic.subject,
            text=topic.text,
            submitted_by=topic.submitted_by,
            likes=likes,
            dislikes=dislikes,
        )

    async def get_summary(self, topic_id):
        topic = self.topics.get(topic_id)
        return self._summary(topic) if topic is not None else None

    async def list_for_subject(self, *, guild_id, subject, status=None):
        return [
            self._summary(topic)
            for _, topic in sorted(self.topics.items())
            if (topic.guild_id, topic.subject) == (guild_id, subject) and (status is None or topic.status is status)
        ]

    async def list_submitted_by(self, user_id):
        return [self._summary(topic) for _, topic in sorted(self.topics.items()) if topic.submitted_by == user_id]

    def _summary(self, topic: Topic) -> TopicSummary:
        likes, dislikes = self._counts(topic.topic_id)
        return TopicSummary(
            topic_id=topic.topic_id,
            guild_id=topic.guild_id,
            subject=topic.subject,
            text=topic.text,
            status=topic.status,
            submitted_by=topic.submitted_by,
            submitted_at=SUBMITTED_AT,
            reviewed_by=topic.reviewed_by,
            reviewed_at=REVIEWED_AT if topic.reviewed_by is not None else None,
            sparks=sum(1 for t, _, _ in self.sparks if t == topic.topic_id),
            likes=likes,
            dislikes=dislikes,
        )


def add_topic(
    store: FakeStore,
    *,
    subject: str = PSYCHOLOGY,
    status: TopicStatus = TopicStatus.APPROVED,
    text: str = "What's a small thing that made your week better?",
    submitted_by: int = OTHER_MEMBER_ID,
    guild_id: int = GUILD_ID,
) -> int:
    """Put a topic in the store, approved by MANAGER unless a status says otherwise, and return its ID."""
    store._last_id += 1
    topic_id = store._last_id
    store.topics[topic_id] = Topic(
        topic_id=topic_id,
        guild_id=guild_id,
        subject=subject,
        text=text,
        submitted_by=submitted_by,
        status=status,
        reviewed_by=None if status is TopicStatus.PENDING else MANAGER_ID,
    )
    return topic_id
