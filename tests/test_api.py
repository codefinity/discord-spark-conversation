"""The REST API, over the real use cases (wired by main.build_use_cases) and fake driven ports."""

import pytest
from fastapi.testclient import TestClient

from bot.adapters.driving.api.app import create_app
from bot.adapters.driving.api.auth import AuthenticationUnavailable
from bot.core.domain.topic import TopicStatus
from main import build_use_cases
from tests.fakes import (
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    PHILOSOPHY,
    SAME_SUBJECT_CHANNEL_ID,
    SUBJECTS,
    TEXT_CHANNEL_ID,
    add_topic,
)

MEMBER = {"Authorization": "Bearer member-token"}
ADMIN = {"Authorization": "Bearer admin-token"}
MANAGER = {"Authorization": "Bearer manager-token"}


class FakeAuthenticator:
    def __init__(self) -> None:
        self.tokens = {"member-token": MEMBER_ID, "admin-token": ADMIN_ID, "manager-token": MANAGER_ID}
        self.unavailable = False

    async def authenticate(self, token):
        if self.unavailable:
            raise AuthenticationUnavailable("Discord is down")
        return self.tokens.get(token)


class Bot:
    ready = True


@pytest.fixture
def authenticator():
    return FakeAuthenticator()


@pytest.fixture
def bot():
    return Bot()


@pytest.fixture
def api(platform, store, authenticator, bot):
    _, api_use_cases = build_use_cases(
        platform=platform,
        topics=store,
        sparks=store,
        reactions=store,
        reader=store,
        subjects=SUBJECTS,
        admin_channel_ids=ADMIN_CHANNEL_IDS,
    )
    app = create_app(api_use_cases, authenticator, is_bot_ready=lambda: bot.ready)
    with TestClient(app) as client:
        yield client


def submit(api, channel_id=CHANNEL_ID, text="Cats or dogs?", headers=MEMBER):
    return api.post("/topics", json={"channel_id": channel_id, "text": text}, headers=headers)


# --- Authentication -----------------------------------------------------------


def test_health_needs_no_token(api, bot):
    assert api.get("/health").json() == {"status": "ok", "discord": "connected"}
    bot.ready = False
    assert api.get("/health").json() == {"status": "ok", "discord": "connecting"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/channels"),
        ("post", "/topics"),
        ("get", "/topics/mine"),
        ("get", f"/channels/{CHANNEL_ID}/topics"),
        ("post", "/topics/1/approve"),
        ("post", "/topics/1/reject"),
    ],
)
def test_every_route_needs_a_discord_token(api, method, path):
    for headers in ({}, {"Authorization": "Bearer not-a-real-token"}, {"Authorization": "Basic abc"}):
        response = api.request(method, path, headers=headers)
        assert response.status_code == 401, headers
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_the_api_waits_for_the_bot_to_connect(api, bot):
    bot.ready = False
    response = api.get("/channels", headers=MEMBER)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"


def test_the_api_says_so_when_discord_cannot_check_a_token(api, authenticator):
    authenticator.unavailable = True
    assert api.get("/channels", headers=MEMBER).status_code == 503


# --- Submitters ---------------------------------------------------------------


def test_lists_the_conversation_channels_the_caller_can_see_and_their_subjects_with_ids_as_strings(api):
    response = api.get("/channels", headers=MEMBER)

    assert response.status_code == 200
    assert response.json()[:2] == [
        {"id": str(SAME_SUBJECT_CHANNEL_ID), "guild_id": str(GUILD_ID), "name": "Calm corner", "subject": "Psychology"},
        {"id": str(OTHER_CHANNEL_ID), "guild_id": str(GUILD_ID), "name": "games night", "subject": "Philosophy"},
    ]
    assert str(HIDDEN_CHANNEL_ID) not in [channel["id"] for channel in response.json()]


def test_submitting_a_topic_returns_its_id_and_pending_status(api, store):
    response = submit(api, channel_id=str(CHANNEL_ID))  # a snowflake may come as a string

    assert response.status_code == 201
    topic_id = response.json()["id"]
    assert response.json() == {"id": topic_id, "status": "pending"}
    assert (store.topics[topic_id].submitted_by, store.topics[topic_id].text) == (MEMBER_ID, "Cats or dogs?")


def test_a_submitter_follows_their_topics(api):
    topic_id = submit(api).json()["id"]

    [topic] = api.get("/topics/mine", headers=MEMBER).json()

    assert topic["id"] == topic_id
    assert (topic["status"], topic["text"]) == ("pending", "Cats or dogs?")
    assert (topic["subject"], topic["submitted_by"]) == ("Psychology", str(MEMBER_ID))
    assert "channel_id" not in topic
    assert (topic["reviewed_by"], topic["reviewed_at"]) == (None, None)
    assert (topic["sparks"], topic["likes"], topic["dislikes"]) == (0, 0, 0)


