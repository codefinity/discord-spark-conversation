# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, choose the subjects and their voice channels, create a channel for the admins, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2, and for API tokens (see [API](API.md#authentication)).
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, under **Privileged Gateway Intents**, turn on **Server Members Intent** and click **Save Changes**. The bot needs it to check which channels each member can see, and who is an admin. Leave the other two intents off.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=19456
```

Choose your server and click **Authorize**. If you will have conversation channels in several servers, open the link once for each server.

The link asks for three permissions (the number 19456 at its end) and the `applications.commands` scope, which lets the bot add `/sparkconversation` and `/addtopic`:

- **View Channels**, to see the voice channels and the admin channel.
- **Send Messages** and **Embed Links**, to post review cards in the admin channel (step 4).

The bot needs nothing more. The topic cards, the `/addtopic` card and every reply are answers to a member's own command or click, which Discord lets a bot send without channel permissions. The bot never joins a call: it doesn't need **Connect** or **Speak**, nor the **Message Content Intent**. Don't give it **Administrator**.

## 3. Choose the subjects and their channels

Topics are grouped by **subject**, such as Psychology or Philosophy: "How do you deal with sadness?" is a Psychology topic. A **conversation channel** is a voice channel with a subject. A subject can have one or many channels: if 🔊 Lounge and 🔊 Calm corner are both Psychology channels, `/sparkconversation` in either picks among the Psychology topics, and a topic suggested in one can be sparked in both.

1. Decide on the subjects, and which voice channels each one has. A channel has one subject.
2. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
3. Right-click each voice channel and choose **Copy Channel ID**. You list them under their subjects in `SUBJECTS`, in step 5.

Members use `/sparkconversation` and `/addtopic` in the voice channel's **chat**: click the speech-bubble icon next to the channel's name (or open the call and its chat panel). Everyone who can see the channel can spark conversations and suggest topics there; Discord's own permissions decide who that is. Members need the **Use Application Commands** permission there, which `@everyone` has by default.

## 4. Create the admin channel

When a member suggests a topic with `/addtopic` (or through the API), its review card appears in the admin channel of the server, with **Accept** and **Reject** buttons. **Whoever can see this channel is an admin**: they may accept or reject the server's topics, from the card or through the API. Members with **Manage Server** are admins too.

1. Create a **text** channel for the review, such as #topic-review, and turn on **Private Channel**. When Discord asks whom to add, add your admins' role and the bot (its role has the bot's name).
2. Check that the bot has **View Channels**, **Send Messages** and **Embed Links** there (**Edit Channel > Permissions**). The invite in step 2 gives them for the whole server, but a private channel stays hidden from the bot until you add it.
3. Right-click the channel and choose **Copy Channel ID**. This is your `ADMIN_CHANNEL_IDS`. If you have conversation channels in several servers, create one admin channel in each, and list them all.

To make someone an admin, give them a role that can see the channel. Keep the channel hidden from `@everyone`: the bot ignores an admin channel that `@everyone` can see, and logs why, because every member would be an admin. It checks only `@everyone`: if a role that every member has can see the channel, all those members are admins.

Without an admin channel, `/addtopic` still works, but its topics get no review card: admins review them through the API.

## 5. Fill in the .env file

The bot reads its settings from a file named `.env` in the bot's folder, beside `main.py`. Copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `SUBJECTS` | Yes | Each subject from step 3: its name, a colon, and its voice channels' IDs separated by commas. Put a semicolon between subjects. A name may have spaces, but no `:` or `;`, and is at most 100 characters. One subject with one channel is fine. |
| `ADMIN_CHANNEL_IDS` | No | The admin channels' IDs from step 4, one per server, separated by commas. Without it, topics get no review card. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The folder must exist. SQLite also keeps two files beside it while the bot runs, ending in `-wal` and `-shm`. |
| `API_HOST` | No | The address the API listens on. The default, `127.0.0.1`, accepts requests from this computer only. |
| `API_PORT` | No | The API's port. The default is `8000`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
SUBJECTS=Psychology: 123456789012345678, 234567890123456789; Philosophy: 345678901234567890
ADMIN_CHANNEL_IDS=456789012345678901
DATABASE_PATH=/opt/sparkbot/bot.db
```

