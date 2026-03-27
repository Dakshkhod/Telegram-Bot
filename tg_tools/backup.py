import asyncio
import json
import os
from datetime import datetime

from pyrogram import Client
from pyrogram.types import Message
from pyrogram.enums import MessageMediaType
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn

import config
from tg_tools.chat_ref import get_chat_or_join

console = Console()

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
        "edit_date": msg.edit_date.isoformat() if msg.edit_date else None,
    }
    if msg.from_user:
        data["from_user"] = {
            "id": msg.from_user.id,
            "first_name": msg.from_user.first_name,
            "last_name": msg.from_user.last_name,
            "username": msg.from_user.username,
        }
    if msg.reactions:
        data["reactions"] = [
            {"emoji": r.emoji, "count": r.count}
            for r in (msg.reactions.reactions or [])
        ]
    return data


async def _download_media(app: Client, msg: Message, media_dir: str) -> str | None:
    if not msg.media:
        return None

    folder_name = MEDIA_TYPE_FOLDERS.get(msg.media)
    if not folder_name:
        folder_name = "other"

    target_dir = os.path.join(media_dir, folder_name)
    os.makedirs(target_dir, exist_ok=True)

    try:
        path = await app.download_media(msg, file_name=os.path.join(target_dir, ""))
        return path
    except Exception as e:
        console.print(f"  [yellow]⚠ Failed to download media for msg {msg.id}: {e}[/]")
        return None


async def forward_archived_messages(
    app: Client,
    source_chat_id: int,
    source_title: str,
    dest: str | int,
    ids_oldest_first: list[int],
    *,
    progress_callback=None,
) -> tuple[int, int, str | None]:
    """
    Forward messages into an archive channel, oldest → newest, in small batches.
    Returns (forwarded_ok, failed, fatal_error_message).
    """
    if not ids_oldest_first:
        return 0, 0, None
    try:
        dest_chat = await get_chat_or_join(app, dest)
    except Exception as e:
        return 0, 0, f"Cannot access forward target: {e}"

    if dest_chat.id == source_chat_id:
        return 0, 0, "Forward target is the same as the source chat."

    batch = config.BACKUP_FORWARD_BATCH
    ok, fail = 0, 0
    try:
        await app.send_message(
            dest_chat.id,
            f"📁 **Backup archive**\n**From:** {source_title}\n**Messages:** {len(ids_oldest_first)}",
            disable_notification=True,
        )
    except Exception as e:
        return 0, 0, f"Cannot post to archive channel: {e}"

    total = len(ids_oldest_first)
    for start in range(0, total, batch):
        chunk = ids_oldest_first[start : start + batch]
        try:
            await app.forward_messages(dest_chat.id, source_chat_id, chunk, disable_notification=True)
            ok += len(chunk)
        except Exception:
            for mid in chunk:
                try:
                    await app.forward_messages(dest_chat.id, source_chat_id, mid, disable_notification=True)
                    ok += 1
                except Exception:
                    fail += 1
                await asyncio.sleep(0.15)
        if progress_callback:
            await progress_callback(ok + fail, total)
        await asyncio.sleep(1.0)
    if progress_callback and total:
        await progress_callback(total, total)
    return ok, fail, None


async def backup_channel(
    app: Client,
    channel: str | int,
    download_media: bool = True,
    limit: int = 0,
    forward_to: str | int | None = None,
):
    async with app:
        chat = await get_chat_or_join(app, channel)
        chat_title = chat.title or chat.first_name or str(chat.id)
        safe_title = "".join(c if c.isalnum() or c in " _-" else "_" for c in chat_title)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{safe_title}_{timestamp}"
        backup_dir = os.path.join(config.BACKUP_DIR, backup_name)
        media_dir = os.path.join(backup_dir, "media")
        os.makedirs(media_dir, exist_ok=True)

        console.print(f"\n[bold cyan]Backing up:[/] {chat_title} (ID: {chat.id})")
        console.print(f"[dim]Saving to: {backup_dir}[/]\n")

        chat_info = {
            "id": chat.id,
            "title": chat_title,
            "username": chat.username,
            "members_count": chat.members_count,
            "description": chat.description,
            "backup_date": datetime.now().isoformat(),
        }
        with open(os.path.join(backup_dir, "chat_info.json"), "w", encoding="utf-8") as f:
            json.dump(chat_info, f, indent=2, ensure_ascii=False)

        messages = []
        ids_newest_first: list[int] = []
        media_count = 0
        msg_count = 0

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed} messages"),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Fetching messages...", total=None)

            async for msg in app.get_chat_history(chat.id, limit=limit or None):
                msg_data = _serialize_message(msg)
                ids_newest_first.append(msg.id)

                if download_media and msg.media:
                    dl_path = await _download_media(app, msg, media_dir)
                    if dl_path:
                        msg_data["media_file"] = os.path.relpath(dl_path, backup_dir)
                        media_count += 1

                messages.append(msg_data)
                msg_count += 1
                progress.update(task, completed=msg_count)

                if msg_count % 100 == 0:
                    await asyncio.sleep(0.5)

        messages.reverse()

        with open(os.path.join(backup_dir, "messages.json"), "w", encoding="utf-8") as f:
            json.dump(messages, f, indent=2, ensure_ascii=False)

        fwd_ok = fwd_fail = 0
        if forward_to:
            ids_oldest = list(reversed(ids_newest_first))
            console.print(f"\n[cyan]Forwarding to archive…[/] ({len(ids_oldest)} messages)")
            fwd_ok, fwd_fail, err = await forward_archived_messages(
                app,
                chat.id,
                chat_title,
                forward_to,
                ids_oldest,
            )
            if err:
                console.print(f"  [yellow]⚠ Forward: {err}[/]")
            else:
                console.print(f"  [green]Forwarded:[/] {fwd_ok} ok, {fwd_fail} failed")

        console.print(f"\n[bold green]✓ Backup complete![/]")
        console.print(f"  Messages: {msg_count}")
        console.print(f"  Media files: {media_count}")
        console.print(f"  Location: {backup_dir}\n")

        return backup_dir
