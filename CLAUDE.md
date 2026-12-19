# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that sparks conversations in voice channels. In a conversation channel's chat (Discord's "text in voice"), `/sparkconversation` posts a random topic of that channel's subject (such as Psychology; a subject has one or many voice channels), with Like and Dislike buttons. Members suggest topics with `/addtopic` (or a REST API), and admins accept or reject them from a review card in a private admin channel (or the API). It is written in Python, and follows the architecture of the sibling project `discord-knowledge-bot`. Every feature in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`, and you should read it before you design anything:

- `docs/Features.md`: the request as the user wrote it, how each feature is built, the choices made without asking the user (to confirm), and the open questions.
- `docs/Architecture.md`: the hexagonal design with CQRS that you must follow.
- `docs/Technology.md`: the stack (Python, discord.py, FastAPI, uvicorn, httpx, SQLAlchemy, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/API.md`: the REST API, its authentication and errors.
- `docs/Documents.md`: the user docs. They are written: `README.md` (at the root), `docs/Configure.md` (Discord setup, permissions, the admin channel, `.env`), `docs/Install.md` (run locally), `docs/Deploy.md` (systemd and nginx on Ubuntu 20.04.6), `docs/API.md` and `docs/Develop.md` (the dev profile: `.env.dev`, `bot-dev.db`, seeding, debugging, an optional test bot). Keep them in step when behaviour, settings, routes or permissions change. The invite link in Configure.md encodes the permissions as the integer 19456 (View Channels 1024 + Send Messages 2048 + Embed Links 16384) with the scopes `bot applications.commands`.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                    # create .venv and install dependencies
uv run main.py                             # run the bot and the API (needs a .env file; see .env.example)
uv run main.py --profile dev               # run with .env.dev and bot-dev.db (copied from .env.example; docs/Develop.md)
uv run python -m scripts.seed_topics       # add scripts/topics.json's topics, approved, to the same-named subjects
uv run pytest                              # run all tests
uv run pytest tests/test_conversation.py   # run one test file
uv run pytest -k "last_sparked"            # run tests whose names match
uv add <pkg>                               # add a runtime dependency
uv add --dev <pkg>                         # add a dev-only dependency
```

If a conda or other virtualenv is active, uv warns that `VIRTUAL_ENV` doesn't match `.venv`; prefix the command with `VIRTUAL_ENV=` (bash) to silence it. No linter or formatter is configured yet. Tests call use cases with `asyncio.run`; there is no pytest-asyncio.

## Code layout

```
bot/core/domain/                  topic.py (Topic, NewTopic, TopicStatus, Reaction, Verdict, clean_text, Topic.review,
                                  TOPIC_MAX_LENGTH), subject.py (Subjects: channel -> subject, from SUBJECTS; clean_subject,
                                  SUBJECT_MAX_LENGTH), errors.py (DomainError types)
bot/core/ports/driving/commands/  conversation.py (SparkConversation, ReactToTopic), curation.py (SubmitTopic, ReviewTopic)
bot/core/ports/driving/queries/   conversation.py (GetTopicCard, ListConversationChannels), curation.py (ListChannelTopics,
                                  ListMyTopics, GetReviewCard); each with its read models (TopicCard, ConversationChannel,
                                  TopicSummary, ReviewCard)
bot/core/ports/driven/            write side: TopicRepository, TopicSparks, TopicReactions; read side: TopicReader;
                                  ChatPlatform (Discord channels with ChannelKind and everyone_can_view, and MemberAccess;
                                  member_access(channel_id=None) gives the server's permissions alone)
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query, implementing its port
bot/core/use_cases/access.py      require_conversation_channel (-> channel, subject), require_viewer, can_see_subject,
                                  admin_channel, is_admin, require_admin
bot/adapters/driving/discord/     client.py (SparkClient: intents, command tree, setup_hook, on_ready), use_cases.py
                                  (DiscordUseCases)
bot/adapters/driving/discord/ui/  spark.py (/sparkconversation, the topic card, ReactionButton, SparkButton = New topic),
                                  add_topic.py (/addtopic's private card: Draft, CardButton, AddTopicModal, SentDrafts),
                                  review.py (the review card, ReviewButton, PostReviewCards, check_admin_channels),
                                  messages.py (replies; explain() maps every DomainError to text)
bot/adapters/driving/api/         app.py (create_app, routes), auth.py (DiscordAuthenticator), errors.py (describe() maps
                                  every DomainError to a status), schemas.py (pydantic bodies), use_cases.py (ApiUseCases)
bot/adapters/driven/discord/      chat_platform.py (ChatPlatform; kind_of maps discord.py channel classes to ChannelKind)
bot/adapters/driven/sqlalchemy/   WRITE side: database.py (engine, create_all), models.py (THE schema), one module per port
bot/adapters/driven/sqlite/       READ side: topic_reader.py (plain SQL over aiosqlite, PRAGMA query_only)
main.py                           composition root: reads .env or .env.<profile> (read_env, load_settings, check_separate),
                                  build_use_cases() wires both containers, runs client + API
scripts/seed_topics.py            operator tool (its own composition root): adds scripts/topics.json's groups
                                  ({"subject", "topics"}) as approved topics through the write-side repository, each to the
                                  subject of the same name (ignoring case) in SUBJECTS, in the server of each of its
                                  channels; groups whose subject SUBJECTS lacks are left out and named. --subject (repeatable)
                                  limits it. Skips texts a subject already has in a server; looks up the channels' guilds
                                  (and that they are voice channels) and the bot's user ID in Discord, or takes --guild-id
                                  and --author-id; --profile like main.py
tests/                            fakes.py + conftest.py (FakeChatPlatform, FakeStore behind all four storage ports;
                                  SUBJECTS: Psychology has two voice channels in GUILD and one in OTHER_GUILD);
                                  discord_fakes.py (FakeVoiceChannel, FakeTextChannel, FakeClient, FakeInteraction, connect()
                                  wiring the real use cases for UI flow tests: test_spark_ui.py, test_add_topic.py,
                                  test_review_card.py); use case tests; real-database tests for each side; test_round_trip.py;
                                  test_api.py (TestClient); test_discord_auth.py (httpx.MockTransport); test_architecture.py
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `DiscordUseCases` and/or `ApiUseCases`, wiring in `main.build_use_cases`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain` and a status in `api/errors.describe` (`tests/test_discord_ui.py` fails if one is missing). Driving adapters import only driving ports, request types, read models and domain types, never use case classes, driven ports or driven adapters; only `main.py` does.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break; `tests/test_architecture.py` checks the first four:

- **The core stays pure.** `bot/core/` must not import `discord`, `fastapi`, `starlette`, `httpx`, `uvicorn`, `sqlalchemy`, `aiosqlite` or `sqlite3`. Test use cases with the fakes in `tests/fakes.py`. Randomness is injected too: `SparkConversation(choose=...)` defaults to `random.choice`, and tests pass a predictable one.
- **CQRS, by the user's choice: SQLAlchemy for the write side, plain SQL for the read side.** Commands use only the write ports (`TopicRepository`, `TopicSparks`, `TopicReactions`), implemented with the SQLAlchemy ORM in `adapters/driven/sqlalchemy/`. Queries use only `TopicReader`, implemented with hand-written SQL over aiosqlite in `adapters/driven/sqlite/`, and `ChatPlatform`. Don't use SQLAlchemy in the read side or raw SQL in the write side.
- **Commands return at most an ID; queries return read models.** `SparkConversation` returns the topic's ID (or None when the channel's subject has no approved topic) and the UI then asks `GetTopicCard` for the card, with its like and dislike counts. Queries never return domain entities and never change anything; the read connection is `PRAGMA query_only`.
- **Driving adapters call the core only through driving ports.** There are two: Discord and the API. They share use case instances, built once in `main.build_use_cases`.
- **The write side owns the schema.** The tables are the models in `adapters/driven/sqlalchemy/models.py`; `Database.open` runs `create_all`, which adds missing tables but never alters existing ones. When you change a table, change the read side's SQL too (`tests/test_sqlite_topic_reader.py` runs it against the models' tables), and remember that existing databases are not migrated: there is no Alembic yet.
- **One database, two connections.** The SQLAlchemy engine and the reader's aiosqlite connection open the same SQLite file. `database.py` turns on `foreign_keys` and WAL for every write connection. `main.run` opens the write side first, because it creates the tables.
- **Authorization lives in the use cases, authentication in the API adapter.** `auth.py` only turns a Discord OAuth2 token into a user ID (`GET /oauth2/@me`, accepting only tokens for the bot's own application with `identify`, cached 5 minutes by SHA-256 digest). Whether that user may submit (can see the voice channel) or approve (an admin: can see the server's admin channel, or has Manage Server) is checked in the use case through `ChatPlatform`, via `use_cases/access.py`. A Discord button proves nothing either: `SparkConversation` checks the member can still see the channel, and `ReactToTopic` and `GetTopicCard` that they can see a channel of the topic's subject.
- **Discord owns servers, channels, members and permissions.** Ask `ChatPlatform` each time; don't copy them into the database. Which subject each channel has is configuration (`Subjects`, from `SUBJECTS`), passed to the use cases by `main.build_use_cases`, not data.
- **`main.py` is the composition root.** It is the only place that reads `.env` and chooses the adapters. The `ChatPlatform` needs the client, so `main.py` creates the client first and then sets `client.use_cases`. `serve()` runs the client and uvicorn on one loop and stops the other when one ends.

