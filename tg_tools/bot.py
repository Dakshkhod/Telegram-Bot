import asyncio
import json
import os
import re
from datetime import datetime

from pyrogram import Client, filters, idle
from pyrogram.types import Message
from pyrogram.enums import MessageMediaType, ChatType

import config
from tg_tools.backup import forward_archived_messages
from tg_tools.chat_ref import get_chat_or_join, normalize_chat_ref
from tg_tools.discover import discover_channels_inner

MEDIA_TYPE_FOLDERS = {
    MessageMediaType.PHOTO: "photos",
    MessageMediaType.VIDEO: "videos",
    MessageMediaType.DOCUMENT: "documents",
    MessageMediaType.AUDIO: "audio",
    MessageMediaType.VOICE: "voice",
    MessageMediaType.VIDEO_NOTE: "video_notes",
    MessageMediaType.STICKER: "stickers",
    MessageMediaType.ANIMATION: "animations",
}

HELP_TEXT = """🤖 **Telegram Tools Bot**

**Available commands** (send in Saved Messages):

📦 **Backup**
`/backup @channel` — backup all messages + media
`/backup @channel 500` — limit to last 500 messages
`/backup @channel nomedia` — skip media downloads
`/backup https://t.me/+InviteHash` — source: invite or `https://t.me/username`
`/backup @channel to=@Archive` or `to=https://t.me/+…` — **forward** to archive (link OK)
`/backup @src 20 = https://t.me/+…` — limit + forward invite
`/backup @a @Archive` — shorthand forward target
*(Set `BACKUP_FORWARD_TO` in `.env` to always forward.)*

🔍 **Discover**
`/discover crypto trading` — find channels by keyword
`/discover AI, machine learning` — multiple keywords
`/discover crypto fast` — skip enrichment (faster)

👁 **Monitor (Keyword Alerts)**
`/monitor @chan1, @chan2 | bitcoin, ethereum` — start monitoring
`/monitor stop` — stop current monitoring
`/monitor status` — show active monitors

⚙️ **Other**
`/status` — show bot status
`/help` — show this message
"""


# ─── Helpers ────────────────────────────────────────────────────────────────

def _is_saved_messages(msg: Message) -> bool:
    return bool(msg.from_user and msg.from_user.is_self and msg.chat and msg.chat.type == ChatType.PRIVATE)


def _serialize_message(msg: Message) -> dict:
    data = {
        "id": msg.id,
        "date": msg.date.isoformat() if msg.date else None,
        "from_user": None,
        "text": msg.text or msg.caption or "",
        "media_type": msg.media.value if msg.media else None,
        "views": msg.views,
        "forwards": msg.forwards,
        "reply_to_message_id": msg.reply_to_message_id,
    }
    if msg.from_user:
        data["from_user"] = {
            "id": msg.from_user.id,
            "first_name": msg.from_user.first_name,
            "username": msg.from_user.username,
        }
    return data


async def _download_media_file(app: Client, msg: Message, media_dir: str) -> str | None:
    if not msg.media:
        return None
    folder = MEDIA_TYPE_FOLDERS.get(msg.media, "other")
    target = os.path.join(media_dir, folder)
    os.makedirs(target, exist_ok=True)
    try:
        return await app.download_media(msg, file_name=os.path.join(target, ""))
    except Exception:
        return None


def _format_count(n: int | None) -> str:
    if n is None:
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _resolve_chat_id(raw_str: str) -> int | str:
    raw_str = raw_str.strip()
    if raw_str.lower() in ("saved", "me", "self"):
        return raw_str
    return normalize_chat_ref(raw_str)


# ─── Backup logic ──────────────────────────────────────────────────────────

def _coerce_chat_token(t: str) -> str | int:
    return normalize_chat_ref(t.strip())


def _token_looks_like_chat_ref(t: str) -> bool:
    """True for @user, numeric id, or t.me / http(s) links (source or forward target)."""
    if not t:
        return False
    tl = t.lower()
    if t.startswith("@"):
        return True
    if t.startswith("-") and t[1:].lstrip("-").isdigit():
        return True
    if tl.startswith("http://") or tl.startswith("https://"):
        return True
    if tl.startswith("t.me/") or tl.startswith("telegram.me/") or tl.startswith("telegram.dog/"):
        return True
    return False


