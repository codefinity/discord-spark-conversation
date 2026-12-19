"""The REST API: submit topics, and approve or reject them (driving adapter).

Every route except /health needs a Discord OAuth2 access token (see auth.py).
The routes call the core only through driving ports, like the Discord adapter.
docs/API.md describes the routes; FastAPI also serves them at /docs.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from bot.adapters.driving.api.auth import AuthenticationUnavailable, Authenticator
from bot.adapters.driving.api.errors import domain_error_handler
from bot.adapters.driving.api.schemas import (
    MAX_ID,
    Channel,
    Problem,
    ReviewedTopic,
    SubmitTopicBody,
    SubmittedTopic,
    Topic,
)
from bot.adapters.driving.api.use_cases import ApiUseCases
from bot.core.domain.errors import DomainError
from bot.core.domain.topic import TopicStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewTopicRequest, SubmitTopicRequest
from bot.core.ports.driving.queries.conversation import ListConversationChannelsRequest
from bot.core.ports.driving.queries.curation import ListChannelTopicsRequest, ListMyTopicsRequest

DESCRIPTION = """\
Submit conversation topics for the bot's voice channels, and approve or reject them.

Send a Discord OAuth2 access token with the `identify` scope, issued for the
bot's application, as `Authorization: Bearer <token>`. Anyone who can see a
conversation channel can submit topics to it. The admins of its server (members
who can see its admin channel, or have Manage Server) approve or reject them.
"""

# Path parameters outside this range would overflow SQLite's integers.
TopicId = Annotated[int, Path(gt=0, le=MAX_ID)]
ChannelId = Annotated[int, Path(gt=0, le=MAX_ID)]

_REFUSALS: dict[int | str, dict] = {
    status.HTTP_401_UNAUTHORIZED: {"model": Problem, "description": "No valid Discord token"},
    status.HTTP_403_FORBIDDEN: {"model": Problem, "description": "Not allowed"},
    status.HTTP_404_NOT_FOUND: {"model": Problem, "description": "No such channel or topic"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Problem, "description": "Discord not reachable yet"},
}


def create_app(
    use_cases: ApiUseCases,
    authenticator: Authenticator,
    *,
    is_bot_ready: Callable[[], bool] = lambda: True,
) -> FastAPI:
    """Build the API. is_bot_ready tells whether the Discord client is connected and its cache filled."""
    app = FastAPI(title="Spark conversation bot API", version="1.0", description=DESCRIPTION)
    app.add_exception_handler(DomainError, domain_error_handler)
    bearer = HTTPBearer(
        auto_error=False,
        description="A Discord OAuth2 access token with the identify scope, issued for the bot's application.",
    )

    async def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> int:
        """The Discord user ID of the member calling, from their token."""
        if credentials is None:
            raise _unauthorized("Send a Discord access token as 'Authorization: Bearer <token>'.")
        # Until the client is ready, the bot cannot see channels or members,
        # and every check would wrongly refuse.
        if not is_bot_ready():
            raise _unavailable("The bot is still connecting to Discord. Try again in a moment.")
        try:
            user_id = await authenticator.authenticate(credentials.credentials)
        except AuthenticationUnavailable:
            raise _unavailable("Couldn't check your token with Discord. Try again in a moment.") from None
        if user_id is None:
            raise _unauthorized(
                "That token is not valid: it has expired or been revoked, lacks the identify scope, "
                "or was issued for another application."
            )
        return user_id

    CurrentUser = Annotated[int, Depends(current_user)]

    @app.get("/health", tags=["status"])
    async def health() -> dict[str, str]:
        """Whether the API is up, and the bot connected to Discord. Needs no token."""
        return {"status": "ok", "discord": "connected" if is_bot_ready() else "connecting"}

    @app.get("/channels", tags=["channels"], responses=_REFUSALS)
    async def list_channels(user_id: CurrentUser) -> list[Channel]:
        """The conversation (voice) channels you can see, and their subjects: you can submit topics there."""
        channels = await use_cases.list_conversation_channels.execute(ListConversationChannelsRequest(user_id=user_id))
        return [Channel.of(channel) for channel in channels]

    @app.post(
        "/topics",
        tags=["submitters"],
        status_code=status.HTTP_201_CREATED,
        responses={**_REFUSALS, status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": Problem}},
    )
    async def submit_topic(body: SubmitTopicBody, user_id: CurrentUser) -> SubmittedTopic:
        """Submit a topic for a conversation channel's subject. It can be sparked once an admin approves it."""
        topic_id = await use_cases.submit_topic.execute(
            SubmitTopicRequest(actor_id=user_id, channel_id=body.channel_id, text=body.text)
        )
        return SubmittedTopic(id=topic_id, status=TopicStatus.PENDING)

    @app.get("/topics/mine", tags=["submitters"], responses=_REFUSALS)
    async def list_my_topics(user_id: CurrentUser) -> list[Topic]:
        """The topics you submitted, oldest first, with their review, sparks and reactions."""
        topics = await use_cases.list_my_topics.execute(ListMyTopicsRequest(actor_id=user_id))
        return [Topic.of(topic) for topic in topics]

    @app.get("/channels/{channel_id}/topics", tags=["admins"], responses=_REFUSALS)
    async def list_channel_topics(
        channel_id: ChannelId,
        user_id: CurrentUser,
        topic_status: Annotated[
            TopicStatus | None, Query(alias="status", description="Only topics with this status.")
        ] = None,
    ) -> list[Topic]:
        """The topics of the channel's subject in its server, oldest first: `?status=pending` for those to review."""
        topics = await use_cases.list_channel_topics.execute(
            ListChannelTopicsRequest(actor_id=user_id, channel_id=channel_id, status=topic_status)
        )
        return [Topic.of(topic) for topic in topics]

    async def review(topic_id: int, user_id: int, verdict: Verdict) -> ReviewedTopic:
        await use_cases.review_topic.execute(ReviewTopicRequest(actor_id=user_id, topic_id=topic_id, verdict=verdict))
        reviewed = TopicStatus.APPROVED if verdict is Verdict.APPROVE else TopicStatus.REJECTED
        return ReviewedTopic(id=topic_id, status=reviewed)

    review_refusals = {**_REFUSALS, status.HTTP_409_CONFLICT: {"model": Problem}}

    @app.post("/topics/{topic_id}/approve", tags=["admins"], responses=review_refusals)
    async def approve_topic(topic_id: TopicId, user_id: CurrentUser) -> ReviewedTopic:
        """Approve a pending topic. /sparkconversation can pick it from then on."""
        return await review(topic_id, user_id, Verdict.APPROVE)

    @app.post("/topics/{topic_id}/reject", tags=["admins"], responses=review_refusals)
    async def reject_topic(topic_id: TopicId, user_id: CurrentUser) -> ReviewedTopic:
        """Reject a pending topic. It is never sparked."""
        return await review(topic_id, user_id, Verdict.REJECT)

    return app


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def _unavailable(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail, headers={"Retry-After": "5"})