@pytest.mark.parametrize(
    ("channel_id", "status", "error"),
    [(TEXT_CHANNEL_ID, 404, "NotAConversationChannel"), (HIDDEN_CHANNEL_ID, 403, "CannotViewChannel")],
)
def test_submitting_to_a_channel_the_caller_may_not_use_is_refused(api, store, channel_id, status, error):
    response = submit(api, channel_id=channel_id)

    assert response.status_code == status
    assert response.json()["error"] == error
    assert store.topics == {}


@pytest.mark.parametrize("text", [" ", "x" * 1001])
def test_submitting_a_blank_or_too_long_topic_is_refused(api, text):
    response = submit(api, text=text)

    assert response.status_code == 422
    assert response.json() == {"detail": "The topic must be 1 to 1000 characters long.", "error": "InvalidTopic"}


def test_submitting_without_a_channel_is_refused(api):
    assert api.post("/topics", json={"text": "Cats or dogs?"}, headers=MEMBER).status_code == 422


# --- Admins -------------------------------------------------------------------


def test_an_admin_lists_the_pending_topics_of_a_channels_subject(api, store):
    pending = add_topic(store, status=TopicStatus.PENDING)
    add_topic(store, status=TopicStatus.APPROVED)
    add_topic(store, subject=PHILOSOPHY, status=TopicStatus.PENDING)

    for channel_id in (CHANNEL_ID, SAME_SUBJECT_CHANNEL_ID):  # both about Psychology
        response = api.get(f"/channels/{channel_id}/topics", params={"status": "pending"}, headers=ADMIN)

        assert response.status_code == 200
        assert [topic["id"] for topic in response.json()] == [pending]


def test_listing_with_an_unknown_status_is_refused(api):
    assert api.get(f"/channels/{CHANNEL_ID}/topics", params={"status": "maybe"}, headers=ADMIN).status_code == 422


def test_a_member_who_is_not_an_admin_cannot_list_a_channels_topics(api):
    response = api.get(f"/channels/{CHANNEL_ID}/topics", headers=MEMBER)

    assert response.status_code == 403
    assert response.json()["error"] == "NotAnAdmin"


@pytest.mark.parametrize("headers", [ADMIN, MANAGER])
@pytest.mark.parametrize(("action", "status"), [("approve", "approved"), ("reject", "rejected")])
def test_an_admin_reviews_a_topic(api, store, headers, action, status):
    topic_id = submit(api).json()["id"]

    response = api.post(f"/topics/{topic_id}/{action}", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"id": topic_id, "status": status}
    [mine] = api.get("/topics/mine", headers=MEMBER).json()
    assert mine["status"] == status
    assert mine["reviewed_by"] in {str(ADMIN_ID), str(MANAGER_ID)}


def test_reviewing_twice_is_refused(api):
    topic_id = submit(api).json()["id"]
    api.post(f"/topics/{topic_id}/approve", headers=ADMIN)

    response = api.post(f"/topics/{topic_id}/reject", headers=MANAGER)

    assert response.status_code == 409
    assert response.json() == {"detail": "That topic has already been approved.", "error": "TopicNotPending"}


def test_a_member_who_is_not_an_admin_cannot_review(api, store):
    topic_id = submit(api).json()["id"]

    response = api.post(f"/topics/{topic_id}/approve", headers=MEMBER)

    assert (response.status_code, response.json()["error"]) == (403, "NotAnAdmin")
    assert store.topics[topic_id].status is TopicStatus.PENDING


def test_reviewing_an_unknown_topic_is_refused(api):
    response = api.post("/topics/404/approve", headers=ADMIN)
    assert (response.status_code, response.json()["error"]) == (404, "TopicNotFound")


def test_the_openapi_document_describes_the_bearer_token(api):
    schema = api.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


@pytest.mark.parametrize("path", ["/topics/0/approve", f"/topics/{2**63}/approve", f"/topics/{10**30}/reject"])
def test_a_topic_id_out_of_range_is_refused_before_the_database(api, path):
    assert api.post(path, headers=ADMIN).status_code == 422


def test_a_channel_id_out_of_range_is_refused_before_the_database(api):
    assert api.get(f"/channels/{2**64}/topics", headers=ADMIN).status_code == 422
    assert submit(api, channel_id=2**64).status_code == 422
