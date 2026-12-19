# Install

This guide installs the bot on your own computer and runs it there, to try it out or to work on it. To keep the bot running day and night on a server, follow [Deploy](Deploy.md) instead.

## What you need

- A computer running Windows, macOS or Linux, with an internet connection.
- The bot set up in Discord, as described in [Configure](Configure.md), steps 1 to 4.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the bot's libraries. You don't need to install Python yourself.

## 1. Install uv

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On macOS or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then check that uv works: `uv --version`.

## 2. Get the code

Clone the repository, or copy the project folder to your computer, and open a terminal in that folder.

## 3. Install Python and the libraries

```sh
uv sync
```

This downloads Python 3.14 if your computer doesn't have it, creates a `.venv` folder in the project, and installs discord.py, FastAPI, uvicorn, SQLAlchemy, aiosqlite, httpx, python-dotenv and the test tools into it. To install only what the bot needs to run, use `uv sync --no-dev`.

## 4. Create the .env file

```sh
cp .env.example .env               # macOS or Linux
Copy-Item .env.example .env        # Windows PowerShell
```

Then fill in the values, as described in [Configure](Configure.md#5-fill-in-the-env-file).

## 5. Add the starter topics (optional)

`scripts/topics.json` holds 10 topics for each of three subjects: **Psychology**, **Philosophy** and **Public Speaking**. The seed script adds them, already approved, to the subjects of the same name in `SUBJECTS` (ignoring case):

```sh
uv run python -m scripts.seed_topics                                       # every subject in SUBJECTS that the file has
uv run python -m scripts.seed_topics --subject Psychology                  # only Psychology
uv run python -m scripts.seed_topics --subject Psychology --subject "Public Speaking"
```

- A subject of the file that isn't in `SUBJECTS` is left out, and the script says so. To add those topics to a subject with another name, rename it in a copy of the file.
- The script asks Discord for the server of each of the subject's channels with `DISCORD_TOKEN`, checks that they are voice channels, and records the bot itself as the topics' submitter and approver. Without a token, pass the server's ID and a Discord user ID instead: `--guild-id <server ID> --author-id <user ID>`.
- Running it again adds only the topics the subject doesn't have yet. You can add your own file with the same layout, `[{"subject": "...", "topics": ["...", ...]}]`: `uv run python -m scripts.seed_topics my-topics.json`.

## 6. Run the bot

```sh
uv run main.py
```

The bot logs its progress in the terminal. When it is ready, it logs `Uvicorn running on http://127.0.0.1:8000` for the API, and `Serving conversation channel '<name>' in '<server>', subject '<subject>'` for each conversation channel.

To check that it works:

1. Open one of the conversation voice channels' chat in Discord (the speech-bubble icon next to its name).
2. Type `/addtopic`. On the card, click **Add Topic**, write a topic in the form and send it, then click **Submit Topic**. Its review card appears in the admin channel: click **Accept**. To accept, you must be an admin: able to see the admin channel, or with Manage Server in that server. You can also do this through the API: open <http://127.0.0.1:8000/docs>, get a token as described in [API](API.md#get-a-token-in-your-browser), and use `POST /topics`, then `POST /topics/{id}/approve`.
3. In the voice channel's chat, type `/sparkconversation`. The bot posts a topic card of the channel's subject for everyone. Click 👍 or 👎, then **New topic**. If the subject has another channel, `/sparkconversation` there picks among the same topics.

The bot creates its database, `bot.db`, in the project folder, unless `DATABASE_PATH` says otherwise. To stop the bot, press **Ctrl+C**. This stops the API too.

Run only one copy of the bot with the same token: two copies would both answer every member. To try changes without touching the real database, use the dev profile, as in [Develop](Develop.md).

### Run it from VS Code

You can run the bot in VS Code's debugger, to stop at breakpoints. The debugger always uses the dev profile: the settings in `.env.dev` and the database `bot-dev.db`, never `.env` and `bot.db`. So first create `.env.dev`, as in [Develop](Develop.md#1-create-the-envdev-file).

1. Install the **Python** extension (it adds the Python Debugger).
2. Run `uv sync` once, so that the `.venv` folder exists.
3. Open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)**, and press **F5**.

VS Code's Python debugger puts the variables of an env file into the program's environment, and environment variables win over the bot's settings file. By default that file is `.env`, so the project's `.vscode/launch.json` and `.vscode/settings.json` name `.env.dev` instead. Keep them that way.

## Run the tests

```sh
uv run pytest
```

The tests don't connect to Discord and don't need a `.env` file. The database tests use temporary SQLite files.

## Update the bot

```sh
git pull
uv sync
uv run main.py
```

The bot adds any new table to an existing database when it starts. It doesn't change tables that already exist.
