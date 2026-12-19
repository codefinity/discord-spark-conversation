# Architecture

This bot follows the architecture of the knowledge bot (`discord-knowledge-bot`): a hexagonal design, with commands and queries kept apart (CQRS).

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
Discord ──┐                                                ┌── Discord (channels, members, permissions)
          ├─> Driving adapters -> Core -> Driven adapters ─┤
REST API ─┘                                                ├── Write side: SQLAlchemy ─┐
                                                           └── Read side: plain SQL ───┴─ one SQLite database
```

The core never imports `discord`, `fastapi`, `starlette`, `httpx`, `uvicorn`, `sqlalchemy`, `aiosqlite` or `sqlite3`. `tests/test_architecture.py` checks this.

## Driving Adapters

There are two, and both call the core only through driving ports. They never import use case classes, driven ports or driven adapters; only `main.py` does.

### Discord (`adapters/driving/discord/`)

- `client.py`: the client. `setup_hook` registers the buttons and syncs `/sparkconversation` and `/addtopic` with Discord; `on_ready` logs which conversation channels it can see, with their subjects, and what keeps an admin channel from working.
- `ui/spark.py`: `/sparkconversation`, the topic card, its 👍 and 👎 buttons (`ReactionButton`) and New topic (`SparkButton`).
- `ui/add_topic.py`: `/addtopic`, its private card (`CardButton`: Add Topic, Submit Topic, Dismiss), the pop-up form (`AddTopicModal`), and `SentDrafts`.
- `ui/review.py`: the review card in each admin channel, its Accept and Reject buttons (`ReviewButton`), `PostReviewCards`, and `check_admin_channels`.
- `ui/messages.py`: replies, and `explain()`, which turns every `DomainError` into a message.

Every button is a `DynamicItem` whose custom ID carries what it acts on (`spark:react:<topic_id>:<like|dislike>`, `spark:new:<channel_id>`, `spark:addtopic:<channel_id>:<add|submit|dismiss>`, `spark:review:<topic_id>:<approve|reject>`), registered in `setup_hook`, so buttons keep working after a restart. A New topic button names the channel its card is in, because a topic is sparked in every channel of its subject.

**The /addtopic card** is an ephemeral message that holds the draft itself, as its embed's description: nothing is stored until Submit Topic runs `SubmitTopic`. Add Topic opens the form, filled from the card; sending the form edits the card, and Add Topic then reads Edit Topic (the same button and custom ID, with another label). `SentDrafts` (on the client) remembers which cards were submitted, so a second click doesn't submit twice.

**The review card.** The card is Discord's business, so the core's `SubmitTopic` doesn't post it: `main.py` wraps it in `PostReviewCards` (`ui/review.py`), a `SubmitTopicUseCase` that submits, then asks `GetReviewCard` for the card and where it goes, and posts it. Both containers (Discord and API) get the wrapped use case. A failure to post is logged, never raised. The card is posted by the module that handles its buttons, because discord.py registers the DynamicItem class of every view it sends.

### REST API (`adapters/driving/api/`)

FastAPI, served by uvicorn in the same process and event loop as the Discord client.

- `auth.py` finds out who is calling from their Discord OAuth2 access token, by asking Discord (`GET /oauth2/@me`). It accepts only tokens issued for the bot's own application with the `identify` scope, and keeps the answer for 5 minutes. This is authentication only: it yields a Discord user ID.
- `app.py` holds the routes. Each one turns the request into a driving port's request type, with the caller's user ID as `actor_id`.
- `errors.py` turns each `DomainError` into an HTTP status and message.

Authorization is not decided here: whether the caller may submit for a channel's subject or approve a topic is checked by the use cases, through the `ChatPlatform` port.

## Core

- `domain/`: the topic (`Topic`, `NewTopic`), its status, reactions and verdicts, the rule for its text (`clean_text`), and its review (`Topic.review`, which refuses a second review). `subject.py` holds `Subjects`: the subject of each conversation channel, from the `SUBJECTS` setting (a subject has one or many channels; a channel has one subject). `errors.py` holds the `DomainError` types.
- `ports/`: the interfaces the core defines. Every method is async, because discord.py and FastAPI run on asyncio.
  - `driving/commands/`: `conversation.py` (SparkConversation, ReactToTopic) and `curation.py` (SubmitTopic, ReviewTopic).
  - `driving/queries/`: `conversation.py` (GetTopicCard, ListConversationChannels) and `curation.py` (GetReviewCard, ListChannelTopics, ListMyTopics), with their read models.
  - `driven/`: write side `TopicRepository`, `TopicSparks`, `TopicReactions`; read side `TopicReader`; and `ChatPlatform` (Discord's text and voice channels, and what a member may do there).
- `use_cases/`: one folder per use case, split like the driving ports. `access.py` holds the checks they share: is this a conversation channel (a voice channel in `SUBJECTS`) and what is its subject, can the member see it, can the member see any channel of a subject, which is the server's admin channel, is the member an admin.

## Commands and Queries (CQRS)

| | Commands | Queries |
|---|---|---|
| Driving ports | `ports/driving/commands/` | `ports/driving/queries/` |
| Driven ports | `TopicRepository`, `TopicSparks`, `TopicReactions` | `TopicReader` (and `ChatPlatform`) |
| Adapter | `adapters/driven/sqlalchemy/`: **SQLAlchemy ORM**, async | `adapters/driven/sqlite/`: **plain SQL** with aiosqlite |
| Works with | domain entities (`Topic`) | read models (frozen dataclasses defined with the query ports) |

- **Commands** change the database through the write side and return at most what the caller needs to reply: `SubmitTopic` the new topic's ID, `SparkConversation` the ID of the topic to show (or None). The caller then asks a query for anything it displays: after `SparkConversation` and `ReactToTopic`, the Discord UI runs `GetTopicCard`; after `SubmitTopic` and `ReviewTopic`, `GetReviewCard`.
- **Queries** never change anything. They read through `TopicReader` or ask Discord, and return read models, never domain entities. The read side's connection is opened with `PRAGMA query_only`, so SQLite itself refuses a write from it.
- Commands never use `TopicReader`, and queries never use the write side's ports. The write side never imports `aiosqlite` or `sqlite3`, and the read side never imports `sqlalchemy`. `tests/test_architecture.py` checks all four.
- Both sides use **one database**. There is no separate read database and no command bus: the read side's SQL reads the tables the write side keeps, and the `DiscordUseCases` and `ApiUseCases` containers play the part of a bus.
- **The write side owns the schema.** The tables are the SQLAlchemy models in `adapters/driven/sqlalchemy/models.py`; `Database.open` creates any that are missing at start-up. The read side's SQL in `adapters/driven/sqlite/topic_reader.py` must follow them; `tests/test_sqlite_topic_reader.py` runs it against tables the write side created.

## Rules that live in the core

- A topic belongs to a subject in a server. It is sparked in the channels of its subject in that server, only if it is approved, and only for a member who can see the channel.
- The pick is random among the approved topics of the channel's subject in the channel's server, leaving out the one sparked last in that channel when there is more than one (`SparkConversation`, with `TopicSparks.last_sparked`). The random choice is injected, so tests can predict it.
- A member sees and reacts to an approved topic only if they can see a voice channel of its subject in its server (`access.can_see_subject`). One reaction per member and topic; a new one replaces it.
- Anyone who can see a conversation channel may submit a topic for its subject. Only an admin of the topic's server may review it or list a subject's topics: a member who can see the server's admin channel, or who has Manage Server (`access.is_admin`).
- A server's admin channel is the first, by ID, of `ADMIN_CHANNEL_IDS` that is a text channel in that server, that the bot can see, and that `@everyone` can't (`access.admin_channel`).
- The review card is shown to the topic's submitter, to post it, and to admins; anyone else is told there is no such topic (`GetReviewCard`).
- A review is final. If two admins review at once, the first wins: `save_review` only changes a topic that is still pending, in one `UPDATE`.

A button or an API route alone proves nothing: every check runs in the use case.

## Driven Adapters

- Discord (`adapters/driven/discord/`): implements `ChatPlatform` with discord.py. Only `discord.VoiceChannel` and `discord.TextChannel` are known (as `ChannelKind.VOICE` and `TEXT`). `member_access` with no channel gives the server's permissions alone, for the admin check.
- SQLAlchemy (`adapters/driven/sqlalchemy/`): the write side. `database.py` opens the async engine (SQLite through aiosqlite, with foreign keys and write-ahead logging on), `models.py` is the schema, and one module per write port.
- SQLite (`adapters/driven/sqlite/`): the read side, plain SQL with aiosqlite.

To move to Postgres: point the SQLAlchemy engine at Postgres (the models already compile for it), and add a read-side adapter for Postgres with the same SQL. The core does not change.

## Composition Root

`main.py` reads `.env` (including `SUBJECTS`, which `parse_subjects` turns into `Subjects`), opens the database (write side first, because it creates the tables), builds the adapters, passes them to the use cases (`build_use_cases`, which also wraps `SubmitTopic` in the Discord UI's `PostReviewCards`), and runs the Discord client and the API together until either stops. It is the only file that knows which adapters are in use.

## Data Ownership

Discord owns servers, channels, members, roles and permissions. The bot asks Discord each time instead of keeping a copy. Which subject each channel has is a setting (`SUBJECTS` in `.env`), not data. The database stores only what neither knows:

- `topics`: each topic, its subject (by name) and server, who suggested it and when, and its review (status, reviewer, when);
- `topic_sparks`: each time a topic was sparked, in which channel, by whom and when;
- `topic_reactions`: each member's reaction to each topic, and when.

Discord IDs are BIGINT. Times are UTC, from the database's `CURRENT_TIMESTAMP`. Rows are never deleted.

## Folder Layout

```
bot/
  core/
    domain/            # topic.py (entity, rules), subject.py (Subjects), errors.py
    ports/
      driving/
        commands/      # conversation.py, curation.py
        queries/       # conversation.py, curation.py (with the read models)
      driven/          # write side, read side, ChatPlatform
    use_cases/         # access.py, shared checks
      commands/        # one folder per command
      queries/         # one folder per query
  adapters/
    driving/
      discord/         # client.py, use_cases.py (DiscordUseCases)
        ui/            # spark.py, add_topic.py, review.py, messages.py
      api/             # app.py, auth.py, errors.py, schemas.py, use_cases.py (ApiUseCases)
    driven/
      discord/         # ChatPlatform implementation
      sqlalchemy/      # write side: database.py, models.py (schema), repositories
      sqlite/          # read side: topic_reader.py (plain SQL)
main.py                # composition root
scripts/seed_topics.py # operator tool (its own composition root)
```
