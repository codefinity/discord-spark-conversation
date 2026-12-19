"""Turns the core's refusals into HTTP responses."""

from fastapi import Request, status
from fastapi.responses import JSONResponse

from bot.core.domain.errors import (
    CannotViewChannel,
    DomainError,
    InvalidTopic,
    NotAConversationChannel,
    NotAnAdmin,
    TopicNotFound,
    TopicNotPending,
)
from bot.core.domain.topic import TOPIC_MAX_LENGTH


def describe(error: DomainError) -> tuple[int, str]:
    """The HTTP status and the message for a refusal."""
    match error:
        case InvalidTopic():
            return status.HTTP_422_UNPROCESSABLE_CONTENT, f"The topic must be 1 to {TOPIC_MAX_LENGTH} characters long."
        case NotAConversationChannel():
            return status.HTTP_404_NOT_FOUND, "That channel is not a conversation (voice) channel the bot can see."
        case CannotViewChannel():
            return status.HTTP_403_FORBIDDEN, (
                "You can only submit topics to a channel you can see, in a server you are in."
            )
        case NotAnAdmin():
            return status.HTTP_403_FORBIDDEN, (
                "Only admins of the topic's server can review and list its topics: members who can "
                "see its admin channel, or who have the Manage Server permission."
            )
        case TopicNotFound():
            return status.HTTP_404_NOT_FOUND, "There is no topic with that ID."
        case TopicNotPending(status=topic_status):
            return status.HTTP_409_CONFLICT, f"That topic has already been {topic_status}."
        case _:
            return status.HTTP_400_BAD_REQUEST, "The request was refused."


async def domain_error_handler(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    status_code, detail = describe(error)
    return JSONResponse(status_code=status_code, content={"detail": detail, "error": type(error).__name__})
