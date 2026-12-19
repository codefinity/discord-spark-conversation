"""API: a member lists the topics they submitted, to follow their review."""

from bot.core.ports.driven.topic_reader import TopicReader
from bot.core.ports.driving.queries.curation import ListMyTopicsRequest, ListMyTopicsUseCase, TopicSummary


class ListMyTopics(ListMyTopicsUseCase):
    def __init__(self, *, reader: TopicReader) -> None:
        self._reader = reader

    async def execute(self, request: ListMyTopicsRequest) -> list[TopicSummary]:
        return await self._reader.list_submitted_by(request.actor_id)
