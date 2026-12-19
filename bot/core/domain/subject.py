"""Subjects: what the conversation topics are about, such as Psychology, and the voice channels that share them.

Each topic belongs to a subject. A subject is attached to one or more
conversation channels (the SUBJECTS setting), and /sparkconversation in any of
them picks among the same topics: the subject's. A channel has one subject.
"""

from collections.abc import Iterable, Mapping

# A subject's name is shown on the topic and review cards, in an embed field.
SUBJECT_MAX_LENGTH = 100


def clean_subject(raw: str) -> str:
    """Return the subject's name with its blank space tidied, or raise ValueError."""
    name = " ".join(raw.split())
    if not 1 <= len(name) <= SUBJECT_MAX_LENGTH:
        raise ValueError(f"A subject's name must be 1 to {SUBJECT_MAX_LENGTH} characters long, not {raw!r}.")
    return name


class Subjects:
    """The subject of each conversation channel: the SUBJECTS setting.

    A topic stores its subject's name as written here, so renaming a subject,
    even only its case, leaves its topics under the old name. Two subjects may
    not differ only in case.
    """

    def __init__(self, subjects: Mapping[str, Iterable[int]] | Iterable[tuple[str, Iterable[int]]]) -> None:
        """Take each subject's name and its channels' IDs, or raise ValueError."""
        pairs = subjects.items() if isinstance(subjects, Mapping) else subjects
        self._names: dict[str, str] = {}  # casefolded name -> name, in the order given
        self._by_channel: dict[int, str] = {}  # channel ID -> its subject's name
        for raw_name, channel_ids in pairs:
            name = clean_subject(raw_name)
            if name.casefold() in self._names:
                raise ValueError(f"The subject {name!r} is listed twice.")
            self._names[name.casefold()] = name
            channels = list(channel_ids)
            if not channels:
                raise ValueError(f"The subject {name!r} has no channels.")
            for channel_id in channels:
                other = self._by_channel.get(channel_id)
                if other is not None and other != name:
                    raise ValueError(
                        f"Channel {channel_id} is in two subjects, {other!r} and {name!r}: a channel has one subject."
                    )
                self._by_channel[channel_id] = name

    @property
    def names(self) -> list[str]:
        """The subjects' names, in the order they were given."""
        return list(self._names.values())

    @property
    def channel_ids(self) -> frozenset[int]:
        """Every conversation channel, of every subject."""
        return frozenset(self._by_channel)

    def subject_of(self, channel_id: int) -> str | None:
        """The channel's subject, or None if it is not a conversation channel."""
        return self._by_channel.get(channel_id)

    def channels_of(self, subject: str) -> list[int]:
        """The subject's channels, by ID; none for a subject that isn't listed (any more)."""
        return sorted(channel_id for channel_id, name in self._by_channel.items() if name == subject)

    def find(self, name: str) -> str | None:
        """The subject's name as listed, for a name written in any case, or None if it isn't listed."""
        return self._names.get(" ".join(name.split()).casefold())

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Subjects):
            return NotImplemented
        return (self.names, self._by_channel) == (other.names, other._by_channel)

    def __repr__(self) -> str:
        listed = {name: self.channels_of(name) for name in self.names}
        return f"Subjects({listed!r})"