def _parse_backup_cmd_tokens(tokens: list[str]) -> tuple[str | int, int, bool, str | int | None]:
    """Returns (source, limit, download_media, forward_to). forward_to uses env default if unset."""
    if not tokens:
        raise ValueError("empty")
    raw_source = tokens[0]
    limit = 0
    download_media = True
    forward_to: str | int | None = (
        normalize_chat_ref(config.BACKUP_FORWARD_TO)
        if config.BACKUP_FORWARD_TO
        else None
    )
    i = 1
    while i < len(tokens):
        t = tokens[i]
        tl = t.lower()
        if tl == "to" and i + 1 < len(tokens):
            forward_to = _coerce_chat_token(tokens[i + 1])
            i += 2
            continue
        if tl.startswith("to="):
            forward_to = _coerce_chat_token(t.split("=", 1)[1])
            i += 1
            continue
        if t == "=" and i + 1 < len(tokens):
            forward_to = _coerce_chat_token(tokens[i + 1])
            i += 2
            continue
        if t.isdigit():
            limit = int(t)
            i += 1
            continue
        if tl in ("nomedia", "no-media", "textonly", "text"):
            download_media = False
            i += 1
            continue
        if _token_looks_like_chat_ref(t):
            forward_to = _coerce_chat_token(t)
            i += 1
            continue
        i += 1

    channel_input = normalize_chat_ref(raw_source.strip())

    return channel_input, limit, download_media, forward_to


def _backup_status_interval(limit: int) -> int:
    """How often to edit the status message (by message count)."""
    if not limit:
        return 25
    if limit <= 50:
        return 1
    if limit <= 300:
        return 10
    return 200


