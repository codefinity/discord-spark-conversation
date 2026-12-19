# Develop

The dev profile runs the bot with its own settings, in `.env.dev`, and its own database, `bot-dev.db`. It can use the same bot and the same channels as `.env`. You can try changes, debug, and add or delete test data without touching the real database, `bot.db`. The dev profile never reads `.env`, and never opens the database that `.env` uses.

**Run one copy at a time.** With the token in `.env`, the dev profile goes online as the real bot, with another database. Two copies online with the same token would both answer every member. So stop the real bot, on your computer or on the server, before you start the dev profile, and start the real bot again when you're done. While the dev profile runs, members who use the bot get the topics in `bot-dev.db`, and their sparks and reactions are recorded there. To run both at once, give the dev profile a bot of its own, as in [Use a test bot](#use-a-test-bot).

First follow [Install](Install.md) steps 1 to 3, so that uv, the code and the libraries are in place.

## 1. Create the .env.dev file

Copy `.env.example` to `.env.dev`:

```sh
cp .env.example .env.dev               # macOS or Linux
Copy-Item .env.example .env.dev        # Windows PowerShell
```

Then fill in:

| Setting | What to put |
|---|---|
| `DISCORD_TOKEN` | The bot's token: the same as in `.env`, or a test bot's. |
| `SUBJECTS` | The subjects and voice channels to try, as in [Configure](Configure.md#5-fill-in-the-env-file): the same as in `.env`, or some of them, or a test server's. Give a subject two channels to see them share its topics. |
| `ADMIN_CHANNEL_IDS` | The admin channel, where review cards appear: the same as in `.env`, or a private channel of your own to keep test cards out of the admins' way (see [Configure](Configure.md#4-create-the-admin-channel)). |
| `DATABASE_PATH` | Leave it commented out. The dev profile then uses `bot-dev.db`. Any file will do except the database that `.env` uses. |
| `API_PORT` | Leave it out, for `8000`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
SUBJECTS=Psychology: 123456789012345678, 234567890123456789; Philosophy: 345678901234567890
ADMIN_CHANNEL_IDS=456789012345678901
```

Git ignores `.env.dev`, as it does `.env`, so the token stays on your computer.

The bot and the seed script refuse to use the dev profile if `.env.dev` names the same database as `.env`.

## 2. Add topics to the dev database

```sh
uv run python -m scripts.seed_topics --profile dev
```

- This adds the topics in `scripts/topics.json` to `bot-dev.db`, for each of its subjects (Psychology, Philosophy, Public Speaking) that `.env.dev`'s `SUBJECTS` lists with the same name. They are added approved, with the bot recorded as their submitter and approver. The script names the subjects it left out.
- To add only some subjects, name them: `uv run python -m scripts.seed_topics --profile dev --subject Psychology`.

- Running it again adds only the topics a subject doesn't have yet.
- The bot can be running or stopped.

You can also suggest topics with `/addtopic` and accept them, as in step 4, or through the API, as in step 5.

## 3. Run the bot with the dev profile

Stop the real bot first, if it uses the same token. Then:

```sh
uv run main.py --profile dev
```

Its first log line shows which settings and database it uses:

```
[2026-12-19 09:30:00] [INFO    ] __main__: Settings from .env.dev; database C:\...\discord-spark-conversation\bot-dev.db
```

When it is ready, it logs `Uvicorn running on http://127.0.0.1:8000` for the API, `Serving conversation channel '<name>' in '<server>', subject '<subject>'` for each conversation channel in `.env.dev`, and `Admins review topics in '<name>' in '<server>'` for each admin channel.

In VS Code, open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)** and press **F5**. You can set breakpoints in the code. Debugging always uses `.env.dev`: the project's VS Code settings load it in place of `.env`, which VS Code would otherwise load. [Install](Install.md#run-it-from-vs-code) explains the setup.

To stop it, press **Ctrl+C** in the terminal, or **Shift+F5** in VS Code. Restart it after you change the code or `.env.dev`.

## 4. Try it in Discord

- Open a conversation voice channel's chat: click the speech-bubble icon next to its name. You don't have to join the call.
- Type `/sparkconversation`. The bot posts a topic card of the channel's subject for everyone in the chat, with 👍, 👎 and **New topic** buttons. Click 👍: the count on the button goes up, and the bot tells you, only you, that it recorded your like. Click 👎 to change your mind. **New topic** posts another card, never the topic just shown when the subject has others.
- Type `/addtopic`. The private card names the channel's subject. Click **Add Topic**, write a topic in the form and send it: the card shows your draft, and the button reads **Edit Topic**. Click **Submit Topic**. The card says it was sent, and the review card appears in the admin channel. Click **Accept**: the review card shows who accepted it, and the topic is among the subject's topics in the dev database. **Dismiss** closes the card without sending anything.
- In a text channel, or a voice channel that isn't in `SUBJECTS`, both commands answer only you that this isn't a conversation channel.
- To check that subjects keep their topics apart, give two voice channels different subjects, and spark a conversation in each: each card shows its own subject. Give a third channel the same subject as the first: `/sparkconversation` there picks among the same topics.