With many subjects, you may put each on its own line, inside double quotes:

```sh
SUBJECTS="Psychology: 123456789012345678, 234567890123456789
Philosophy: 345678901234567890
Public Speaking: 567890123456789012"
```

- A subject's name appears on the cards, and is how its topics find it: if you rename a subject, even only its case, its topics stay under the old name, and no channel sparks them. Moving a channel to another subject is fine: the channel then sparks that subject's topics.
- Each server has its own topics. A subject with channels in two servers has separate topics in each, reviewed by each server's admins.
- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- API callers send their Discord tokens, so don't expose the API to a network without HTTPS. Keep `API_HOST=127.0.0.1` and put a reverse proxy with HTTPS in front of it, as in [Deploy](Deploy.md#7-put-the-api-behind-https).
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.

## 6. Allow API tokens

Submitters and admins call the API with a Discord token issued for the bot's application. To let them get one in their browser, add a redirect under **OAuth2 > Redirects** in the Developer Portal: the API's documentation page, such as `http://localhost:8000/docs`. [API](API.md#get-a-token-in-your-browser) has the steps.

## 7. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is beside `main.py`. |
| `SUBJECTS must list each subject with its conversation voice channels. ...` | The message says what is wrong. Write `Name: ID, ID; Name: ID`, with only digits in the IDs. A channel can be in one subject only, and two subjects can't have the same name. |
| `CONVERSATION_CHANNEL_IDS is replaced by SUBJECTS, ...` | Settings from before subjects: list the channels under their subjects in `SUBJECTS`, and remove `CONVERSATION_CHANNEL_IDS`. |
| `ADMIN_CHANNEL_IDS must list the numeric IDs of the admin text channels, ...` | Paste the channel IDs only, or leave it empty. |
| `Channel <ID> is in both SUBJECTS and ADMIN_CHANNEL_IDS. ...` | The admin channel must be a private text channel. |
| `API_PORT must be a port number from 1 to 65535, or empty.` | Fix or remove `API_PORT`. |
| `Discord refused the token in DISCORD_TOKEN. ...` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |
| `Turn on the Server Members Intent ...` | Do step 1.5, then start the bot again. |
| `[Errno 98] ... address already in use` (Linux) or `[Errno 10048]` (Windows) | Another program, or another copy of the bot, uses the API's port. Stop it, or set another `API_PORT`. |

Once the bot is connected, it logs one of these for each conversation channel:

- `Serving conversation channel '<name>' in '<server>', subject '<subject>'`: that channel is set up.
- `Conversation channel <ID> of subject '<subject>' in SUBJECTS is not a voice channel the bot can see`: the ID is for a text or stage channel, or for a server the bot isn't in. The other channels still work.

Then it logs one of these for the admin channels:

- `Admins review topics in '<name>' in '<server>'`: that admin channel is set up.
- `Admin channel <ID> in ADMIN_CHANNEL_IDS is not a text channel the bot can see`: the ID is wrong, is a voice channel, or the bot wasn't added to the private channel (step 4.1).
- `Admin channel '<name>' in '<server>' is visible to @everyone, so the bot ignores it`: hide it from `@everyone`. The bot checks again at each review, so this takes effect without a restart.
- `The bot can't post review cards: the bot lacks <permissions> in admin channel <ID> ...`: add the bot's role to that channel with those permissions (step 4.2). If the name is `___hidden___`, the bot wasn't added to the private channel at all. Until then, each suggestion logs `Topic <ID> has no review card` and waits for review through the API.
- `'<server>' has more than one admin channel`: the bot uses the one with the lowest ID. Remove the others from `ADMIN_CHANNEL_IDS`.
- `'<server>' has no admin channel`: a server with conversation channels has none in `ADMIN_CHANNEL_IDS`, so its topics get no review card.

`/sparkconversation` and `/addtopic` can take a minute to appear in Discord the first time. If they don't, restart your Discord app (Ctrl+R on a computer).

## Fixed settings

These are set in code, not in `.env`: the longest topic (1000 characters, in `bot/core/domain/topic.py`) and the longest subject name (100 characters, in `bot/core/domain/subject.py`).