async def _do_backup(
    app: Client,
    reply_msg: Message,
    channel_input: str | int,
    limit: int,
    download_media: bool,
    forward_to: str | int | None = None,
):
    try:
        chat = await get_chat_or_join(app, channel_input)
    except Exception as e:
        await reply_msg.edit_text(f"❌ Can't access channel `{channel_input}`\n\n`{e}`")
        return

    chat_title = chat.title or chat.first_name or str(chat.id)
    safe_title = "".join(c if c.isalnum() or c in " _-" else "_" for c in chat_title)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(config.BACKUP_DIR, f"{safe_title}_{timestamp}")
    media_dir = os.path.join(backup_dir, "media")
    os.makedirs(media_dir, exist_ok=True)

    chat_info = {
        "id": chat.id, "title": chat_title, "username": chat.username,
        "members_count": chat.members_count, "description": chat.description,
        "backup_date": datetime.now().isoformat(),
    }
    with open(os.path.join(backup_dir, "chat_info.json"), "w", encoding="utf-8") as f:
        json.dump(chat_info, f, indent=2, ensure_ascii=False)

    fwd_hint = f"\n📤 **Then forward to:** `{forward_to}`" if forward_to else ""
    await reply_msg.edit_text(
        f"📦 **Backing up:** {chat_title}\n"
        f"{'📎 With media' if download_media else '📝 Text only'}"
        f"{f' | Limit: {limit}' if limit else ' | All messages'}"
        f"{fwd_hint}\n\n"
        f"⏳ Starting…"
    )

    messages = []
    ids_newest_first: list[int] = []
    media_count = 0
    msg_count = 0
    step = _backup_status_interval(limit)

    try:
        async for msg in app.get_chat_history(chat.id, limit=limit or None):
            msg_data = _serialize_message(msg)
            ids_newest_first.append(msg.id)

            if download_media and msg.media:
                lim_txt = f"{msg_count + 1}/{limit}" if limit else str(msg_count + 1)
                try:
                    await reply_msg.edit_text(
                        f"📦 **Backing up:** {chat_title}\n\n"
                        f"⏳ **Downloading media** (message {lim_txt}) — _large files can take several minutes_"
                    )
                except Exception:
                    pass
                dl = await _download_media_file(app, msg, media_dir)
                if dl:
                    msg_data["media_file"] = os.path.relpath(dl, backup_dir)
                    media_count += 1

            messages.append(msg_data)
            msg_count += 1

            if msg_count % step == 0 or (limit and msg_count == limit):
                try:
                    await reply_msg.edit_text(
                        f"📦 **Backing up:** {chat_title}\n\n"
                        f"⏳ **{msg_count}** messages"
                        f"{f' / {limit}' if limit else ''}"
                        f" · **{media_count}** media saved"
                    )
                except Exception:
                    pass
                await asyncio.sleep(0.15)

            if msg_count % 100 == 0:
                await asyncio.sleep(0.35)

        messages.reverse()
        with open(os.path.join(backup_dir, "messages.json"), "w", encoding="utf-8") as f:
            json.dump(messages, f, indent=2, ensure_ascii=False)

    except Exception as e:
        try:
            await reply_msg.edit_text(
                f"❌ **Backup failed**\n\n`{type(e).__name__}`: {e}\n\n"
                f"_Tip: try `nomedia` if a download hangs, or a smaller `limit`._"
            )
        except Exception:
            pass
        return

    fwd_line = ""
    if forward_to:
        ids_oldest = list(reversed(ids_newest_first))
        n_fwd = len(ids_oldest)
        await reply_msg.edit_text(
            f"📦 **Backup saved.** {chat_title}\n"
            f"📤 Forwarding **{n_fwd}** messages to archive…\n"
            f"_(can take a while; Telegram rate-limits forwards)_"
        )
        last_shown = [0]
        fwd_step = max(1, min(20, n_fwd // 5 or 1))

        async def _fwd_prog(done: int, total: int):
            if done - last_shown[0] < fwd_step and done < total:
                return
            last_shown[0] = done
            try:
                await reply_msg.edit_text(
                    f"📦 **Backup saved.** {chat_title}\n"
                    f"📤 Forwarding… **{done}** / {total}"
                )
            except Exception:
                pass

        ok, fail, err = await forward_archived_messages(
            app,
            chat.id,
            chat_title,
            forward_to,
            ids_oldest,
            progress_callback=_fwd_prog,
        )
        if err:
            fwd_line = f"\n**Forward:** ❌ {err}"
        else:
            try:
                dest = await get_chat_or_join(app, forward_to)
                dname = dest.title or dest.username or str(dest.id)
            except Exception:
                dname = str(forward_to)
            fwd_line = f"\n**Forwarded:** {ok} OK, {fail} failed → `{dname}`"

    await reply_msg.edit_text(
        f"✅ **Backup complete!**\n\n"
        f"**Channel:** {chat_title}\n"
        f"**Messages:** {msg_count}\n"
        f"**Media files:** {media_count}\n"
        f"**Location:** `{backup_dir}`"
        f"{fwd_line}"
    )


# ─── Discover logic ────────────────────────────────────────────────────────

async def _do_discover(app: Client, reply_msg: Message, keywords: list[str], fast: bool):
    async def status(line: str):
        try:
            await reply_msg.edit_text(f"🔍 **Discovering…**\n\n{line}")
        except Exception:
            pass

    ranked = await discover_channels_inner(
        app,
        keywords,
        search_depth=300,
        enrich=not fast,
        status_callback=status,
    )

    if not ranked:
        await reply_msg.edit_text(
            f"🔍 No channels found for: {', '.join(keywords)}\n\nTry broader keywords."
        )
        return

    new_count = sum(1 for c in ranked if not c.get("in_my_chats"))
    lines = [
        f"🔍 **{len(ranked)} results** for: {', '.join(keywords)}\n"
        f"🌐 **{new_count}** not in your chat list (Telegram directory + search)\n",
    ]
    for i, ch in enumerate(ranked[:30], 1):
        title = ch["title"][:22]
        members = _format_count(ch.get("members"))
        badge = "🌐" if not ch.get("in_my_chats") else "📌"
        if ch.get("username"):
            link = f"[{title}](https://t.me/{ch['username']})"
        else:
            link = f"{title} _(private)_"
        src = ch.get("source", "")
        src_note = f" · _{src}_" if src else ""
        lines.append(
            f"**{i}.** {badge} {link}\n"
            f"    {ch['type']} · {members} · {ch.get('message_hits', 0)} hits{src_note}"
        )
        desc = (ch.get("description") or "")[:55].replace("\n", " ")
        if desc:
            lines.append(f"    _{desc}_")

    lines.append(
        "\n_🌐 = not in your dialogs · 📌 = already in your chats · "
        "Telegram does not expose a full public channel index via API._"
    )

    text = "\n".join(lines)
    if len(ranked) > 30:
        text += f"\n\n_...and {len(ranked) - 30} more_"
    if len(text) > 4000:
        text = text[:3950] + "\n\n_...truncated_"

    await reply_msg.edit_text(text, disable_web_page_preview=True)


# ─── Monitor logic ─────────────────────────────────────────────────────────

_active_monitors: dict[str, dict] = {}


async def _do_monitor_start(app: Client, reply_msg: Message, channels_raw: str, keywords_raw: str, my_id: int):
    channel_inputs = [c.strip() for c in channels_raw.split(",") if c.strip()]
    keywords = [k.strip().lower() for k in keywords_raw.split(",") if k.strip()]

    if not channel_inputs or not keywords:
        await reply_msg.edit_text(
            "❌ **Invalid format.** Use:\n"
            "`/monitor @chan1, @chan2 | keyword1, keyword2`"
        )
        return

    chat_ids = []
    chat_names = []
    for c in channel_inputs:
        try:
            cid = _resolve_chat_id(c)
            chat = await get_chat_or_join(app, cid)
            chat_ids.append(chat.id)
            chat_names.append(chat.title or chat.first_name or str(chat.id))
        except Exception as e:
            await reply_msg.edit_text(f"❌ Can't access `{c}`: {e}")
            return

    escaped = [re.escape(k) for k in keywords]
    pattern = re.compile(r"\b(" + "|".join(escaped) + r")\b", re.IGNORECASE)

    monitor_id = datetime.now().strftime("%H%M%S")
    handler_group = hash(monitor_id) % 1000 + 100

    @app.on_message(filters.chat(chat_ids), group=handler_group)
    async def _monitor_handler(client: Client, msg: Message):
        content = (msg.text or msg.caption or "").strip()
        if not content:
            return
        found = pattern.findall(content)
        if not found:
            return

        unique = list(dict.fromkeys(k.lower() for k in found))
        chat_name = msg.chat.title or msg.chat.first_name or str(msg.chat.id)

        if msg.chat.username:
            msg_link = f"https://t.me/{msg.chat.username}/{msg.id}"
        else:
            chat_id_str = str(msg.chat.id).replace("-100", "")
            msg_link = f"https://t.me/c/{chat_id_str}/{msg.id}"

        preview = content[:400] + ("..." if len(content) > 400 else "")
        kw_str = ", ".join(f'"{k}"' for k in unique)

        alert = (
            f"🔔 **Keyword Alert**\n\n"
            f"**Channel:** {chat_name}\n"
            f"**Matched:** {kw_str}\n"
            f"**Link:** [Open Message]({msg_link})\n\n"
            f"{preview}"
        )
        try:
            await client.send_message(my_id, alert, disable_web_page_preview=True)
        except Exception:
            pass

    _active_monitors[monitor_id] = {
        "channels": chat_names,
        "keywords": keywords,
        "handler": _monitor_handler,
        "group": handler_group,
        "started": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    await reply_msg.edit_text(
        f"👁 **Monitor started!** (ID: `{monitor_id}`)\n\n"
        f"**Channels:** {', '.join(chat_names)}\n"
        f"**Keywords:** {', '.join(keywords)}\n\n"
        f"Alerts will be sent here. Use `/monitor stop` to stop all."
    )


async def _do_monitor_stop(app: Client, reply_msg: Message):
    if not _active_monitors:
        await reply_msg.edit_text("ℹ️ No active monitors to stop.")
        return

    count = len(_active_monitors)
    for mid, mon in list(_active_monitors.items()):
        try:
            app.remove_handler(mon["handler"], mon["group"])
        except Exception:
            pass
    _active_monitors.clear()
    await reply_msg.edit_text(f"⏹ Stopped **{count}** monitor(s).")


async def _do_monitor_status(reply_msg: Message):
    if not _active_monitors:
        await reply_msg.edit_text("ℹ️ No active monitors.\n\nUse `/monitor @chan1, @chan2 | keyword1, keyword2` to start.")
        return

    lines = ["👁 **Active monitors:**\n"]
    for mid, mon in _active_monitors.items():
        lines.append(
            f"**ID:** `{mid}` (since {mon['started']})\n"
            f"  Channels: {', '.join(mon['channels'])}\n"
            f"  Keywords: {', '.join(mon['keywords'])}\n"
        )
    await reply_msg.edit_text("\n".join(lines))


# ─── Setup and run ─────────────────────────────────────────────────────────

def setup_and_run(app: Client):
    """Register all handlers on app, then start + idle + stop via app.run()."""

    @app.on_message(filters.command("help") & filters.private)
    async def cmd_help(client, msg: Message):
        if not _is_saved_messages(msg):
            return
        await msg.reply_text(HELP_TEXT)

    @app.on_message(filters.regex(r"(?i)^help$") & filters.private)
    async def cmd_help_plain(client, msg: Message):
        if not _is_saved_messages(msg):
            return
        await msg.reply_text(HELP_TEXT)

    @app.on_message(filters.command("status") & filters.private)
    async def cmd_status(client, msg: Message):
        if not _is_saved_messages(msg):
            return
        me = client.me
        monitors = len(_active_monitors)
        text = (
            f"🤖 **Bot Status**\n\n"
            f"**User:** {me.first_name} ({me.username or me.id})\n"
            f"**Active monitors:** {monitors}\n"
            f"**Backup dir:** `{config.BACKUP_DIR}`"
        )
        await msg.reply_text(text)

    @app.on_message(filters.command("backup") & filters.private)
    async def cmd_backup(client, msg: Message):
        if not _is_saved_messages(msg):
            return
        parts = msg.text.split(maxsplit=1)
        if len(parts) < 2:
            await msg.reply_text(
                "**Usage:**\n"
                "`/backup @channel`\n"
                "`/backup @channel 500`\n"
                "`/backup @channel nomedia`\n"
                "`/backup @channel to=@Archive`\n"
                "`/backup @src to=https://t.me/+InviteHash`\n"
                "`/backup @src 20 = https://t.me/+InviteHash`\n"
                "`/backup https://t.me/+Invite` — source invite link\n"
                "`BACKUP_FORWARD_TO` in `.env` (also supports `t.me/+…` links)"
            )
            return

        try:
            channel_input, limit, dl_media, forward_to = _parse_backup_cmd_tokens(
                parts[1].strip().split()
            )
        except ValueError:
            await msg.reply_text("❌ Invalid `/backup` arguments.")
            return

        status = await msg.reply_text("📦 Starting backup...")
        await _do_backup(client, status, channel_input, limit, dl_media, forward_to)

    @app.on_message(filters.command("discover") & filters.private)
    async def cmd_discover(client, msg: Message):
        if not _is_saved_messages(msg):
            return
        parts = msg.text.split(maxsplit=1)
        if len(parts) < 2:
            await msg.reply_text(
                "**Usage:**\n"
                "`/discover crypto trading`\n"
                "`/discover AI, machine learning`\n"
                "`/discover crypto fast`"
            )
            return

        raw_input = parts[1].strip()
        fast = False
        if raw_input.lower().endswith(" fast"):
            fast = True
            raw_input = raw_input[:-5].strip()

        keywords = [k.strip() for k in raw_input.split(",") if k.strip()]
        if not keywords:
            await msg.reply_text("❌ Provide at least one keyword.")
            return

        status = await msg.reply_text("🔍 Starting channel discovery...")
        await _do_discover(client, status, keywords, fast)

    @app.on_message(filters.command("monitor") & filters.private)
    async def cmd_monitor(client, msg: Message):
        if not _is_saved_messages(msg):
            return
        parts = msg.text.split(maxsplit=1)
        if len(parts) < 2:
            await msg.reply_text(
                "**Usage:**\n"
                "`/monitor @chan1, @chan2 | bitcoin, ethereum`\n"
                "`/monitor stop`\n"
                "`/monitor status`"
            )
            return

        arg = parts[1].strip()

        if arg.lower() == "stop":
            status = await msg.reply_text("⏳ Stopping...")
            await _do_monitor_stop(client, status)
            return

        if arg.lower() == "status":
            status = await msg.reply_text("⏳ Checking...")
            await _do_monitor_status(status)
            return

        if "|" not in arg:
            await msg.reply_text(
                "❌ Use `|` to separate channels and keywords:\n"
                "`/monitor @chan1, @chan2 | keyword1, keyword2`"
            )
            return

        channels_part, keywords_part = arg.split("|", 1)
        status = await msg.reply_text("👁 Setting up monitor...")
        await _do_monitor_start(client, status, channels_part.strip(), keywords_part.strip(), client.me.id)

    async def _main():
        async with app:
            me = await app.get_me()
            name = me.first_name or "User"
            await app.send_message("me", f"🤖 **Bot started!**\n\nHello {name}, I'm ready.\nSend /help to see available commands.")
            print(f"[OK] Bot running as {name} (@{me.username or me.id})")
            print("  Send /help in Saved Messages to get started.")
            print("  Press Ctrl+C to stop.\n")
            await idle()

    app.run(_main())
