# Technologies

## Language
Python 3.14 (pinned in .python-version)

## Package and environment manager
uv

## Libraries
- discord.py: receives slash commands and button clicks from Discord, and reads its channels and members
- FastAPI: the REST API's routes, request checking and its documentation at /docs
- uvicorn: serves the API, in the same process and event loop as the Discord client
- httpx: asks Discord whose OAuth2 token an API caller sent
- SQLAlchemy (async ORM): the write side of the database
- aiosqlite: async access to SQLite, for SQLAlchemy and for the read side's plain SQL
- python-dotenv: loads the settings from the .env file

## Testing
pytest, with httpx2 for FastAPI's test client

## UI
Discord embeds, buttons, slash commands (/sparkconversation, /addtopic), a pop-up form (modal) and ephemeral (private) cards and replies, used in the chat of voice channels

## Database
SQLite, in write-ahead-logging mode. The write side (SQLAlchemy) owns the schema; the read side reads it with plain SQL. It can be replaced with Postgres later without changing the core (see Architecture.md).

## Configuration
A .env file holding the bot token, the subjects with their conversation voice channels' IDs, the admin channels' IDs, and optionally the database path and the API's address and port. `.env.example` lists the settings. The dev profile reads `.env.dev` instead (see Develop.md).

## Deployment
Ubuntu 20.04.6 LTS server. Its system Python is 3.8, so Python 3.14 is installed through uv (`uv python install`), not apt. The API sits behind nginx with HTTPS.
