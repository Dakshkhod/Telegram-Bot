# Telegram Userbot Toolkit

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Pyrogram](https://img.shields.io/badge/built%20with-Pyrogram-00A884.svg)](https://docs.pyrogram.org/)

**Back up channels, get keyword alerts, discover public channels, and control it all from Telegram** — using your own Telegram account ([Pyrogram](https://docs.pyrogram.org/) userbot).

> **Repository:** [github.com/Dakshkhod/Telegram-Bot](https://github.com/Dakshkhod/Telegram-Bot)

---

## Table of contents

1. [In plain English — what does this do?](#in-plain-english--what-does-this-do)
2. [Who can use it?](#who-can-use-it)
3. [Features](#features)
4. [Before you start — important](#before-you-start--important)
5. [What you need installed](#what-you-need-installed)
6. [Setup (first time only)](#setup-first-time-only)
7. [How to run it](#how-to-run-it)
8. [Using the bot in Saved Messages](#using-the-bot-in-saved-messages)
9. [Using the terminal (CLI)](#using-the-terminal-cli)
10. [Configuring `.env`](#configuring-env)
11. [Project folders](#project-folders)
12. [Troubleshooting](#troubleshooting)
13. [FAQ](#faq)
14. [License & disclaimer](#license--disclaimer)

---

## In plain English — what does this do?

- You run a small **Python program** on your computer (or a server).
- It logs in as **your** Telegram account (like the official app, but automated).
- You send **commands** to yourself in **Saved Messages** (or run commands in a terminal).
- It can **download backups** of channels you’re in, **search Telegram** for channels by keyword, **watch channels** for words you care about, and optionally **forward** backups to another chat you own.

**It is not** a BotFather `@SomethingBot` that strangers can add. It’s **your account**, **your machine**, **your data**.

---

## Who can use it?

| Who | How |
|-----|-----|
| **You** | Clone the repo, add your API keys, run `python run.py bot`. |
| **Friends** | They do the **same** on **their** PC with **their** Telegram login — never share your `sessions/` folder or `.env`. |
| **Random people on the internet** | They should **not** use *your* running session. They clone the repo and run their own copy. |

---

## Features

| Tool | What it does |
|------|----------------|
| **Interactive bot** | One long-running process; you chat with it in **Saved Messages**. |
| **Backup** | Saves messages (+ optional media) to a folder on disk; optional **forward** to your archive channel. |
| **Discover** | Finds channels using Telegram’s directory + search (prioritises channels **not** already in your chat list). |
| **Monitor / alerts** | Listens on channels you choose; sends you a message when keywords appear. |
| **Links** | Supports `@username`, numeric IDs, `https://t.me/+invite`, and `https://t.me/username` style links. |

---

## Before you start — important

1. **Terms of service** — Automating a **user** account may violate Telegram’s rules if you abuse it. Use responsibly. Mass scraping or spam can get accounts restricted.
2. **Security** — Your **session file** is a login. Treat `sessions/` like a password. **Never** commit it to GitHub (this repo’s `.gitignore` blocks it).
3. **API keys** — Get **API ID** and **API Hash** only from [my.telegram.org/apps](https://my.telegram.org/apps). Don’t share them.
4. **This software is provided as-is** — See [License & disclaimer](#license--disclaimer).

---

## What you need installed

- **Python 3.10 or newer** — [python.org/downloads](https://www.python.org/downloads/)
- **pip** (usually comes with Python)
- A **Telegram account** and phone number for login codes

---

## Setup (first time only)

### Step 1 — Get API credentials

1. Open **[my.telegram.org/apps](https://my.telegram.org/apps)** in a browser.
2. Log in with your phone number.
3. Create an **application** (any title/description is fine).
4. Copy **api_id** (number) and **api_hash** (long string).

### Step 2 — Download this project

```bash
git clone https://github.com/Dakshkhod/Telegram-Bot.git
cd Telegram-Bot
```

*(If you downloaded a ZIP, unzip it and open a terminal **inside** that folder.)*

### Step 3 — Install dependencies

**Windows / macOS / Linux:**

```bash
pip install -r requirements.txt
```

If `pip` fails, try:

```bash
python -m pip install -r requirements.txt
```

### Step 4 — Create your config file

```bash
copy .env.example .env
```

On macOS/Linux:

```bash
cp .env.example .env
```

Open **`.env`** in a text editor and set at least:

```env
API_ID=12345678
API_HASH=your_long_api_hash_here
```

Save the file.

---

## How to run it

### Recommended: interactive bot (Saved Messages)

```bash
python run.py bot
```

- First run: enter **phone number**, then the **code** Telegram sends you (and 2FA password if you use it).
- After that, open **Telegram → Saved Messages** and send **`/help`**.

Keep the terminal window open while you use the bot. Use **Ctrl+C** to stop.

### Other commands (terminal only)

```bash
python run.py backup @SomeChannel
python run.py backup @SomeChannel --forward @YourArchive
python run.py alert
python run.py discover "machine learning, AI"
```

Type `python run.py --help` for more.

---

## Using the bot in Saved Messages

All commands below are sent **to yourself** in **Saved Messages** while `python run.py bot` is running.

### `/help`

Shows all commands.

### `/backup` — save a channel to your computer

| Example | Meaning |
|---------|---------|
| `/backup @channelname` | Full backup (messages + media). |
| `/backup @channelname 500` | Only the latest **500** messages. |
| `/backup @channelname nomedia` | Text/metadata only (faster). |
| `/backup https://t.me/+AbCdEfGh` | Source is an **invite link**. |
| `/backup @src to=@Archive` | Backup **and** forward to `@Archive`. |
| `/backup @src 20 = https://t.me/+Invite` | Limit **20**, forward to invite link. |

Optional: set **`BACKUP_FORWARD_TO`** in `.env` to always forward to an archive channel.

### `/discover` — find channels by topic

| Example | Meaning |
|---------|---------|
| `/discover crypto` | Search for channels related to “crypto”. |
| `/discover AI, machine learning` | Several keywords. |
| `/discover news fast` | Faster, less detail. |

### `/monitor` — keyword alerts

| Example | Meaning |
|---------|---------|
| `/monitor @chan1, @chan2 \| bitcoin, ethereum` | Alert when those words appear. |
| `/monitor stop` | Stop all monitors. |
| `/monitor status` | List active monitors. |

For **CLI-only** monitoring with `.env`, use `python run.py alert` and set `MONITOR_CHANNELS` and `KEYWORDS` in `.env`.

### `/status`

Shows bot status and backup folder path.

---

## Using the terminal (CLI)

| Command | Description |
|---------|-------------|
| `python run.py backup @channel` | Backup one channel. |
| `python run.py backup @channel --limit 1000` | Limit message count. |
| `python run.py backup @channel --no-media` | Skip media files. |
| `python run.py backup @channel --forward @Archive` | Also forward to archive. |
| `python run.py alert` | Keyword alerts using `.env`. |
| `python run.py discover "keyword1, keyword2"` | Discovery mode. |
| `python run.py discover "crypto" --export csv` | Export results to CSV in `backups/`. |

---

## Configuring `.env`

| Variable | Required? | Meaning |
|----------|-----------|---------|
| `API_ID` | **Yes** | From [my.telegram.org/apps](https://my.telegram.org/apps) |
| `API_HASH` | **Yes** | Same place |
| `PHONE_NUMBER` | No | If empty, Pyrogram asks on first run |
| `MONITOR_CHANNELS` | For `alert` CLI | Comma-separated `@user`, ids, or t.me links |
| `KEYWORDS` | For `alert` CLI | Comma-separated keywords |
| `ALERT_DESTINATION` | No | `saved` or a chat `@username` / id |
| `BACKUP_FORWARD_TO` | No | Default archive for backups |
| `BACKUP_FORWARD_BATCH` | No | Messages per forward batch (default `12`) |

Copy from **`.env.example`** and edit — never commit **`.env`**.

---

## Project folders

```
Telegram-Bot/
├── run.py              # Entry point (bot, backup, alert, discover)
├── config.py           # Loads .env
├── requirements.txt    # Python packages
├── .env.example        # Template — copy to .env
├── tg_tools/           # Core code
│   ├── bot.py          # Saved Messages command handler
│   ├── backup.py       # Backup + forward helpers
│   ├── alert.py        # CLI keyword monitor
│   ├── discover.py     # Channel discovery
│   ├── chat_ref.py     # t.me links, invites, @names
│   └── client.py       # Pyrogram client factory
├── sessions/           # Login session (created automatically, git-ignored)
└── backups/            # Exported data (git-ignored)
```

---

## Troubleshooting

| Problem | What to try |
|---------|-------------|
| **`BadMsgNotification` / time sync** | Fix your computer’s **date & time** (enable automatic sync). |
| **Bot doesn’t answer `/help`** | Use **Saved Messages**; restart `python run.py bot`; only **your** account can control it. |
| **Stuck on “Working” during backup** | Large **media** downloads take time; watch for “Downloading media” lines, or use **`nomedia`**. |
| **`attached to a different loop` errors** | Use **`python run.py bot`** (not mixing custom `asyncio.run` with the bot). |
| **Invite link / channel errors** | Join the channel in the app first, or let the tool **join** via invite; you need permission to read history. |
| **Forward fails** | Some channels **block forwarding**; local backup may still work. |

---

## FAQ

**Is this a normal Telegram bot?**  
No. It uses your **user** session. Only you should run it with **your** credentials.

**Can I host it on a server?**  
Yes. Install Python, clone the repo, set `.env`, run `python run.py bot` under `screen`, `tmux`, or a process manager. You’ll need to complete phone login once (code may appear in Telegram).

**Why doesn’t discovery show every channel on Telegram?**  
Telegram’s API only exposes **directory search** and **indexed** public content — not a full Google-style index.

**Can I use this with a bot token (`123456:ABC…`)?**  
This project is built for **user** login. Bot tokens have different limits (e.g. can’t join arbitrary private channels as a user).

---

## License & disclaimer

Licensed under the [MIT License](LICENSE).

This is an independent community tool, **not** affiliated with Telegram. You are responsible for complying with Telegram’s [Terms of Service](https://telegram.org/tos) and applicable laws. The authors are not liable for misuse, account restrictions, or data loss.

---

## Pushing updates to GitHub (for maintainers)

```bash
git add .
git commit -m "Your message"
git push origin main
```

First-time push from a new clone:

```bash
git init
git branch -M main
git remote add origin https://github.com/Dakshkhod/Telegram-Bot.git
git add .
git commit -m "Initial release"
git push -u origin main
```

You must be logged in to GitHub (`gh auth login` or SSH keys / personal access token).

---

<p align="center">
  <b>Star ⭐ the repo</b> if this helped you — and run your own session safely.
</p>
