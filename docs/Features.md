# Features of the bot

## The request

1. The bot is invoked when a user types the command `/sparkconversation`.
2. The bot displays a card with the topic of conversation.
3. The topics are chosen randomly from the database.
4. The user can click a like or dislike icon on the card.
5. The user's like or dislike is recorded in the database.
6. The conversation topics are grouped channel-wise.
7. The bot works for multiple voice channels, but displays only the topics meant for the voice channel where it is used.
8. The command `/addtopic` displays a private card with the options "Add Topic", "Submit Topic" and "Dismiss".
9. When the user adds a topic, a message goes to the admins in a particular text channel, where an admin can review it and accept or reject it.

API:

1. Submit a topic.
2. The topic is approved by an admin.
3. The topic submitter and the approver authenticate with their Discord auth token.

Then, as a change:

10. The topics are related to the channel's **subject**. For example, the topic "How do you deal with sadness" belongs to the subject Psychology.
11. A subject can be attached to one or many channels: Psychology may have one or many channels. `/sparkconversation` displays the topics within the channel's subject.
12. When the user writes the topic and clicks Submit on the pop-up, the "Add Topic" button shows "Edit Topic".

## How each feature is built

### 1, 6, 7, 10 and 11. /sparkconversation, subject by subject

- Discord voice channels have a built-in text chat ("text in voice"): the speech-bubble icon next to the channel's name. **`/sparkconversation` is used in that chat**, so "the channel where it is used" is the voice channel itself, and the topic card appears where the people in the call are looking.
- The voice channels the bot serves are listed in `.env` with their subjects (`SUBJECTS`, such as `Psychology: <Lounge's ID>, <Calm corner's ID>; Philosophy: <Debate's ID>`). They can be in several servers. In this documentation they are the **conversation channels**.
- Each topic belongs to a **subject**: the subject of the channel it is suggested in. A subject has one or many channels; a channel has one subject. `/sparkconversation` in any channel of a subject picks among that subject's topics, and only those: topics are grouped subject by subject, and a channel shows only the topics meant for its subject.
- Each server has its own topics. A subject with channels in two servers has a set of topics in each, reviewed by that server's admins.
- `/sparkconversation` in any other channel (a text channel, a voice channel that isn't listed) is refused with a message only the member sees, saying where to use it.
- A member must be able to see the channel: a New topic button stops working for a member who has lost access to the channel.

### 2. The topic card

The card is posted in the voice channel's chat **for everyone**, because the point is to talk about it together. It shows "💬 Let's talk about…", the topic, its **Subject**, **Suggested by** (a mention of the member who suggested it, which Discord shows as their name and which notifies no one), and three buttons: **👍** and **👎** with their counts, and **New topic**.

If the subject has no accepted topic yet, the bot says so and suggests `/addtopic`.

### 3. Random topics

The bot picks at random among the subject's accepted topics, **leaving out the topic sparked last in that channel** (unless it is the only one). So two cards in a row in a channel never show the same topic. Sparks in the subject's other channels don't count: they are other conversations. Each spark is recorded: which topic, in which channel, who sparked it, and when.

### 4 and 5. Like and dislike

Clicking 👍 or 👎 records the member's reaction and redraws the card with the new counts. The card is the same for everyone, so it can't highlight whose reaction is whose; instead the member gets a note only they see: "You liked this topic 👍. Click 👎 to change your mind." A member has at most one reaction to a topic; clicking the other icon replaces it. Any member who can see a channel of the topic's subject can react, whether or not they sparked the topic. Reactions are kept per topic, so a topic's counts carry over from card to card.

### 8 and 12. /addtopic and its private card

- **`/addtopic`** in a conversation channel's chat shows a card only the member sees, naming the channel's subject ("Suggest a conversation topic about **Psychology**"), with three buttons: **Add Topic**, **Submit Topic** and **Dismiss**. `/addtopic` in any other channel is refused.
- **Add Topic** opens a pop-up form, **Add a conversation topic**, with one box, **Topic**: 1 to 1000 characters, line breaks allowed. The form opens with what the card already shows, so the member can change it. When they send it, the card shows the topic, and **Add Topic** becomes **Edit Topic**, which opens the same form to change it. Nothing is saved yet.
- **Submit Topic**, once the topic is written, saves it as **pending**, for the channel's subject. The card turns green and says it was sent to the admins. A second click doesn't submit it twice. If the bot refuses the topic, it says why, and the card keeps it.
- **Dismiss** throws the draft away.
- The draft lives only in the card, so it is lost if the member dismisses the card before submitting it. A form must be sent within an hour of opening it, and before the bot restarts; the card keeps the draft either way.

### 9. The review card

- Every suggested topic, from `/addtopic` or from the API, gets a **review card** in the **admin channel** of its server: a private text channel named in `.env` (`ADMIN_CHANNEL_IDS`, one per server). It says "A topic about **Psychology** is waiting for review", and shows the topic, its subject and who suggested it, with **Accept** and **Reject** buttons.
- **Admins** are the members who can see the admin channel, and the members with **Manage Server** (or Administrator). They are the only ones who may accept or reject, from the card or through the API.
- **Accept** makes the topic one of the subject's topics, in every channel of the subject. **Reject** means it is never picked. The card then turns green or red, says who reviewed it, and loses its buttons. A review is final; if two admins click at once, the first one counts, and the other is told.
- A topic reviewed through the API keeps its card's buttons until someone clicks one; the click then shows the review that was made.
- **Safety**: an admin channel that `@everyone` can see is ignored, because its permissions would make every member an admin. The bot logs this when it starts.
- A server without an admin channel gets no review cards: its topics wait for review through the API.

## API

The API is described in [API.md](API.md).

- **Submit**: anyone who can see a conversation channel can submit a topic for its subject. It starts **pending**, and gets a review card (feature 9).
- **Approve or reject**: only an admin of the topic's server may. A review is final.
- **Follow**: submitters list their own topics with their status. Admins list the topics of a channel's subject, filtered by status, with how many times each was sparked and how many members liked or disliked it.
- **Authentication**: every caller sends `Authorization: Bearer <token>`, a Discord OAuth2 access token with the `identify` scope, issued for the bot's own application. The bot asks Discord whose token it is. Tokens issued for other applications are refused.

## Choices made without asking (please confirm)

These were not settled by the request. Each has a sensible default; say if you want another.

- **Subjects are set in `.env`** (`SUBJECTS`), with their channels, as the channels were before. Alternative: admins create subjects and attach channels with commands or the API, kept in the database.
- **A channel has one subject.** Alternative: several, with `/sparkconversation` picking among all of them, and `/addtopic` asking which one.
- **Each server has its own topics of a subject**, reviewed by its own admins. A topic keeps its subject's name, so renaming a subject in `.env` leaves its topics under the old name.
- **The API submits for a channel** (`channel_id`), as `/addtopic` is used in one; the topic goes to its subject. `GET /channels` shows each channel's subject.
- **Where the commands work**: in the chat of a listed voice channel. Alternative: in any text channel, using the voice channel the member is connected to at that moment (the bot would then need Discord's Voice States intent).
- **Who can spark**: any member who can see the voice channel, whether or not they are in the call. Alternative: only members connected to it.
- **The card is public** in the voice channel's chat, so the whole call sees the same topic. The note confirming a reaction is private.
- **The icons show counts** (👍 3 · 👎 1), totals for the topic.
- **Random without an immediate repeat in a channel.** Two channels of one subject may show the same topic at the same time. Alternatives: never repeat a topic in a channel until all have been shown; or pick liked topics more often, and disliked ones less.
- **New topic button**: not in the request, added so the call can move on without typing the command again.
- **Accept and Reject** on the review card, as you wrote; the API's routes are `approve` and `reject`, and its status `approved`, as you wrote for the API. They mean the same thing.
- **Who is an admin**: the members who can see the admin channel, plus members with Manage Server, so the server's owners are never locked out. **One admin channel per server**, listed in `.env`; with more than one, the bot uses the one with the lowest ID and logs the others.
- **A topic is one text**, 1 to 1000 characters, with line breaks (for "Would you rather: …" lists). No separate title.
- **Reject** asks for no reason, and the suggester isn't told the outcome.
- **Voice channels only**: stage channels aren't supported.

## Open questions

- Should a suggester be told (for example by direct message) when their topic is accepted or rejected?
- Should topics with many dislikes be picked less often, or retired?
- Should accepted topics be editable or withdrawable, for example to fix a typo?
