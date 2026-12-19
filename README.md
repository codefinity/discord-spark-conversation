# Spark conversation bot for Discord

This Discord bot gets people talking in voice channels. In a voice channel's chat, a member types **`/sparkconversation`**, and the bot shows everyone in the channel a card with a topic to talk about, picked at random from that channel's topics. Members like or dislike the topic with the 👍 and 👎 icons on the card. Members suggest new topics with **`/addtopic`**, or through the bot's API, and the server's admins accept them before they are ever picked.

## How it works

1. Members are together in a voice channel, such as 🔊 Lounge. One of them opens the channel's chat (the speech-bubble icon next to its name) and types **`/sparkconversation`**.
2. The bot posts a **topic card** in that chat, for everyone: the topic, who suggested it, and three buttons: **👍** and **👎**, each with how many members chose it, and **New topic**.
3. A member clicks 👍 or 👎. The bot records their reaction, and the card's counts change. Only they see a note saying what they chose. They can change their mind.
4. **New topic** posts another card from the same channel. The bot picks at random, but never the topic the channel had just before, so New topic always brings a new one.

Each voice channel has its own topics. `/sparkconversation` in 🔊 Lounge only ever picks topics suggested for 🔊 Lounge.

## Suggesting and accepting topics

1. In a voice channel's chat, a member types **`/addtopic`**. A card appears in the chat, only for them, with **Add Topic**, **Submit Topic** and **Dismiss**. **Add Topic** opens a pop-up form, where they write the topic; the card then shows it. **Submit Topic** sends it for review.
2. A **review card** appears in the server's **admin channel**, a private text channel that only the admins see. It shows the topic and who suggested it, with **Accept** and **Reject** buttons.
3. An admin clicks **Accept**, and the topic becomes one of the channel's topics: `/sparkconversation` can pick it from then on. **Reject** means it is never picked. The card then says who reviewed it.

The admins are the members who can see the admin channel, and the members with the **Manage Server** permission. The server's owners choose them with the channel's permissions.

The bot also runs a small REST API for the same steps from other programs. Callers prove who they are with their own Discord login: a Discord OAuth2 access token for the bot's application.

- **Submitters**: anyone who can see a conversation channel can submit topics to it (`POST /topics`) and follow their review (`GET /topics/mine`). Their topics get a review card too.
- **Admins** list the topics waiting for review and approve or reject them (`POST /topics/{id}/approve` or `/reject`).

[API](docs/API.md) describes every route and how to get a token. The API also serves interactive documentation at `/docs`.

## Limitations

- The commands work in the chat of the voice channels listed in the bot's settings, not in text channels.
- A review is final: an accepted topic can't be withdrawn, and a rejected one can't be accepted later.
- A member who suggests a topic isn't told when it is accepted or rejected.
- The `/addtopic` draft lives only in its card: it is lost if the member dismisses the card before submitting. The pop-up form must be sent within an hour of opening it, and before the bot restarts.

## What the bot stores

The bot keeps a small SQLite database with three tables: the topics and their review, each time a topic was sparked (by whom and when), and each member's like or dislike. It stores Discord user, server and channel IDs, never names, messages or tokens.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, choose the voice channels, create the admin channel and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server, with the API behind HTTPS.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync                          # install Python 3.14 if needed, and the dependencies
uv run pytest                    # run the tests (they don't connect to Discord)
uv run main.py                   # run the bot and its API (needs a .env file)
uv run main.py --profile dev     # run with .env.dev and its own database, bot-dev.db
```

[Develop](docs/Develop.md) sets up the dev profile: the bot with its own settings and its own database, so you can try changes without touching the real database.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the choices made, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design with CQRS that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
- [API](docs/API.md): the REST API.