The topics, sparks and reactions are in `bot-dev.db` only; the real bot never shows them.

## 5. Try the API

The dev API's documentation is at <http://localhost:8000/docs>, or at the port in `API_PORT`. Get a token as described in [API](API.md#get-a-token-in-your-browser). The token must be issued for the application whose bot token is in `.env.dev`: with the token in `.env`, that is the real bot's application. The redirect you add in the Developer Portal must be the dev API's `/docs` address.

## Start afresh

To empty the dev database, stop the bot and delete `bot-dev.db` and the files beside it:

```sh
rm -f bot-dev.db bot-dev.db-wal bot-dev.db-shm                # macOS or Linux
Remove-Item bot-dev.db* -ErrorAction SilentlyContinue         # Windows PowerShell
```

This forgets every topic, spark and reaction in the dev database. The real `bot.db` is not touched. The bot creates a new, empty database when it starts; run step 2 again to add the starter topics.

## Use a test bot

To run the dev profile while the real bot runs, for example once it is deployed, give the dev profile a bot of its own in a test server:

1. **Create a test server.** In Discord, click **+** (**Add a Server**) at the bottom of the server list, then **Create My Own**, and give it a name. Create a voice channel for each conversation channel you want to try, and a private text channel for the review. You own the server, so you are an admin there.
2. **Create the test bot.** In the [Discord Developer Portal](https://discord.com/developers/applications), create a second application, as in [Configure](Configure.md#1-create-the-bot-in-discord) step 1: copy its Application ID, reset and copy its token, and turn on **Server Members Intent**. Invite it to the test server with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server) step 2, using the test application's ID, and add it to the private review channel.
3. **Change `.env.dev`.** Put in the test bot's token and the test server's channel IDs, and set `API_PORT=8001`, so that the test bot's API and the real bot's can both run on this computer.
4. **Add topics** with the seed script, as in step 2: `.env.dev` lists the test server's channels under their subjects.
5. **API tokens** must be issued for the test application: add `http://localhost:8001/docs` to its redirects, and use its ID in the authorization link.

A test server also lets you try things you wouldn't do to real members, such as making a voice channel private to check that members can't spark or react to its topics, or making the admin channel visible to `@everyone` to check that the bot ignores it.

## Run the tests

```sh
uv run pytest
```

The tests need neither `.env` nor `.env.dev`. They connect to nothing, and use temporary databases. In VS Code, the **Run tests** launch configuration runs them in the debugger.

## Other profiles

`--profile NAME` reads `.env.NAME`, and uses the database `bot-NAME.db` unless `DATABASE_PATH` says otherwise. So you can have more than one, such as `--profile staging`. Profile names use lowercase letters, digits, `-` and `_`. Every profile must have a database of its own, different from the one `.env` uses.

Without `--profile`, the bot reads `.env`, as on the server.

## Messages

| Message | What to do |
|---|---|
| `There is no .env.dev file for the dev profile. ...` | Do step 1. The file must be in the project folder, beside `main.py`. |
| `.env.dev uses the same database as .env ...` | Remove `DATABASE_PATH` from `.env.dev`. |
| `Conversation channel <ID> of subject '<subject>' in SUBJECTS is not a voice channel the bot can see` | Check the ID, that it is a voice channel, and that the bot in `.env.dev` is in that channel's server. |
| `Admin channel ...` or `... has no admin channel` | See the admin channel's messages in [Configure](Configure.md#7-check-the-settings). |
| `The bot can't see channel <ID>. ...` (seeding) | The bot in `.env.dev` isn't in that channel's server, or the ID is wrong. |
| `Channel <ID> ('<name>') is not a voice channel.` (seeding) | A subject in `SUBJECTS` lists a channel that isn't a voice channel. Copy the voice channel's ID, not its server's or a text channel's. |
| `The file has no topics about '<subject>'. ...` (seeding) | `--subject` names a subject the file doesn't have. Use one the message lists, in quotes if it has spaces. |
| `None of the file's subjects (...) is in SUBJECTS (...)` (seeding) | Name a subject in `.env.dev` the same as one in the file, or seed your own file. |
| `[Errno 10048]` (Windows) or `[Errno 98] ... address already in use` | Another program, or the real bot, uses the API's port. Stop it, or set another `API_PORT` in `.env.dev`. |
| A command answers twice, or a copy of the bot logs that an interaction was already acknowledged | Two copies of the bot run with the same token. Stop one. |
