# API

The bot serves a REST API for submitting conversation topics and approving them, as members and admins also do in Discord with `/addtopic` and the review cards. It runs in the same process as the bot, at `http://127.0.0.1:8000` unless `API_HOST` and `API_PORT` say otherwise (see [Configure](Configure.md#5-fill-in-the-env-file)). Interactive documentation, where you can try every route, is at `/docs`.

## Who can do what

| Caller | Can |
|---|---|
| Anyone with a valid token | List the conversation channels they can see, with their subjects. List their own submissions. |
| A member who can see a conversation channel | Submit topics for its subject. |
| An **admin** of the channel's server: a member who can see its admin channel (`ADMIN_CHANNEL_IDS`), or who has **Manage Server** (or Administrator) | List the topics of the channel's subject, and approve or reject them. |

Topics are grouped by subject, such as Psychology. Each conversation channel has one subject (`SUBJECTS` in `.env`), and a subject may have several channels: a topic submitted for one of them can be sparked in all of them, in the same server. `/sparkconversation` picks a topic only once it is approved. An admin channel that `@everyone` can see makes no one an admin.

## Authentication

Every route except `/health` needs a Discord OAuth2 access token, sent as:

```
Authorization: Bearer <access token>
```

The token must:

- belong to the member making the call: the bot asks Discord whose token it is;
- have the `identify` scope;
- be issued for **the bot's own application**. A token issued for another application is refused, so that application can't act in the member's name.

The bot remembers a token Discord accepted for 5 minutes, so a revoked token can keep working for up to 5 minutes. The bot never stores tokens.

### Get a token in your browser

This uses Discord's implicit grant, and needs no code.

1. In the [Discord Developer Portal](https://discord.com/developers/applications), open the bot's application, go to **OAuth2**, and under **Redirects** add the address of the API's documentation page, for example `http://localhost:8000/docs`, or `https://spark.example.com/docs` once deployed. Click **Save Changes**.
2. Open this link, with the bot's **Application ID** in place of `APPLICATION_ID`, and your redirect address, URL-encoded, in place of the one shown:

   ```
   https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&response_type=token&scope=identify&redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fdocs
   ```

3. Click **Authorize**. Discord sends you back to the documentation page with the token in the address bar:

   ```
   http://localhost:8000/docs#token_type=Bearer&access_token=AbCdEf123...&expires_in=604800&scope=identify
   ```

   Copy the value after `access_token=`, up to the next `&`. It is valid for 7 days.
4. On the documentation page, click **Authorize**, paste the token, and click **Authorize** again. You can now try the routes.

Treat the token like a password: anyone who has it can act as you in this API for 7 days.

### Get a token from your own app

An app can use Discord's [authorization code grant](https://discord.com/developers/docs/topics/oauth2#authorization-code-grant) with the scope `identify` and the bot application's client ID and secret, and send the access token it gets. Keep the client secret on your server, never in a browser or a public repository.

## Routes

Discord IDs (users, servers, channels) are sent as **strings**, as Discord's own API does: they are too large for JavaScript numbers. You may send them as strings or numbers. Topic IDs are small integers. Times are UTC, in ISO 8601.

### GET /health

Whether the API is up and the bot connected to Discord. Needs no token.

```json
{"status": "ok", "discord": "connected"}
```

`discord` is `connecting` while the bot starts. Every other route answers `503` until then.

### GET /channels

The conversation (voice) channels you can see, sorted by name, with their subjects, so you know which `channel_id` to submit for.

```json
[
  {"id": "123456789012345678", "guild_id": "987654321098765432", "name": "Calm corner", "subject": "Psychology"},
  {"id": "234567890123456789", "guild_id": "987654321098765432", "name": "Lounge", "subject": "Psychology"}
]
```

### POST /topics

Submit a topic for the subject of a conversation channel, as `/addtopic` does in that channel. It starts pending, and its review card appears in the admin channel of the channel's server (if the server has one). Once approved, it can be sparked in every channel of the subject in that server.

```sh
curl -X POST http://localhost:8000/topics \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"channel_id": "123456789012345678", "text": "How do you deal with sadness?"}'
```

| Field | Rules |
|---|---|
| `channel_id` | A conversation channel you can see. Any channel of the subject will do. |
| `text` | 1 to 1000 characters. Surrounding spaces are removed; line breaks and Discord Markdown are kept. |

Answers `201 Created`:

```json
{"id": 42, "status": "pending"}
```

### GET /topics/mine

The topics you submitted, of every subject, oldest first, with their review and how members took them.

```json
[
  {
    "id": 42,
    "guild_id": "987654321098765432",
    "subject": "Psychology",
    "text": "How do you deal with sadness?",
    "status": "approved",
    "submitted_by": "111111111111111111",
    "submitted_at": "2026-12-19T09:30:00Z",
    "reviewed_by": "222222222222222222",
    "reviewed_at": "2026-12-19T10:05:00Z",
    "sparks": 12,
    "likes": 9,
    "dislikes": 1
  }
]
```

`sparks` is how many times `/sparkconversation` (or New topic) picked it, in any channel of its subject. `status` is `pending`, `approved` or `rejected`.

### GET /channels/{channel_id}/topics

**Admins only.** The topics of the channel's subject in the channel's server, oldest first, in the same form as `/topics/mine`. Every channel of a subject lists the same topics. Add `?status=pending` for the ones waiting for review (or `approved`, `rejected`).

```sh
curl "http://localhost:8000/channels/123456789012345678/topics?status=pending" -H "Authorization: Bearer $TOKEN"
```

### POST /topics/{id}/approve

**Admins only.** Approve a pending topic: `/sparkconversation` can pick it from then on. Its review card in Discord keeps its buttons until an admin clicks one, which then shows this review. Answers:

```json
{"id": 42, "status": "approved"}
```

### POST /topics/{id}/reject

**Admins only.** Reject a pending topic: it is never picked. Answers `{"id": 42, "status": "rejected"}`.

A review is final: approving or rejecting a topic that has already been reviewed answers `409`.

## Errors

Refusals have this body:

```json
{"detail": "Only admins of the topic's server can review and list its topics: members who can see its admin channel, or who have the Manage Server permission.", "error": "NotAnAdmin"}
```

| Status | `error` | When |
|---|---|---|
| 401 | | No token, or a token Discord doesn't accept for this bot (expired, revoked, no `identify` scope, or another application's). |
| 403 | `CannotViewChannel` | You submitted for a channel you can't see, or in a server you're not in. |
| 403 | `NotAnAdmin` | You reviewed or listed topics of a server where you aren't an admin. |
| 404 | `NotAConversationChannel` | The channel isn't a voice channel in `SUBJECTS`, or the bot can't see it. |
| 404 | `TopicNotFound` | No topic has that ID. |
| 409 | `TopicNotPending` | The topic has already been approved or rejected. |
| 422 | `InvalidTopic` | The topic is blank or longer than 1000 characters. |
| 422 | | The request is malformed, such as a missing field or an unknown status. FastAPI describes the problem in `detail`. |
| 503 | | The bot is still connecting to Discord, or Discord couldn't check your token. Try again in a few seconds (`Retry-After`). |
