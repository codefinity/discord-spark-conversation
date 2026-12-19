# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service, with its API behind nginx and HTTPS. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token, and the subjects and their voice channels' IDs. See [Configure](Configure.md), steps 1 to 4.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- A domain name for the API, such as `spark.example.com`, whose DNS points at the server. API callers send their Discord tokens, so the API must use HTTPS, and HTTPS needs a domain.
- Ports 80 and 443 open to the internet, for the API and its certificate. The bot itself only connects out to Discord.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

```sh
sudo apt update
sudo apt install -y curl git nginx certbot python3-certbot-nginx
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/sparkbot sparkbot
```

The bot runs as the `sparkbot` user, which can't log in. Its home folder, `/opt/sparkbot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user, and run steps 3 to 6 in it:

```sh
sudo -u sparkbot -H bash
cd ~
git clone <repository-url> app
```

Or, without git, pack the code on your computer (leaving out `.venv`, your `.env` files and databases) and unpack it on the server:

```sh
# On your computer, in the project folder:
tar --exclude=.git --exclude=.venv --exclude=.env --exclude=.env.dev --exclude="*.db*" --exclude=__pycache__ --exclude=.pytest_cache -czf ../sparkbot.tar.gz .
scp ../sparkbot.tar.gz <you>@<server>:/tmp/

# On the server, in the bot user's shell:
mkdir app && tar -xzf /tmp/sparkbot.tar.gz -C app
```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

`uv python install` reads `.python-version` and installs Python 3.14 under `/opt/sparkbot`; you can ignore its warning about PATH. `uv sync` installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN`, `SUBJECTS` and `ADMIN_CHANNEL_IDS`, as described in [Configure](Configure.md#5-fill-in-the-env-file). Also set `DATABASE_PATH=/opt/sparkbot/bot.db`, which keeps the database safe when you replace the code. Leave `API_HOST` and `API_PORT` out: the API then listens on `127.0.0.1:8000`, where only nginx can reach it.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `Serving conversation channel '<name>' in '<server>', subject '<subject>'` for each conversation channel, and `Admins review topics in '<name>' in '<server>'` for each admin channel, type `/sparkconversation` in one of the voice channels' chat. With no topics yet, the bot says so and suggests `/addtopic`.

To add the starter topics, run the seed script now (see [Install](Install.md#5-add-the-starter-topics-optional)): `.venv/bin/python -m scripts.seed_topics`. It adds the file's topics to the subjects in `SUBJECTS` with the same names. Run it as the bot's user, so that the service can write to the database it creates.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Put the API behind HTTPS

Run steps 7 and 8 as your own user (`whoami` should not print `sparkbot`). Create an nginx site, with your domain in place of `spark.example.com`:

```sh
sudo tee /etc/nginx/sites-available/sparkbot > /dev/null <<'EOF'
server {
    listen 80;
    server_name spark.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # A topic is at most a few kilobytes.
        client_max_body_size 64k;
    }
}
EOF
sudo ln -s /etc/nginx/sites-available/sparkbot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d spark.example.com
```

Certbot gets a certificate, switches the site to HTTPS, and renews the certificate by itself. If the server runs the ufw firewall, allow web traffic: `sudo ufw allow 'Nginx Full'`.

In the Developer Portal under **OAuth2 > Redirects**, add `https://spark.example.com/docs`, so that members can get API tokens (see [API](API.md#get-a-token-in-your-browser)).

## 8. Run the bot as a service

```sh
sudo tee /etc/systemd/system/sparkbot.service > /dev/null <<'EOF'
[Unit]
Description=Spark conversation Discord bot and its API
Wants=network-online.target
After=network-online.target

[Service]
User=sparkbot
Group=sparkbot
WorkingDirectory=/opt/sparkbot/app
ExecStart=/opt/sparkbot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now sparkbot
systemctl status sparkbot
```

The status should say `active (running)`. Check the API from anywhere with `curl https://spark.example.com/health`; it should answer `{"status":"ok","discord":"connected"}`.

## Everyday tasks

- **Logs**: `journalctl -u sparkbot -f` (follow), `journalctl -u sparkbot -b` (since boot).
- **Restart** after changing `.env`: `sudo systemctl restart sparkbot`. While the bot is stopped, the commands and buttons don't answer, and the API is down (nginx answers `502 Bad Gateway`).
- **Update**: as the bot's user, `cd ~/app && git pull && uv sync --frozen --no-dev`, then `exit` and `sudo systemctl restart sparkbot`.
- **Back up the database** while the bot runs: `sudo apt install -y sqlite3`, then `sudo -u sparkbot sqlite3 /opt/sparkbot/bot.db ".backup '/opt/sparkbot/bot-backup.db'"`. Don't copy `bot.db` by itself while the bot runs: recent changes may still be in `bot.db-wal`.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| The service restarts again and again | A setting is wrong. Find the reason with `journalctl -u sparkbot -n 50`, then see [Check the settings](Configure.md#7-check-the-settings). |
| `status=200/CHDIR` | The code must be in `/opt/sparkbot/app`: the service's `ProtectHome=yes` hides `/home`. |
| `status=203/EXEC` | `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| The log says `is not a voice channel the bot can see` | An ID in `SUBJECTS` is wrong, is a text or stage channel, or the bot isn't in that server. |
| `/sparkconversation` or `/addtopic` doesn't appear | The bot was invited without the `applications.commands` scope. Open the invite link from Configure, step 2, again, then restart your Discord app. |
| `/sparkconversation` says this isn't a conversation channel | It was used in a text channel, or in a voice channel that isn't in `SUBJECTS`. Use it in a listed voice channel's chat. |
| `/sparkconversation` says a subject has no topics, though it had some | The subject was renamed in `SUBJECTS`: its topics keep the old name. Change the name back. |
| No review card in the admin channel after `/addtopic` | The log says why when the bot starts: usually the bot wasn't added to the private channel, or `@everyone` can see it. The topic is saved anyway, and waits for review. |
| The API answers `503` | The bot is still connecting to Discord. If it lasts, the log shows why. |
| The API answers `401` to a fresh token | The token was issued for another application, or without the `identify` scope. |