## Domain rules (from `docs/Features.md`)

- **Subjects** (the user's change: "topics should be related to the channel subject ... the subject can be attached to one or many channels"): `SUBJECTS` in `.env` (`Psychology: 1, 2; Philosophy: 3`, `;` or new lines between subjects; `main.parse_subjects`) builds `Subjects`. A subject has one or many channels; a channel has one subject (refused otherwise, as are names differing only in case). A topic stores its subject's **name** and its server's ID, not a channel: it is sparked in every channel of its subject in its server. Each server has its own topics of a subject. Renaming a subject in `SUBJECTS` leaves its topics under the old name (documented). Features.md lists these as choices to confirm.
- **Conversation channels** are the voice channels in `SUBJECTS`, possibly in several servers. `require_conversation_channel` needs the ID listed and `ChannelKind.VOICE` (stage channels, text channels and threads don't count), and returns the channel and its subject. `/sparkconversation`, New topic and `/addtopic` work only in the chat of a listed voice channel; `interaction.channel_id` there is the voice channel's ID. Anyone who can see the channel may use them, in the call or not (a choice to confirm, in Features.md).
- **Random pick:** `SparkConversation` takes the approved topic IDs of the channel's subject in its server (`approved_ids(guild_id=, subject=)`), leaves out the last one sparked in *that channel* (`last_sparked`, the newest `topic_sparks` row with that `channel_id`) when there is more than one, picks with `choose`, and records a spark with its channel. Other channels of the subject don't count. Every spark is a row in `topic_sparks`; nothing else about "shown" is stored, and a topic may come again.
- **The topic card is public**, in the voice channel's chat, so the whole call sees it. Its buttons: Like and Dislike, labelled with the emoji and the topic's total count, and New topic. A reaction edits the card with the new counts and sends the member an ephemeral note saying what they chose.
- **Seeing a topic:** a member sees (GetTopicCard) and reacts to (ReactToTopic) an approved topic only if they can see a voice channel of its subject in its server (`access.can_see_subject`). Otherwise TopicNotFound or CannotViewChannel.
- **Reactions:** one per (user, topic), replaced by a new one (`record_reaction` upserts and retries once on an IntegrityError race). Unlike the reference project, there is no "must have been shown to you" rule, because the card is public.
- **Admins:** members who can see the server's admin channel, plus members with Manage Server (or Administrator) in the topic's server (`access.is_admin`, which takes only the server: a topic has no channel). The admin channel is the first, by ID, of `ADMIN_CHANNEL_IDS` in that server that is a text channel the bot can see and `@everyone` can't (`access.admin_channel`; `ChannelInfo.everyone_can_view`). One that `@everyone` can see is ignored, so a permissions mistake can't make every member an admin. The same rule covers the API's review and list routes.
- **Review:** Pending -> approved or rejected, final (`Topic.review` raises `TopicNotPending`). `save_review` is one `UPDATE ... WHERE status = 'pending'`, so of two admins acting at once the first wins and the second gets `TopicNotPending` with the stored status. Discord says **Accept**/**accepted**; the API, domain and database say **approve**/**approved**, as the user wrote each. They are the same verdict (`Verdict.APPROVE`).
- **/addtopic and the review card:** `/addtopic` (conversation channels only, checked before the card) answers with an ephemeral card naming the channel's subject, with **Add Topic**, **Submit Topic** and **Dismiss**, the labels the user asked for. The UI reads subjects from `client.subjects` for display only. Add Topic opens `AddTopicModal` (one paragraph field, 1-1000 characters, prefilled from the card); its submit edits the card (`response.edit_message`), and once the card has a topic `card_view` labels the button **Edit Topic** (`EDIT_LABEL`; same custom ID, `...:add`, so it is the same `CardButton`). The draft lives in the card's embed description (the placeholder sits in a "Still to write" field), read back with `Draft.of(interaction.message)`, so nothing is stored. Submit Topic (disabled until a topic is written) runs `SubmitTopic`; a refusal leaves the card as it is. `client.sent_drafts` (`SentDrafts`) claims a card's message ID before submitting, so a double click can't submit twice. `build_use_cases(client=...)` wraps `SubmitTopic` in `PostReviewCards`, for both containers, so API submissions get a card too: it runs `GetReviewCard` (allowed for the submitter and admins) and posts the card in `admin_channel_id`, logging failures, never raising. Accept/Reject run `ReviewTopic`, then `GetReviewCard` to redraw the card (green or red, "Accepted by"/"Rejected by", no buttons); on `TopicNotPending` (reviewed elsewhere) it redraws and says so. `on_ready` runs `check_admin_channels`, which logs each problem. Nothing about the card is stored; a card of a topic reviewed through the API keeps its buttons until clicked.
- **Text limits:** a topic is one text, 1-1000 characters after `clean_text` strips the ends; line breaks are kept. A subject's name is 1-100 characters after `clean_subject` collapses blank space. The database has matching CHECK constraints.

## discord.py details that matter here

- Every button is a `DynamicItem` (`ReactionButton`: `spark:react:<topic_id>:<like|dislike>`; `SparkButton`: `spark:new:<channel_id>`, the channel the card is in, since a topic has none: `topic_view(card, channel_id)`; `CardButton`: `spark:addtopic:<channel_id>:<add|submit|dismiss>`; `ReviewButton`: `spark:review:<topic_id>:<approve|reject>`), registered with `add_dynamic_items` in `setup_hook`. They keep working after restarts.
- **Send a view only from the module that handles its buttons.** `ViewStore.add_view` registers the DynamicItem class of every view sent (keyed by template, so another class with the same template would replace the handler), and keeps any view with plain custom-ID buttons in memory forever. That is why `ui/review.py`, not a driven adapter, posts the review card.
- **Modals are keyed by custom ID alone** in discord.py's view store, so `AddTopicModal` keeps the default random custom ID (a fixed one would mix members' forms). It has `MODAL_TIMEOUT` (1 hour) so unsent forms don't pile up; a form can't be sent after that or after a restart (the card keeps the draft). Its field uses `discord.ui.Label` (discord.py 2.6+).
- **Do not call `view.stop()` on these views** after sending them. The view store keeps no fully dynamic view anyway, and `ViewStore.remove_view` can pop the DynamicItems' patterns from the store and break every button.
- discord.py only logs exceptions from a DynamicItem's callback, so each callback catches `Exception` and calls `report_failure`. Slash command errors go through `tree.error`.
- `spark()` defers with `thinking=True`, publicly, then sends the card with `followup.send`; a refusal after that goes through `refuse`, which sends it ephemerally. `/sparkconversation` checks the channel against `conversation_channel_ids` *before* deferring, so that refusal is private. `react()` and `review()` defer the component update and then edit the card with `edit_original_response`.
- `tree.sync()` runs in `setup_hook` on every start; it replaces the bot's global commands, so it is idempotent. Both commands are `guild_only`.
- Intents: `guilds` and `members`. **Members is privileged** and must be turned on in the Developer Portal; without it discord.py raises `PrivilegedIntentsRequired`, which `main.main` turns into a message. `DiscordChatPlatform` uses the member cache and falls back to `fetch_member`. The bot never joins a call, so it needs no voice-states intent and no PyNaCl; `SparkClient.__init__` turns off discord.py's PyNaCl and davey warnings (`VoiceClient.warn_nacl`/`warn_dave`).
- Guild permissions: `member.guild_permissions.manage_guild` (True for the owner and Administrators); channel visibility: `channel.permissions_for(member).view_channel`. `kind_of` maps `discord.VoiceChannel` to VOICE and `discord.TextChannel` to TEXT (stage channels are `StageChannel`, so they map to neither).
- Permissions: interaction replies, followups and edits through a button's interaction need no channel permissions, so the voice channels need none beyond what members have. In the admin channel, which is private, the bot must be added and needs View Channels, Send Messages and Embed Links (`review.missing_permissions`). A private channel the bot isn't in reaches it named `___hidden___`.

## API details that matter here

- FastAPI app built by `create_app(use_cases, authenticator, is_bot_ready=client.is_ready)`. Until the client is ready every authenticated route answers 503, because channel and member checks would wrongly refuse. `/health` needs no token.
- Routes: `GET /channels`, `POST /topics` (201), `GET /topics/mine`, `GET /channels/{channel_id}/topics?status=`, `POST /topics/{topic_id}/approve`, `POST /topics/{topic_id}/reject`.
- Snowflakes go out as strings (`schemas.Snowflake`), come in as strings or numbers.
- `DomainError` -> JSON `{"detail", "error"}` via `errors.domain_error_handler`; 401 and 503 come from the `current_user` dependency.
- uvicorn runs with `log_config=None`, so it logs through the logging that `discord.utils.setup_logging()` sets up. Ctrl+C is caught by uvicorn, which ends `server.serve()`; `serve()` then closes the client.
- FastAPI's TestClient needs `httpx2` (a dev dependency); the runtime authenticator uses `httpx`.

## Database schema

Defined in `bot/adapters/driven/sqlalchemy/models.py`, created by `Database.open`:

- `topics`: `id` INTEGER PK, `guild_id`, `subject` (the subject's name, as in `SUBJECTS`), `text`, `status` ('pending'/'approved'/'rejected'), `submitted_by`, `submitted_at`, `reviewed_by`, `reviewed_at`. CHECKs on status, subject and text length, and that reviewer and review time are set exactly when not pending. Indexes on (`guild_id`, `subject`, `status`) and `submitted_by`.
- `topic_sparks`: `id` INTEGER PK, `topic_id` FK to `topics`, `channel_id` (where it was sparked), `sparked_by`, `sparked_at`. Indexes on `topic_id` and (`channel_id`, `id`), for the newest spark of a channel.
- `topic_reactions`: PK (`user_id`, `topic_id`), FK `topic_id` to `topics`, `reaction` ('like'/'dislike'), `reacted_at`. Index on `topic_id`.

Discord IDs are BIGINT. Every time is UTC from the database's `CURRENT_TIMESTAMP` (set explicitly on update, for `reviewed_at` and `reacted_at`), stored by SQLite as text like `2026-12-19 09:30:00`; the read side parses it with `datetime.fromisoformat` and attaches UTC. Rows are never deleted.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `SUBJECTS` (`main.parse_subjects`; the older `CONVERSATION_CHANNEL_IDS` alone gets a message saying to move to it), and optionally `ADMIN_CHANNEL_IDS` (one per server; empty means no review cards; a conversation channel can't be one), `DATABASE_PATH` (default `bot.db`), `API_HOST` (default `127.0.0.1`) and `API_PORT` (default 8000; `main.parse_port`). `.env.example` documents them. Environment variables win over the file. `.env` is read from the project folder (beside `main.py`); `DATABASE_PATH` is relative to the working directory.
- **Profiles** (the dev environment): `--profile NAME` (main.py and the seed script) reads only `.env.NAME`, never `.env`, and defaults the database to `bot-NAME.db`. There is no separate template: `.env.dev` is copied from `.env.example`. A profile may use the same `DISCORD_TOKEN` and channels as `.env`; `check_separate` refuses only a profile whose resolved database path equals `.env`'s (main.py and the seed script). With a shared token, only one copy may be online at a time (both would answer every member); Develop.md says so and offers an optional test bot (own application, test server, `API_PORT=8001`) for running both. `load_settings` takes `environ` and `directory` so tests don't touch `os.environ`; nothing calls `load_dotenv`.
- **Debugging uses `.env.dev`.** VS Code's Python debugger injects an env file into the process (`${workspaceFolder}/.env` by default), and environment variables win over the settings file, so every configuration in `.vscode/launch.json` sets `"envFile": "${workspaceFolder}/.env.dev"` (the bot also gets `--profile dev`), and `.vscode/settings.json` sets `python.envFile` to `.env.dev` and `python.terminal.useEnvFile` to false. There is no launch configuration for the real `.env`; run it with `uv run main.py`. `tests/test_dev_environment.py` checks this.
- API callers send Discord tokens, so the API must only be exposed through HTTPS: Deploy.md puts nginx with certbot in front of `127.0.0.1:8000`.
- The deployment target is **Ubuntu 20.04.6 LTS**. Its system Python is 3.8, so Deploy.md provisions Python 3.14 through uv (`uv python install`), not apt.
